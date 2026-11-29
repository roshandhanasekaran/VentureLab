"""QA break tests for PR #2 DCF/IRR (proposed)."""

from decimal import Decimal

import pytest

from venturelab.appraisal import DiscountInputs, Terminal, discount_cash_flows, internal_rate_of_return


def test_two_roots_inside_one_grid_step_are_reported() -> None:
    # -1 + 2.24/x - 1.2543/x^2 = 0 has x = 1.11 and 1.13, so IRRs of 0.11 and 0.13 (both real, 0.02 apart).
    result = internal_rate_of_return("1", ("2.24", "-1.2543"))
    assert result.status == "ambiguous"
    assert [round(r, 4) for r in result.rates] == [Decimal("0.1100"), Decimal("0.1300")], result


def test_two_sign_changes_with_no_real_root_is_distinguishable_from_missed_roots() -> None:
    # -1 + 2/x - 1.5/x^2 has no real root. It must not look identical to the close-roots case above.
    none = internal_rate_of_return("1", ("2", "-1.5"))
    close = internal_rate_of_return("1", ("2.24", "-1.2543"))
    assert (none.status, none.rates) != (close.status, close.rates)


def test_percentage_twenty_instead_of_point_two_is_rejected() -> None:
    # Plan section 23: "Percentage is 20 instead of 0.20 -> Range validation fails".
    with pytest.raises(ValueError):
        discount_cash_flows(
            DiscountInputs("GBP", "year", "20", "firm", "1000", ("400", "400", "400"), Terminal("none"))
        )
