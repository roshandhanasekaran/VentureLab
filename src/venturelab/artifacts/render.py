"""DOCX, PPTX, XLSX and model JSON. Recalculation is a separate, explicit status."""

from __future__ import annotations

import json
import os
import shutil
from decimal import Decimal
from pathlib import Path

import pandas as pd
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

from venturelab.finance._units import allocation
from venturelab.finance._units import money as round_money
from venturelab.finance.presentation import DEMO_LABEL, vendor_forecast_for


def format_gbp(value: Decimal | str) -> str:
    number = value if isinstance(value, Decimal) else Decimal(str(value))
    quantized = number.quantize(Decimal("0.01"))
    negative = quantized < 0
    absolute = abs(quantized)
    if absolute == absolute.to_integral_value():
        body = f"{int(absolute):,}"
    else:
        body = f"{absolute:,.2f}"
    return f"-£{body}" if negative else f"£{body}"


def converter_capability() -> dict[str, str | bool | None]:
    configured = os.environ.get("VENTURELAB_OFFICE_BINARY")
    binary = (
        shutil.which(configured) if configured else shutil.which("libreoffice") or shutil.which("soffice")
    )
    reason = (
        "LibreOffice was not found, so formula recalculation and PDF preview were not run."
        if not binary
        else "Headless Calc recalculation and Office PDF conversion are available."
    )
    return {
        "libreoffice_binary": binary,
        "headless_conversion_available": bool(binary),
        "recalculation_status": "not_run",
        "pdf_preview_status": "not_run",
        "reason": reason,
    }


def write_model_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_monthly_csv(path: Path, months: list[dict]) -> None:
    frame = pd.DataFrame(months)
    frame.to_csv(path, index=False)


def write_workbook(path: Path, customer: dict, vendor: dict, fictional: bool) -> str:
    """Write a formula workbook. Returns formula_inspection status, never a fake recalc pass."""
    import xlsxwriter

    book = xlsxwriter.Workbook(path)
    header = book.add_format({"bold": True, "bg_color": "#0F172A", "font_color": "#FFFFFF"})
    money = book.add_format({"num_format": "£#,##0.00"})
    note = book.add_format({"text_wrap": True})

    readme = book.add_worksheet("Read Me")
    banner = (
        "DEMO / FIXTURE — fictional assumptions, not observed performance." if fictional else "VentureLab"
    )
    readme.write(0, 0, banner, header)
    readme.write(2, 0, "Calculated cells are formulas that reference Inputs.", note)
    readme.write(
        3, 0, "See the export checks for independent recalculation and changed-input verification.", note
    )
    readme.set_column(0, 0, 88)

    inputs = book.add_worksheet("Inputs")
    inputs.write(0, 0, "Input", header)
    inputs.write(0, 1, "Value", header)
    rows = [
        (2, "total_energy_bill_gbp", customer["total_energy_bill_gbp"]),
        (3, "addressable_share", customer["addressable_share"]),
        (4, "reduction_on_addressable", customer["reduction_on_addressable"]),
        (5, "annual_subscription_gbp", customer["annual_subscription_gbp"]),
        (6, "annual_maintenance_gbp", customer["annual_maintenance_gbp"]),
        (7, "installation_gbp", customer["installation_gbp"]),
    ]
    for row, label, value in rows:
        inputs.write(row, 0, label)
        inputs.write_number(row, 1, float(Decimal(str(value))))

    sources = book.add_worksheet("Sources")
    sources.write(0, 0, "These inputs are assumptions. They are not citations of observed savings.", note)
    if fictional:
        sources.write(1, 0, f"{DEMO_LABEL} fictional case", header)

    customer_sheet = book.add_worksheet("Customer Value")
    customer_sheet.write(0, 0, "Metric", header)
    customer_sheet.write(0, 1, "Formula", header)
    bill = Decimal(str(customer["total_energy_bill_gbp"]))
    share = Decimal(str(customer["addressable_share"]))
    reduction = Decimal(str(customer["reduction_on_addressable"]))
    subscription = Decimal(str(customer["annual_subscription_gbp"]))
    maintenance = Decimal(str(customer["annual_maintenance_gbp"]))
    installation = Decimal(str(customer["installation_gbp"]))
    addressable = round_money(bill * share)
    gross = round_money(addressable * reduction)
    recurring = gross - subscription - maintenance
    benefit = recurring - installation
    costs = subscription + maintenance + installation
    roi = "" if costs == 0 else benefit / costs
    payback: Decimal | str = "no_payback" if recurring <= 0 else installation / recurring * 12

    def formula(sheet, row: int, col: int, expression: str, value: Decimal | str | int, fmt=None) -> None:
        if isinstance(value, Decimal):
            cached: float | str | int = float(value)
        else:
            cached = value
        sheet.write_formula(row, col, expression, fmt, cached)

    formula(customer_sheet, 1, 1, "=ROUND(Inputs!B3*Inputs!B4,2)", addressable, money)
    customer_sheet.write(1, 0, "Addressable annual bill")
    formula(customer_sheet, 2, 1, "=ROUND(B2*Inputs!B5,2)", gross, money)
    customer_sheet.write(2, 0, "Gross annual saving")
    formula(customer_sheet, 3, 1, "=B3-Inputs!B6-Inputs!B7", recurring, money)
    customer_sheet.write(3, 0, "Recurring annual net saving")
    formula(customer_sheet, 4, 1, "=B4-Inputs!B8", benefit, money)
    customer_sheet.write(4, 0, "First-year net benefit")
    formula(customer_sheet, 5, 1, "=Inputs!B6+Inputs!B7+Inputs!B8", costs, money)
    customer_sheet.write(5, 0, "First-year costs")
    formula(customer_sheet, 6, 1, '=IF(B6=0,"",B5/B6)', roi)
    customer_sheet.write(6, 0, "First-year ROI")
    formula(customer_sheet, 7, 1, '=IF(B4<=0,"no_payback",Inputs!B8/B4*12)', payback)
    customer_sheet.write(7, 0, "Simple payback months")

    vendor_rows = [
        (10, "new_sites_per_month", int(vendor["new_sites_per_month"])),
        (11, "prepaid_subscription_gbp", Decimal(str(vendor["prepaid_subscription_gbp"]))),
        (13, "installation_fee_gbp", Decimal(str(vendor["installation_fee_gbp"]))),
        (14, "installation_direct_cost_gbp", Decimal(str(vendor["installation_direct_cost_gbp"]))),
        (15, "recurring_direct_cost_gbp", Decimal(str(vendor["recurring_direct_cost_gbp"]))),
        (16, "cac_per_new_site_gbp", Decimal(str(vendor["cac_per_new_site_gbp"]))),
        (17, "fixed_opex_per_month_gbp", Decimal(str(vendor["fixed_opex_per_month_gbp"]))),
        (18, "opening_cash_gbp", Decimal(str(vendor["opening_cash_gbp"]))),
    ]
    for row, label, value in vendor_rows:
        inputs.write(row, 0, label)
        inputs.write_number(row, 1, float(value))

    annual_fee = Decimal(str(vendor["prepaid_subscription_gbp"]))
    inputs.write(12, 0, "Average monthly fee (annual fee / 12)")
    formula(inputs, 12, 1, "=B12/12", annual_fee / 12, money)
    inputs.write(19, 0, "Renew expiring contracts (1 = renew, 0 = expire)")
    inputs.write_number(19, 1, int(bool(vendor.get("renew_expiring"))))
    inputs.write_row("D2", ["Contract month", "Earned to date", "Earned this month"], header)
    for age in range(1, 13):
        excel = age + 2
        inputs.write_number(excel - 1, 3, age)
        cumulative = round_money(annual_fee * age / 12)
        formula(inputs, excel - 1, 4, f"=ROUND($B$12*D{excel}/12,2)", cumulative, money)
        expression = "=E3" if age == 1 else f"=E{excel}-E{excel - 1}"
        formula(inputs, excel - 1, 5, expression, allocation(annual_fee, age), money)

    sales = book.add_worksheet("Sales")
    revenue = book.add_worksheet("Revenue")
    cost_sheet = book.add_worksheet("Costs")
    cash = book.add_worksheet("Cash Flow")
    scenarios = book.add_worksheet("Scenarios")
    dashboard = book.add_worksheet("Dashboard")
    checks = book.add_worksheet("Checks")
    for sheet, title in (
        (sales, "Sales"),
        (revenue, "Revenue"),
        (cost_sheet, "Costs"),
        (cash, "Cash Flow"),
        (scenarios, "Scenarios"),
        (dashboard, "Dashboard"),
        (checks, "Checks"),
    ):
        sheet.write(0, 0, title, header)
        if fictional:
            sheet.write(1, 0, f"{DEMO_LABEL} fictional scenario")

    forecast = vendor_forecast_for(vendor)
    periods = forecast.months
    for sheet, captions in (
        (
            sales,
            ["Month", "New sites", "Expired sites", "Active sites", "Site-months", "New terms", "Renewals"],
        ),
        (revenue, ["Month", "Subscription cash", "Earned subscription", "Installations", "Deferred revenue"]),
        (cost_sheet, ["Month", "Service costs", "Installations", "Acquisition cost", "Operating expenses"]),
        (cash, ["Month", "Opening cash", "Receipts", "Payments", "Closing cash"]),
    ):
        sheet.write_row("A4", captions, header)
        sheet.freeze_panes(4, 1)
        sheet.set_column(0, len(captions) - 1, 20)
    inputs.set_column("A:A", 49)
    inputs.set_column("B:B", 18)
    inputs.set_column("D:F", 20)
    customer_sheet.set_column("A:A", 36)
    customer_sheet.set_column("B:B", 20)
    sources.set_column("A:A", 82)
    dashboard.set_column("A:A", 39)
    dashboard.set_column("B:B", 19)
    checks.set_column("A:B", 28)
    scenarios.set_column("A:E", 23)
    scenarios.write_row(
        "A1",
        [
            "Reduction",
            "Gross annual saving",
            "Recurring net saving",
            "First-year benefit",
            "Payback · months",
        ],
        header,
    )

    last_excel = 4 + len(periods)
    year_last = 4 + min(12, len(periods))
    for index, period in enumerate(periods):
        row = 4 + index
        excel = row + 1
        previous = excel - 1
        starts = period.flows.starts
        expired = period.flows.expired_sites
        active = period.closing.active_sites
        renewals = period.flows.renewed_sites
        receipts = period.flows.subscription_receipts
        earned = period.flows.subscription_revenue
        installation_revenue = period.flows.installation_revenue
        deferred = period.closing.deferred_revenue
        recurring_cost = period.flows.recurring_direct_cost
        installation_paid = period.flows.installation_direct_cost
        acquisition = period.flows.acquisition_expense
        opex = period.flows.fixed_opex
        inflow = period.flows.cash_receipts
        outflow = period.flows.direct_cost_payments + acquisition + opex
        closing_cash = period.closing.cash
        matured = f"F{excel - 12}" if index >= 12 else "0"
        formula(sales, row, 6, f"=Inputs!$B$20*{matured}", renewals)
        formula(sales, row, 5, f"=B{excel}+G{excel}", starts + renewals)
        for sheet in (revenue, cost_sheet, cash):
            formula(sheet, row, 0, f"=Sales!A{excel}", period.first_month)
        if index == 0:
            formula(sales, row, 0, "=1", period.first_month)
            formula(sales, row, 3, f"=B{excel}-C{excel}", active)
            formula(cash, row, 1, "=Inputs!$B$19", period.opening.cash, money)
            formula(revenue, row, 4, f"=B{excel}-C{excel}", deferred, money)
        else:
            formula(sales, row, 0, f"=A{previous}+1", period.first_month)
            formula(sales, row, 3, f"=D{previous}+B{excel}-C{excel}", active)
            formula(cash, row, 1, f"=E{previous}", period.opening.cash, money)
            formula(revenue, row, 4, f"=E{previous}+B{excel}-C{excel}", deferred, money)
        formula(sales, row, 1, "=Inputs!$B$11", starts)
        formula(sales, row, 2, f"={matured}-G{excel}", expired)
        formula(sales, row, 4, f"=D{excel}", period.flows.service_site_months)
        formula(revenue, row, 1, f"=Sales!F{excel}*Inputs!$B$12", receipts, money)
        terms = [f"Sales!F{excel - age}*Inputs!$F${age + 3}" for age in range(min(index + 1, 12))]
        formula(revenue, row, 2, "=" + "+".join(terms), earned, money)
        formula(revenue, row, 3, f"=Sales!B{excel}*Inputs!$B$14", installation_revenue, money)
        formula(cost_sheet, row, 1, f"=Sales!E{excel}*Inputs!$B$16", recurring_cost, money)
        formula(cost_sheet, row, 2, f"=Sales!B{excel}*Inputs!$B$15", installation_paid, money)
        formula(cost_sheet, row, 3, f"=Sales!B{excel}*Inputs!$B$17", acquisition, money)
        formula(cost_sheet, row, 4, "=Inputs!$B$18", opex, money)
        formula(cash, row, 2, f"=Revenue!B{excel}+Revenue!D{excel}", inflow, money)
        formula(cash, row, 3, f"=Costs!B{excel}+Costs!C{excel}+Costs!D{excel}+Costs!E{excel}", outflow, money)
        formula(cash, row, 4, f"=B{excel}+C{excel}-D{excel}", closing_cash, money)

    scenario_rates = (Decimal("0.10"), Decimal("0.20"), Decimal("0.25"))
    for offset, rate in enumerate(scenario_rates):
        row = 1 + offset
        excel = row + 1
        scenario_gross = round_money(addressable * rate)
        scenario_recurring = scenario_gross - subscription - maintenance
        scenario_benefit = scenario_recurring - installation
        scenario_payback: Decimal | str = (
            "no_payback" if scenario_recurring <= 0 else installation / scenario_recurring * 12
        )
        scenarios.write_number(row, 0, float(rate))
        formula(scenarios, row, 1, f"=ROUND('Customer Value'!$B$2*A{excel},2)", scenario_gross, money)
        formula(scenarios, row, 2, f"=B{excel}-Inputs!$B$6-Inputs!$B$7", scenario_recurring, money)
        formula(scenarios, row, 3, f"=C{excel}-Inputs!$B$8", scenario_benefit, money)
        formula(scenarios, row, 4, f'=IF(C{excel}<=0,"no_payback",Inputs!$B$8/C{excel}*12)', scenario_payback)

    formula(dashboard, 1, 1, "='Customer Value'!B3", gross, money)
    dashboard.write(1, 0, "Gross annual saving")
    earned_year = sum((item.flows.subscription_revenue for item in periods[:12]), Decimal(0))
    formula(dashboard, 2, 1, f"=SUM(Revenue!C5:C{year_last})", earned_year, money)
    dashboard.write(2, 0, "Earned subscription, year one")
    formula(dashboard, 3, 1, f"='Cash Flow'!E{last_excel}", periods[-1].closing.cash, money)
    dashboard.write(3, 0, "Closing cash")

    year = forecast.years[0]
    dashboard.write(4, 0, "Operating result · first forecast year")
    formula(
        dashboard,
        4,
        1,
        f"=SUM(Revenue!C5:D{year_last})-SUM(Costs!B5:E{year_last})",
        year.flows.operating_result,
        money,
    )
    dashboard.write(5, 0, "Operating cash movement · first forecast year")
    formula(
        dashboard, 5, 1, f"='Cash Flow'!E{year_last}-Inputs!B19", year.flows.operating_cash_movement, money
    )
    dashboard.write(6, 0, "Deferred revenue · first year close")
    formula(dashboard, 6, 1, f"=Revenue!E{year_last}", year.closing.deferred_revenue, money)

    check_value = "no_payback" if recurring <= 0 else "check"
    formula(checks, 3, 0, '=IF(\'Customer Value\'!B4<=0,"no_payback","check")', check_value)
    formula(checks, 3, 1, "='Customer Value'!B4", recurring, money)
    book.close()
    return inspect_workbook_formulas(path)


def inspect_workbook_formulas(path: Path) -> str:
    book = load_workbook(path, data_only=False)
    sheet = book["Customer Value"]
    gross = sheet["B3"].value
    addressable = sheet["B2"].value
    if not isinstance(gross, str) or not gross.startswith("="):
        return "failed"
    if "Inputs!" not in gross or "14400" in gross.replace(" ", ""):
        return "failed"
    if not isinstance(addressable, str) or not addressable.startswith("="):
        return "failed"
    required = {
        "Read Me",
        "Inputs",
        "Sources",
        "Customer Value",
        "Sales",
        "Revenue",
        "Costs",
        "Cash Flow",
        "Scenarios",
        "Dashboard",
        "Checks",
    }
    if not required.issubset(set(book.sheetnames)):
        return "failed"
    expected = {
        "Customer Value": ("B2", "B3", "B4", "B5", "B6", "B7", "B8"),
        "Checks": ("A4", "B4"),
        "Dashboard": ("B2", "B3", "B4"),
        "Scenarios": ("B2", "C2", "D2", "E2", "B3", "C3", "D3", "E3", "B4", "C4", "D4", "E4"),
    }
    for name, cells in expected.items():
        for ref in cells:
            if not _is_formula(book[name][ref].value):
                return "failed"
    if not _monthly_formulas(book):
        return "failed"
    check = book["Checks"]["A4"].value
    if not isinstance(check, str) or "Customer Value" not in check:
        return "failed"
    return "passed"


def _is_formula(value: object) -> bool:
    return isinstance(value, str) and value.startswith("=")


def _monthly_formulas(book) -> bool:
    """Every generated month row keeps a formula in each calculated column."""
    row = 5
    seen = False
    while _is_formula(book["Sales"][f"A{row}"].value):
        seen = True
        for column in "ABCDE":
            if not _is_formula(book["Sales"][f"{column}{row}"].value):
                return False
        for sheet in ("Revenue", "Costs", "Cash Flow"):
            for column in "BCDE":
                if not _is_formula(book[sheet][f"{column}{row}"].value):
                    return False
        row += 1
    return seen


def write_report(path: Path, project_name: str, model: dict) -> None:
    fictional = bool(model.get("fictional"))
    document = Document()
    document.add_paragraph(DEMO_LABEL if fictional else "VentureLab")
    document.add_heading(project_name, 0)
    document.add_paragraph(
        "Fictional practice brief. Figures are conditional calculations from labelled assumptions. "
        "They are not observed commercial performance and this is not a Cambridge submission."
        if fictional
        else "Practice brief generated from the stored model version."
    )
    customer = model["customer"]
    vendor = model["vendor"]
    document.add_heading("Customer economics", level=1)
    document.add_paragraph(f"Gross annual saving: {format_gbp(customer['gross_annual_saving_gbp'])}")
    document.add_paragraph(
        f"Recurring annual net saving: {format_gbp(customer['recurring_annual_net_saving_gbp'])}"
    )
    document.add_paragraph(f"First-year net benefit: {format_gbp(customer['first_year_net_benefit_gbp'])}")
    document.add_paragraph(customer.get("statement", ""))
    document.add_heading("Venture economics", level=1)
    document.add_paragraph(f"Operating result: {format_gbp(vendor['operating_result_gbp'])}")
    document.add_paragraph(f"Operating cash movement: {format_gbp(vendor['operating_cash_movement_gbp'])}")
    document.add_paragraph(
        f"Closing deferred subscription revenue: "
        f"{format_gbp(vendor['closing_deferred_subscription_revenue_gbp'])}"
    )
    if vendor.get("cash_increased_while_loss"):
        document.add_paragraph(
            "Cash increased while the operating result is a loss because prepaid "
            "subscriptions are not the same as earned revenue. Do not describe the "
            "business as profitable on that basis."
        )
    document.add_heading("Evidence limits", level=1)
    document.add_paragraph(
        "No customer interviews and no observed saving are included. Support status remains unreviewed."
    )
    document.save(path)


def write_deck(path: Path, project_name: str, model: dict) -> None:
    fictional = bool(model.get("fictional"))
    presentation = Presentation()
    presentation.slide_width = Inches(13.333)
    presentation.slide_height = Inches(7.5)

    navy, teal, paper, ink, muted = ("15343D", "168576", "F6F7F1", "18343A", "526568")

    def shape(slide, x, y, w, h, color):
        box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        box.fill.solid()
        box.fill.fore_color.rgb = RGBColor.from_string(color)
        box.line.fill.background()

    def text(slide, content, x, y, w, h, size, color, bold=False):
        frame = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
        frame.word_wrap = True
        frame.margin_left = frame.margin_right = Inches(0)
        frame.margin_top = frame.margin_bottom = Inches(0)
        run = frame.paragraphs[0].add_run()
        run.text = content
        run.font.name = "Liberation Sans"
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = RGBColor.from_string(color)

    def page(title, dark=False):
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string(navy if dark else paper)
        shape(slide, 0.8, 0.7, 0.12, 0.38, "82D5B6" if dark else teal)
        text(slide, "VentureLab", 1.06, 0.7, 3, 0.4, 20, "FFFFFF" if dark else ink, True)
        text(
            slide,
            DEMO_LABEL if fictional else "Conditional model",
            8.6,
            0.76,
            4,
            0.38,
            16,
            "B9DCDB" if dark else muted,
        )
        if title:
            text(slide, title, 0.8, 1.55, 11.7, 0.85, 40, ink, True)
        return slide

    def metric_pair(title, metrics, explanation):
        slide = page(title)
        for n, (label, value) in enumerate(metrics):
            x = 0.82 + n * 5.92
            shape(slide, x, 2.68, 5.65, 2.46, "FFFFFF")
            shape(slide, x, 2.68, 0.08, 2.46, teal)
            text(slide, label, x + 0.27, 3.02, 5.15, 0.55, 20, muted)
            text(slide, format_gbp(value), x + 0.27, 3.65, 5.15, 1.05, 37, ink, True)
        text(slide, explanation, 0.82, 5.57, 11.45, 1.1, 22, muted)

    customer = model["customer"]
    vendor = model["vendor"]
    cover = page(None, dark=True)
    text(cover, project_name, 0.8, 1.95, 11.7, 2.5, 43 if len(project_name) < 80 else 29, "FFFFFF", True)
    text(cover, "Customer savings and venture cash flow", 0.82, 4.62, 11.3, 0.65, 28, "82D5B6")
    text(
        cover,
        "A fictional commercial feasibility case."
        if fictional
        else "Conditional on the documented assumptions.",
        0.82,
        5.58,
        11,
        0.65,
        21,
        "E3F0ED",
    )
    metric_pair(
        "Customer economics",
        [
            ("Gross annual saving", customer["gross_annual_saving_gbp"]),
            ("First-year net benefit", customer["first_year_net_benefit_gbp"]),
        ],
        "The first-year benefit deducts installation, subscription and maintenance from the assumed saving.",
    )
    metric_pair(
        "Venture economics",
        [
            ("Operating result", vendor["operating_result_gbp"]),
            ("Operating cash movement", vendor["operating_cash_movement_gbp"]),
        ],
        "Annual subscriptions are collected in advance. Service revenue is earned across the contract term.",
    )
    last = page("Evidence to collect")
    for n, (title, description) in enumerate(
        (
            ("Measure the saving", "Compare metered baseline and pilot usage under equivalent conditions."),
            ("Test willingness to pay", "Interview buyers and record who controls procurement and budget."),
        )
    ):
        y = 2.8 + n * 1.5
        shape(last, 0.8, y, 0.07, 1.05, teal)
        text(last, title, 1.1, y, 4.3, 1.1, 24, ink, True)
        text(last, description, 5.4, y, 6.8, 1.15, 22, muted)
    presentation.save(path)


def extract_docx_text(path: Path) -> str:
    document = Document(path)
    return "\n".join(paragraph.text for paragraph in document.paragraphs)


def extract_pptx_text(path: Path) -> str:
    presentation = Presentation(path)
    chunks: list[str] = []
    for slide in presentation.slides:
        for shape in slide.shapes:
            if hasattr(shape, "text"):
                chunks.append(shape.text)
    return "\n".join(chunks)
