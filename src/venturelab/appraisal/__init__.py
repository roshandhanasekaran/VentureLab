"""Investment appraisal that stays independent of the operating forecast.

Discounted cash flow and IRR take explicit period-end cash flows. They do not
read the customer or vendor modules, and they do not invent a tax, debt,
growth, or terminal assumption.
"""

from .dcf import DcfResult, DiscountInputs, Terminal, discount_cash_flows
from .irr import IrrResult, internal_rate_of_return

__all__ = [
    "DcfResult",
    "DiscountInputs",
    "IrrResult",
    "Terminal",
    "discount_cash_flows",
    "internal_rate_of_return",
]
