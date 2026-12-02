from decimal import Decimal
from unittest.mock import Mock

import pytest

from services.spike_app.g1c_paid import PaidGuard, paid_options
from services.spike_app.openrouter_client import ClientSettings


def test_defaults_stay_free():
    assert paid_options(False, None, None) is None
    assert ClientSettings("secret", (), 150, 4).free_only


@pytest.mark.parametrize(
    "args", [(True, None, None), (False, "0.1", 6), (True, "0.11", 6), (True, "0.1", 7)]
)
def test_partial_or_excessive_flags_rejected(args):
    with pytest.raises(ValueError):
        paid_options(*args)


def test_cap_stops_before_dispatch():
    guard = PaidGuard(Decimal("0.01"), 6)
    dispatch = Mock()
    with pytest.raises(ValueError):
        guard.reserve(Decimal("0.02"))
        dispatch()
    dispatch.assert_not_called()


def test_unknown_cost_retains_reservation():
    guard = PaidGuard(Decimal("0.01"), 6)
    guard.reserve(Decimal("0.006"))
    with pytest.raises(ValueError):
        guard.reserve(Decimal("0.006"))


def test_free_positive_price_rejected():
    from services.spike_app.g1c_paid import estimate

    with pytest.raises(ValueError):
        estimate({"id": "bad:free", "pricing": {"prompt": "0.1", "completion": "0"}}, 32)


@pytest.mark.parametrize("prompt", ["x" * 201, "\U0001f600" * 201])
def test_prompt_bound_rejected_before_dispatch(prompt):
    from services.spike_app.g1c_paid import estimate

    with pytest.raises(ValueError, match="prompt"):
        estimate(
            {"id": "paid", "pricing": {"prompt": "0.000000029", "completion": "0.00000003"}},
            32,
            prompt=prompt,
        )


def test_bounded_input_reserve():
    from services.spike_app.g1c_paid import estimate

    model = {
        "id": "paid",
        "context_length": 131072,
        "pricing": {"prompt": "0.000000029", "completion": "0.00000003"},
    }
    assert estimate(model, 32, prompt="x" * 200) == Decimal(512) * Decimal("0.000000029") + Decimal(
        32
    ) * Decimal("0.00000003")
