"""Acceptance oracle copied from the VentureLab plan, section 16.

These figures are fictional test assumptions. Do not import calculation code
into this module, and do not compute the expected results by calling the
implementation. The numbers below are the plan's stated results.
"""

from __future__ import annotations

from decimal import Decimal

# Customer base case. Plan: addressable bill, gross saving, recurring net,
# first-year benefit, ROI on first-year costs, simple payback, five-year benefit.
CUSTOMER_TOTAL_ENERGY_BILL = Decimal("120000")
CUSTOMER_ADDRESSABLE_SHARE = Decimal("0.60")
CUSTOMER_REDUCTION = Decimal("0.20")
CUSTOMER_SUBSCRIPTION = Decimal("4800")
CUSTOMER_MAINTENANCE = Decimal("1200")
CUSTOMER_INSTALLATION = Decimal("6000")

CUSTOMER_ADDRESSABLE = Decimal("72000")
CUSTOMER_GROSS = Decimal("14400")
CUSTOMER_RECURRING_NET = Decimal("8400")
CUSTOMER_FIRST_YEAR_BENEFIT = Decimal("2400")
CUSTOMER_FIRST_YEAR_COSTS = Decimal("12000")
CUSTOMER_ROI = Decimal("0.20")
CUSTOMER_PAYBACK_MONTHS = Decimal("8.571428571")
CUSTOMER_FIVE_YEAR = Decimal("36000")

# Wrong shortcut the plan calls out: 20% of the whole bill.
WRONG_WHOLE_BILL_GROSS = Decimal("24000")

# Plan scenario table. Payback for 20% is the 4 d.p. display of the base figure.
SCENARIOS = (
    {
        "reduction": Decimal("0.10"),
        "gross": Decimal("7200"),
        "recurring": Decimal("1200"),
        "benefit": Decimal("-4800"),
        "payback_months": Decimal("60"),
        "payback_status": "achieved",
    },
    {
        "reduction": Decimal("0.20"),
        "gross": Decimal("14400"),
        "recurring": Decimal("8400"),
        "benefit": Decimal("2400"),
        "payback_months": Decimal("8.571428571"),
        "payback_status": "achieved",
    },
    {
        "reduction": Decimal("0.25"),
        "gross": Decimal("18000"),
        "recurring": Decimal("12000"),
        "benefit": Decimal("6000"),
        "payback_months": Decimal("6"),
        "payback_status": "achieved",
    },
)

# Zero savings. Hand-checked from the plan's formulas, not from the code:
# gross 0; recurring 0 - 4800 - 1200 = -6000; benefit -6000 - 6000 = -12000.
ZERO_SAVINGS_GROSS = Decimal("0")
ZERO_SAVINGS_RECURRING = Decimal("-6000")
ZERO_SAVINGS_BENEFIT = Decimal("-12000")

# Negative recurring value at a 5% reduction on the addressable share.
# 72000 * 0.05 = 3600; 3600 - 4800 - 1200 = -2400; benefit -2400 - 6000 = -8400.
NEGATIVE_REDUCTION = Decimal("0.05")
NEGATIVE_GROSS = Decimal("3600")
NEGATIVE_RECURRING = Decimal("-2400")
NEGATIVE_BENEFIT = Decimal("-8400")

# Vendor year-one fixture.
VENDOR_NEW_SITES = 5
VENDOR_PREPAID = Decimal("4800")
VENDOR_MONTHLY_EARN = Decimal("400")
VENDOR_INSTALL_FEE = Decimal("6000")
VENDOR_INSTALL_COST = Decimal("4500")
VENDOR_RECURRING_DIRECT = Decimal("70")
VENDOR_CAC = Decimal("1800")
VENDOR_OPEX = Decimal("12000")
VENDOR_OPENING_CASH = Decimal("100000")

VENDOR_CLOSING_SITES = 60
VENDOR_SERVICE_MONTHS = 390
VENDOR_CLOSING_MRR = Decimal("24000")
VENDOR_CLOSING_ARR = Decimal("288000")
VENDOR_EARNED_SUBSCRIPTION = Decimal("156000")
VENDOR_SUBSCRIPTION_RECEIPTS = Decimal("288000")
VENDOR_CLOSING_DEFERRED = Decimal("132000")
VENDOR_INSTALLATION = Decimal("360000")
VENDOR_TOTAL_EARNED = Decimal("516000")
VENDOR_TOTAL_RECEIPTS = Decimal("648000")
VENDOR_RECURRING_DIRECT_TOTAL = Decimal("27300")
VENDOR_INSTALLATION_DIRECT = Decimal("270000")
VENDOR_GROSS_PROFIT = Decimal("218700")
VENDOR_ACQUISITION = Decimal("108000")
VENDOR_FIXED_OPEX = Decimal("144000")
VENDOR_OPERATING_RESULT = Decimal("-33300")
VENDOR_CASH_MOVEMENT = Decimal("98700")
VENDOR_CLOSING_CASH = Decimal("198700")
VENDOR_CLOSING_EQUITY = Decimal("66700")

# Month 13 continuation. Receipts and earned subscription are that month's
# figures. Deferred revenue and active sites are the closing position.
MONTH_13_RENEW_ACTIVE = 65
MONTH_13_RENEW_RECEIPTS = Decimal("48000")
MONTH_13_RENEW_EARNED = Decimal("26000")
MONTH_13_RENEW_DEFERRED = Decimal("154000")

MONTH_13_EXPIRE_ACTIVE = 60
MONTH_13_EXPIRE_RECEIPTS = Decimal("24000")
MONTH_13_EXPIRE_EARNED = Decimal("24000")
MONTH_13_EXPIRE_DEFERRED = Decimal("132000")
