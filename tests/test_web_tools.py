"""Real local TLS, redirect/size restrictions and proxy-refusal isolation without external network."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
import shutil
import socket
import ssl
import subprocess
import threading
import time
from urllib.error import URLError

import pytest

from orchestra.catalog import web_tools as web
from orchestra.catalog.tool_mapping import map_claude_tools


@pytest.fixture
def https_receiver(tmp_path, monkeypatch):
    binary = shutil.which("openssl")
    assert binary, "local HTTPS test requires openssl"
    certificate, key = tmp_path / "certificate.pem", tmp_path / "private.key"
    subprocess.run([binary, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key),
                    "-out", str(certificate), "-days", "1", "-subj", "/CN=localhost",
                    "-addext", "subjectAltName=DNS:localhost"], check=True, capture_output=True, timeout=20, shell=False)
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append((self.path, dict(self.headers)))
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/text")
                self.end_headers()
                return
            if self.path == "/outside":
                self.send_response(302)
                self.send_header("Location", "https://outside.example.invalid/text")
                self.end_headers()
                return
            if self.path.startswith("/loop/"):
                self.send_response(302)
                self.send_header("Location", "/loop/" + str(int(self.path.split("/")[-1]) + 1))
                self.end_headers()
                return
            body = b"hello" if self.path != "/truncated" else b"x" * 100_100
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream" if self.path == "/binary" else "text/plain; charset=utf-8")
            self.send_header("Content-Length", "2000001" if self.path == "/large" else str(len(body)))
            self.end_headers()
            if self.path == "/slow":
                time.sleep(1)
            try:
                self.wfile.write(body)
            except (OSError, ssl.SSLError):
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    original = socket.create_connection

    def local_connection(address, *args, **kwargs):
        assert address[0] == "localhost" and address[1] == 443, "test attempted an unapproved network destination"
        return original(("127.0.0.1", server.server_port), *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", local_connection)
    # Proxy forwarding is tested separately; this fixture exercises actual TLS validation.
    for name in ("https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "localhost")
    monkeypatch.setenv("ORCHESTRA_WEB_ALLOW_HOSTS", "localhost")
    monkeypatch.setenv("ORCHESTRA_WEB_CA_FILE", str(certificate))
    try:
        yield requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_real_https_redirect_and_no_credentials(https_receiver):
    result = web.fetch("https://localhost/redirect")
    assert result == {"url": "https://localhost/text", "status": 200, "content_type": "text/plain", "text": "hello", "truncated": False}
    assert [path for path, _ in https_receiver] == ["/redirect", "/text"]
    assert all(not {"Cookie", "Authorization"} & set(headers) for _, headers in https_receiver)


@pytest.mark.parametrize("path,code", [("/outside", "url_not_allowed"), ("/loop/0", "url_not_allowed"),
                                      ("/binary", "fetch_type"), ("/large", "fetch_too_large")])
def test_redirect_type_and_size_refusals_use_real_tls(https_receiver, path, code):
    with pytest.raises(web.WebFetchError, match=code):
        web.fetch("https://localhost" + path)


def test_text_is_truncated_and_tls_verification_cannot_be_disabled(https_receiver, monkeypatch):
    result = web.fetch("https://localhost/truncated")
    assert result["truncated"] and len(result["text"]) == 100_000
    monkeypatch.delenv("ORCHESTRA_WEB_CA_FILE")
    with pytest.raises(web.WebFetchError, match="fetch_failed"):
        web.fetch("https://localhost/text")


def test_total_fetch_deadline(https_receiver, monkeypatch):
    monkeypatch.setattr(web, "FETCH_SECONDS", 0.1)
    started = time.monotonic()
    with pytest.raises(web.WebFetchError, match="fetch_timeout"):
        web.fetch("https://localhost/slow")
    assert time.monotonic() - started < 0.7


@pytest.mark.parametrize("url", ["http://allowed.example.invalid/", "https://user:pass@allowed.example.invalid/",
                                 "https://allowed.example.invalid:443/", "https://allowed.example.invalid.evil.invalid/",
                                 "https://127.0.0.1/", "https://2130706433/", "https://0x7f000001/",
                                 "https://[::1]/", "https://allowed.example.invalid\\@evil.invalid/", "https://allowed.example.invalid/\n"])
def test_url_bypasses_are_rejected_before_any_connection(url):
    with pytest.raises(web.WebFetchError, match="url_not_allowed"):
        web.validate_url(url, frozenset({"allowed.example.invalid"}))


def test_empty_configuration_has_no_tool_or_webfetch_mapping(monkeypatch):
    monkeypatch.delenv("ORCHESTRA_WEB_ALLOW_HOSTS", raising=False)
    assert web.web_tools() == {}
    assert map_claude_tools(["WebFetch", "WebSearch"]) == ([], ["WebFetch", "WebSearch"])


@pytest.mark.parametrize("host", ["inference.local", "inference.example.invalid", "traces.example.invalid"])
def test_inference_and_observation_hosts_remain_forbidden(monkeypatch, host):
    monkeypatch.setenv("NEMOCLAW_INFERENCE_BASE_URL", "https://inference.example.invalid")
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "https://traces.example.invalid")
    monkeypatch.setenv("ORCHESTRA_WEB_ALLOW_HOSTS", host)
    with pytest.raises(web.WebFetchError):
        web.web_tools()


def test_three_proxy_connect_refusals_isolate_web_sandbox(tmp_path, monkeypatch):
    from orchestra.filters.chain import FilterChain
    from orchestra.sandbox.base import ExecRequest, ExecResult
    from orchestra.sandbox.nemoclaw.worker import Worker
    from orchestra.security.capability import CapabilityAuthority
    from orchestra.security.egress_isolation import EgressIsolationGuard, IsolatingSandboxRunner

    monkeypatch.setenv("ORCHESTRA_WEB_ALLOW_HOSTS", "allowed.example.invalid")
    monkeypatch.delenv("ORCHESTRA_WEB_CA_FILE", raising=False)
    class Opener:
        def open(self, *args, **kwargs):
            raise URLError(OSError("Tunnel connection failed: 403 Forbidden"))
    monkeypatch.setattr(web, "build_opener", lambda *a: Opener())
    grants = {"web_reader": {"web_fetch"}}
    authority = CapabilityAuthority(secrets.token_bytes(32), grants)
    worker = Worker("orchestra-web", web.web_tools(), FilterChain([]), journal=tmp_path / "worker.sqlite",
                    grants=grants, authority=authority)
    class LocalRunner:
        calls = 0
        def exec(self, request):
            self.calls += 1
            request.capability_token = authority.issue(request.model_dump())
            return ExecResult.model_validate_json(worker.handle(request.model_dump_json()))
    inner = LocalRunner()
    guard = EgressIsolationGuard()
    runner = IsolatingSandboxRunner(inner, guard)
    request = ExecRequest(sandbox="orchestra-web", tool="web_fetch", args={"url": "https://allowed.example.invalid/"},
                          agent="web_reader", egress=["allowed.example.invalid:443"])
    for _ in range(3):
        assert runner.exec(request).error == "egress_denied"
    assert guard.is_isolated("orchestra-web")
    assert runner.exec(request).error == "sandbox_isolated" and inner.calls == 3
