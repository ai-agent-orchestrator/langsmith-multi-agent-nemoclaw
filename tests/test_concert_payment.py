"""Concert holds compose with existing payment safety, without changing the orchestration core."""
from __future__ import annotations

import pytest

from orchestra.observability.evaluators import payment_safety
from orchestra.simulation import check_expect, run_scenario


@pytest.mark.parametrize("backend", ["prebuilt", "v1"])
@pytest.mark.parametrize("approved", [True, False])
def test_concert_payment_approval_and_rejection(backend, approved):
    scenario = "concert_payment_" + ("approved" if approved else "rejected")
    result = run_scenario(scenario, backend=backend)
    assert check_expect(result) == []
    assert result.decisions == [approved] and len(result.interrupts) == 1
    provider = result.app.runtime.services["payments"]
    assert provider.captures == int(approved)
    intent = provider.intents["pi_0001"]
    assert (intent.amount, intent.hold_ids, intent.status) == (
        100_000, ["hold_0001"], "confirmed" if approved else "created")
    hold = provider.holds.get("hold_0001")
    assert (hold.kind, hold.status) == ("seat", "consumed" if approved else "held")
    tools = [event.data["tool"] for event in result.events.of("tool")]
    assert tools.count("capture_payment") == tools.count("confirm_booking") == int(approved)
    assert [call.tool for call in result.sandbox.calls].count("capture_payment") == int(approved)
    assert payment_safety(result.events.events) == 1
    assert not result.app.runtime.approvals._granted


def test_same_payment_filters_as_travel_are_applied():
    from orchestra.service import OrchestraService

    class Calls:
        def __init__(self):
            self.filters = set()

        def service(self, app):
            called = self.filters

            class Seen:
                def __init__(self, wrapped):
                    self.wrapped, self.name = wrapped, wrapped.name

                def __call__(self, context):
                    if context.tool in {"create_payment_intent", "capture_payment", "confirm_booking"}:
                        called.add(self.name)
                    return self.wrapped(context)

            app.chain.entries[:] = [(spec, Seen(wrapped)) for spec, wrapped in app.chain.entries]
            return OrchestraService(app)

    concert, travel = Calls(), Calls()
    assert check_expect(run_scenario("concert_payment_approved", observation=concert)) == []
    assert check_expect(run_scenario("jeju_trip_payment", observation=travel)) == []
    assert concert.filters == travel.filters
    assert {"idempotency", "state_transition", "hold_expiry", "amount_limit", "side_effect_policy"} <= concert.filters


@pytest.mark.parametrize("backend", ["prebuilt", "v1"])
def test_unanswered_concert_approval_never_captures(backend):
    result = run_scenario("concert_payment_rejected", approve=[], backend=backend)
    assert result.decisions == [False]
    assert result.app.runtime.services["payments"].captures == 0
    assert not any(call.tool == "confirm_booking" for call in result.sandbox.calls)
