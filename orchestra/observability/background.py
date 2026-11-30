"""Bounded, best-effort observation delivery that never holds process shutdown."""
from __future__ import annotations

from queue import Full, Queue
from threading import Lock, Thread
from typing import Callable

from .safe import safe_call


class BackgroundSender:
    """Keep at most one active delivery and a fixed number of pending deliveries."""

    def __init__(self, capacity: int = 64) -> None:
        self.queue: Queue[Callable[[], None]] = Queue(maxsize=capacity)
        self.lock = Lock()
        self.worker: Thread | None = None

    def submit(self, delivery: Callable[[], None]) -> None:
        """Drop new work when full; never wait for network delivery or queue space."""
        with self.lock:
            if self.worker is None:
                self.worker = Thread(target=self._run, name="review-feedback", daemon=True)
                self.worker.start()
            try:
                self.queue.put_nowait(delivery)
            except Full:
                pass

    def _run(self) -> None:
        while True:
            delivery = self.queue.get()
            try:
                safe_call(delivery)
            finally:
                self.queue.task_done()
                del delivery


review_sender = BackgroundSender()
