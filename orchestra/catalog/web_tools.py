"""HTTPS-only, explicit-host web reads executed in a separate egress sandbox."""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import ssl
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from langchain_core.tools import BaseTool, tool

from ..observability.safe import safe_call
from ..sandbox.nemoclaw.deadline import ToolDeadlineExceeded, tool_deadline
from ..sandbox.nemoclaw.proxy_refusal import proxy_refused
from ..security.fetch_error import WebFetchError
from ..specs import EgressRule, SideEffect, ToolSpec

MAX_BYTES = 2_000_000
MAX_TEXT = 100_000
FETCH_SECONDS = 15.0




def canonical_host(host: str) -> str:
    """Normalize DNS names and refuse IP literals, wildcard labels and hidden URL syntax."""
    try:
        value = host.encode("idna").decode("ascii").lower()
        if not 1 <= len(value) <= 253 or value.endswith("."):
            raise ValueError
        ipaddress.ip_address(value)
    except (UnicodeError, AttributeError):
        raise WebFetchError("url_not_allowed") from None
    except ValueError:
        if not isinstance(host, str):
            raise WebFetchError("url_not_allowed") from None
    else:
        raise WebFetchError("url_not_allowed")
    if (not 1 <= len(value) <= 253 or value.endswith(".") or
            any(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) is None for label in value.split("."))):
        raise WebFetchError("url_not_allowed")
    # Decimal/octal/hex numeric hosts can be interpreted as IPv4 by system resolvers.
    if all(re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)", label) for label in value.split(".")):
        raise WebFetchError("url_not_allowed")
    return value


def allowed_hosts() -> frozenset[str]:
    """Read explicit operator configuration; never infer an allow-list from request data."""
    raw = os.environ.get("ORCHESTRA_WEB_ALLOW_HOSTS", "")
    if not raw.strip():
        return frozenset()
    names = raw.split(",")
    if len(names) > 32 or any(not name.strip() for name in names):
        raise WebFetchError("web_configuration_invalid")
    hosts = frozenset(canonical_host(name.strip()) for name in names)
    from langsmith import utils

    default_url = safe_call(getattr(utils, "get_api_url", lambda value: None), None)
    forbidden = {"inference.local"}
    for value in (default_url, os.environ.get("LANGSMITH_ENDPOINT"), os.environ.get("LANGCHAIN_ENDPOINT"),
                  os.environ.get("NEMOCLAW_INFERENCE_BASE_URL")):
        if value:
            host = urlsplit(value).hostname
            if host:
                try:
                    ipaddress.ip_address(host)
                except ValueError:
                    forbidden.add(canonical_host(host))
    if default_url is None or hosts & forbidden:
        raise WebFetchError("web_configuration_invalid")
    return hosts


def validate_url(url: str, hosts: frozenset[str]) -> str:
    """Accept HTTPS to an exact allowed DNS host with no credentials or explicit port."""
    try:
        if not isinstance(url, str) or len(url) > 2048 or any(ord(c) < 33 or ord(c) == 127 for c in url):
            raise ValueError
        value = urlsplit(url)
        if (value.scheme != "https" or not value.hostname or value.username is not None or value.password is not None
                or value.port is not None or ":" in value.netloc or "\\" in url):
            raise ValueError
        host = canonical_host(value.hostname)
        if host not in hosts:
            raise ValueError
        return urlunsplit(("https", host, value.path or "/", value.query, ""))
    except (ValueError, UnicodeError):
        raise WebFetchError("url_not_allowed") from None


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url: str) -> dict:
    """Follow at most three individually checked redirects; return bounded text and fixed metadata."""
    hosts = allowed_hosts()
    current = validate_url(url, hosts)
    try:
        context = ssl.create_default_context(cafile=os.environ.get("ORCHESTRA_WEB_CA_FILE") or None)
        opener = build_opener(_NoRedirect(), HTTPSHandler(context=context))
    except Exception:
        raise WebFetchError("fetch_failed") from None
    deadline = time.monotonic() + FETCH_SECONDS
    try:
        with tool_deadline(FETCH_SECONDS):
            for redirects in range(4):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise WebFetchError("fetch_timeout")
                request = Request(current, method="GET", headers={"Accept": "text/*, application/json", "Accept-Encoding": "identity"})
                try:
                    response = opener.open(request, timeout=remaining)
                except HTTPError as error:
                    response = error
                with response:
                    if response.code in {301, 302, 303, 307, 308}:
                        from urllib.parse import urljoin

                        if redirects >= 3 or not response.headers.get("Location"):
                            raise WebFetchError("url_not_allowed")
                        current = validate_url(urljoin(current, response.headers["Location"]), hosts)
                        continue
                    kind = response.headers.get_content_type().lower()
                    if not kind.startswith("text/") and kind != "application/json":
                        raise WebFetchError("fetch_type")
                    advertised = response.headers.get("Content-Length")
                    if advertised is not None and (not advertised.isdecimal() or int(advertised) > MAX_BYTES):
                        raise WebFetchError("fetch_too_large")
                    body = bytearray()
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise WebFetchError("fetch_timeout")
                        try:
                            response.fp.raw._sock.settimeout(remaining)
                        except AttributeError:
                            pass
                        reader = getattr(response, "read1", None)
                        chunk = reader(min(65536, MAX_BYTES + 1 - len(body))) if reader else response.read(1)
                        if not chunk:
                            break
                        body.extend(chunk)
                        if len(body) > MAX_BYTES:
                            raise WebFetchError("fetch_too_large")
                    charset = response.headers.get_content_charset() or "utf-8"
                    try:
                        text = body.decode(charset, errors="replace")
                    except LookupError:
                        raise WebFetchError("fetch_type") from None
                    return {"url": current, "status": response.code, "content_type": kind,
                            "text": text[:MAX_TEXT], "truncated": len(text) > MAX_TEXT}
    except ToolDeadlineExceeded:
        raise WebFetchError("fetch_timeout") from None
    except (TimeoutError, socket.timeout):
        raise WebFetchError("fetch_timeout") from None
    except Exception as error:
        if proxy_refused(error):
            raise
        if isinstance(error, WebFetchError):
            raise
        if isinstance(error, URLError) and isinstance(error.reason, (TimeoutError, socket.timeout)):
            raise WebFetchError("fetch_timeout") from None
        raise WebFetchError("fetch_failed") from None
    raise WebFetchError("url_not_allowed")


@tool
def web_fetch(url: str) -> dict:
    """Read allowed HTTPS text in the separate web sandbox; no cookies or origin credentials."""
    return fetch(url)


def web_tools() -> dict[str, tuple[BaseTool, ToolSpec]]:
    """An empty operator host-list makes WebFetch unavailable rather than granting open egress."""
    hosts = allowed_hosts()
    if not hosts:
        return {}
    return {"web_fetch": (web_fetch, ToolSpec(name="web_fetch", side_effect=SideEffect.READ, sandbox="required",
            sandbox_name="orchestra-web", timeout_s=FETCH_SECONDS,
            egress=[EgressRule(host=host, rules=[{"method": "GET", "path": "/**"}]) for host in sorted(hosts)]))}
