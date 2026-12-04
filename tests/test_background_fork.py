"""Forked children discard inherited deliveries and can start a fresh worker."""
import multiprocessing
import os
from threading import Event
import weakref
import gc

import pytest

from orchestra.observability.background import BackgroundSender, _senders, review_sender


def child_submit(sender, pipe):
    done = Event()
    empty = sender.queue.empty() and sender.worker is None
    sender.submit(done.set)
    pipe.send((empty, done.wait(2), sender.worker.daemon))
    pipe.close()


@pytest.mark.skipif(not hasattr(os, "fork"), reason="fork is unavailable")
@pytest.mark.parametrize("global_sender", [False, True])
def test_fork_restarts_sender_without_inheriting_parent_queue(global_sender):
    sender = review_sender if global_sender else BackgroundSender(capacity=2)
    active, release, parent_done = Event(), Event(), Event()

    def blocked():
        active.set()
        release.wait(10)

    sender.submit(blocked)
    assert active.wait(2)
    sender.submit(parent_done.set)
    context = multiprocessing.get_context("fork")
    receive, send = context.Pipe(duplex=False)
    child = context.Process(target=child_submit, args=(sender, send))
    try:
        child.start()
        send.close()
        assert receive.poll(4)
        assert receive.recv() == (True, True, True)
        assert not parent_done.is_set()
        child.join(4)
        assert child.exitcode == 0
    finally:
        release.set()
        if child.is_alive():
            child.terminate()
            child.join(2)
        receive.close()
    assert parent_done.wait(2)


def test_unused_senders_are_not_kept_alive_by_fork_registration():
    sender = BackgroundSender()
    reference = weakref.ref(sender)
    assert sender in _senders
    del sender
    gc.collect()
    assert reference() is None
