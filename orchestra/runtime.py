"""한 번의 그래프 빌드/실행이 공유하는 런타임 객체: 이벤트 로그, 승인 장부, 서비스 주입."""
from __future__ import annotations

import time
import threading
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Optional
from .task_memory import TaskMemory
from .hitl import ApprovalRecord
from .ledger import LedgerStore, MemoryLedgerStore, create_ledger_store, LedgerConfigurationError
from .security.audit_events import AuditUnavailable, audit_record
from .security.control import SecurityControl
from .security.decision import event_reason_code
from .security.egress_isolation import EgressIsolationGuard

if TYPE_CHECKING:
    from .security.audit import AuditLog


@dataclass
class Event:
    kind: str                 # llm | tool | filter | approval | sandbox | blocked | feedback
    data: dict[str, Any]
    seq: int = 0


class EventLog:
    """순서 있는 이벤트 기록 (시뮬레이션 출력·골든 테스트·LangSmith feedback 의 원천).

    interrupt 재개 시 툴 노드가 처음부터 다시 실행되므로, 재실행에 의해 중복될 수 있는
    이벤트는 dedupe_key 를 줘서 한 번만 기록한다.
    """

    def __init__(self, *, capture_trace: bool = False, store: LedgerStore | None = None, scope: str = "runtime") -> None:
        self._events: list[Event] = []
        self._seen: set[str] = set()
        self.capture_trace = capture_trace
        self._explicit_store = store is not None
        self.scope = scope
        self.audit: Optional[AuditLog] = None
        # 저장한 이벤트를 알려 준다(관측용). 기록 결과를 바꾸지 못한다.
        self.listeners: list[Callable[[str, dict[str, Any]], None]] = []
        self.store = store or MemoryLedgerStore()
        self.bind_store(self.store)

    @property
    def events(self) -> list[Event]:
        """Persistent readers see committed/current-transaction data, including other processes."""
        if self.store.persistent:
            return [Event(e["kind"], e["data"], e["seq"]) for e in self.store.read_events(self.scope)]
        return self._events

    def bind_store(self, store: LedgerStore) -> None:
        """Attach storage before execution and reload an explicitly stable event scope."""
        if self.events and store is not self.store:
            raise LedgerConfigurationError("cannot replace a populated event ledger")
        self.store = store
        self._events = [Event(e["kind"], e["data"], e["seq"]) for e in store.read_events(self.scope)]

    def add(self, kind: str, *, dedupe_key: Optional[str] = None, **data: Any) -> None:
        """Record an event; with an audit log attached, both writes succeed or the event is rolled back."""
        local_dedupe = dedupe_key is not None and not self.store.persistent
        if local_dedupe and dedupe_key in self._seen:
            return
        # 차단 지점마다 붙이지 않고 여기서 붙여, 새 차단 경로도 같은 계약을 따르게 한다.
        code = event_reason_code(kind, data)
        if code is not None:
            data.setdefault("reason_code", code)
        with nullcontext() if self.audit is None else self.store.transaction():
            saved = self.store.append_event(self.scope, kind, data, dedupe_key)
            if saved is not None and self.audit is not None:
                try:
                    self.audit.append(audit_record(kind, saved["seq"], data))
                except Exception:
                    raise AuditUnavailable("audit_append_failed") from None
        if local_dedupe:
            self._seen.add(str(dedupe_key))
        if saved is not None and not self.store.persistent:
            self._events.append(Event(kind, data, seq=saved["seq"]))
        if saved is not None:
            for listener in self.listeners:
                try:
                    listener(kind, dict(data))
                except Exception:  # noqa: BLE001, S110 - observation must not change enforcement
                    pass

    def of(self, *kinds: str) -> list[Event]:
        return [e for e in self.events if e.kind in kinds]

    def feedback(self) -> dict[str, float]:
        """filter 결정이 남긴 feedback 키의 최솟값 (하나라도 0이면 0)."""
        out: dict[str, float] = {}
        for e in self.of("feedback"):
            for k, v in e.data.items():
                out[k] = min(out.get(k, 1.0), v)
        return out


class ApprovalLedger:
    """승인 장부. 승인은 1회용: 실행 후 consume 한다 (재사용·재생 방지)."""

    def __init__(self, *, store: LedgerStore | None = None) -> None:
        self._granted: set[str] = set()
        self.history: list[dict[str, Any]] = []
        self._records: dict[str, ApprovalRecord] = {}
        self._consumed: set[str] = set()
        self._lock = threading.RLock()
        self._explicit_store = store is not None
        self.store = store or MemoryLedgerStore()

        if self.store.persistent:
            self.history = [e["data"] for e in self.store.read_events("approval-history")]

    def bind_store(self, store: LedgerStore) -> None:
        """Use the same transaction boundary as the local payment provider."""
        if self._records and store is not self.store:
            raise LedgerConfigurationError("cannot replace a populated approval ledger")
        self.store = store
        if store.persistent:
            self.history = [e["data"] for e in store.read_events("approval-history")]

    def is_granted(self, key: str, *, binding: ApprovalRecord | None = None, now: float | None = None) -> bool:
        record = binding or self._records.get(key)
        return bool(record and record.key == key and self.store.authorized(record, time.time() if now is None else now))

    def grant(self, record: ApprovalRecord, *, now: float | None = None) -> bool:
        with self._lock, self.store.transaction():
            key = record.key
            if key in self._consumed or not self.store.grant(record, time.time() if now is None else now):
                return False
            self._records[key] = self.store.sign(record)
            self._granted.add(key)
            self.history.append({"key": key, "decision": True, "by": record.user_id})
            self.store.append_event("approval-history", "approval", {
                "key": self.store.token("approval-history", key), "decision": True,
                "by": self.store.token("user", record.user_id)})
            return True

    def claim(self, record: ApprovalRecord, *, now: float | None = None) -> bool:
        """Atomically consume an authorization immediately before its single execution."""
        with self._lock:
            if not self.store.claim(record, time.time() if now is None else now):
                return False
            self._granted.discard(record.key)
            self._consumed.add(record.key)
            return True

    def deny(self, key: str, by: str = "user", *, binding: ApprovalRecord | None = None) -> None:
        record = binding or self._records.get(key)
        if record is not None:
            self.store.revoke(record)
        self._granted.discard(key)
        self._consumed.add(key)
        self.history.append({"key": key, "decision": False, "by": by})
        self.store.append_event("approval-history", "approval", {
            "key": self.store.token("approval-history", key), "decision": False, "by": self.store.token("user", by)})

    def consume(self, key: str) -> None:
        self._granted.discard(key)
        if key in self._records:
            self._consumed.add(key)
            self.store.revoke(self._records[key])


@dataclass
class Runtime:
    org: str = ""
    security_mode: str = "masked"
    sandbox_mode: str = "off"
    events: EventLog = field(default_factory=EventLog)
    approvals: ApprovalLedger = field(default_factory=ApprovalLedger)
    sandbox: Any = None                              # SandboxRunner | None
    services: dict[str, Any] = field(default_factory=dict)
    clock: Callable[[], float] = time.time
    thread_id: str = "default"
    task_memory: TaskMemory = field(default_factory=TaskMemory, repr=False)
    write_replays: dict = field(default_factory=dict, repr=False)
    write_lock: Any = field(default_factory=threading.RLock, repr=False)
    graph: Any = field(default=None, repr=False)
    quarantined_threads: set[str] = field(default_factory=set, repr=False)
    ledger_store: LedgerStore | None = field(default=None, repr=False)
    # 운영자는 security_control.reset(team) 으로만 열린 팀 차단기를 닫는다.
    security_control: SecurityControl = field(default_factory=SecurityControl, repr=False)
    # 같은 샌드박스의 egress 거부가 반복되면 격리한다. 해제는 사람이 egress_guard.release(...) 로만 한다.
    egress_guard: EgressIsolationGuard = field(default_factory=EgressIsolationGuard, repr=False)

    def __post_init__(self) -> None:
        """Share one explicitly selected store across runtime services; default remains memory."""
        store = self.ledger_store or self.services.get("ledger_store")
        if store is None:
            if self.approvals._explicit_store:
                store = self.approvals.store
            elif self.events._explicit_store:
                store = self.events.store
            else:
                store = create_ledger_store()
        self.ledger_store = store
        self.approvals.bind_store(store)
        self.events.bind_store(store)
        self.services["ledger_store"] = store
        self.bind_audit()
        if self.egress_guard.on_event is None:
            self.egress_guard.on_event = lambda kind, data: self.events.add(kind, **data)

    def bind_audit(self) -> None:
        """Attach `services["audit_log"]` (an AuditLog) to the event log when the operator provides one."""
        audit = self.services.get("audit_log")
        if audit is not None:
            self.events.audit = audit
