"""DOCX, PPTX, XLSX and model JSON. Recalculation is a separate, explicit status."""

from __future__ import annotations

import json
import shutil
from decimal import Decimal
from pathlib import Path

import pandas as pd
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation
from pptx.util import Inches, Pt

from venturelab.contracts import DEMO_LABEL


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
    binary = shutil.which("soffice") or shutil.which("libreoffice")
    reason = (
        "LibreOffice was not found, so formula recalculation and PDF preview were not run."
        if not binary
        else "LibreOffice is installed but UNO calculateAll is not wired, so recalculation was not run."
    )
    return {
        "libreoffice_binary": binary,
        "uno_calculate_all": False,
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
        "DEMO / FIXTURE — fictional assumptions, not observed performance."
        if fictional
        else "VentureLab"
    )
    readme.write(0, 0, banner, header)
    readme.write(2, 0, "Calculated cells are formulas that reference Inputs.", note)
    readme.write(3, 0, converter_capability()["reason"], note)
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
    sources.write(
        0, 0, "These inputs are assumptions. They are not citations of observed savings.", note
    )
    if fictional:
        sources.write(1, 0, f"{DEMO_LABEL} fictional case", header)

    customer_sheet = book.add_worksheet("Customer Value")
    customer_sheet.write(0, 0, "Metric", header)
    customer_sheet.write(0, 1, "Formula", header)
    customer_sheet.write(1, 0, "Addressable annual bill")
    customer_sheet.write_formula(1, 1, "=Inputs!B3*Inputs!B4", money)
    customer_sheet.write(2, 0, "Gross annual saving")
    customer_sheet.write_formula(2, 1, "=B2*Inputs!B5", money)
    customer_sheet.write(3, 0, "Recurring annual net saving")
    customer_sheet.write_formula(3, 1, "=B3-Inputs!B6-Inputs!B7", money)
    customer_sheet.write(4, 0, "First-year net benefit")
    customer_sheet.write_formula(4, 1, "=B4-Inputs!B8", money)
    customer_sheet.write(5, 0, "First-year costs")
    customer_sheet.write_formula(5, 1, "=Inputs!B6+Inputs!B7+Inputs!B8", money)
    customer_sheet.write(6, 0, "First-year ROI")
    customer_sheet.write_formula(6, 1, '=IF(B6=0,"",B5/B6)')
    customer_sheet.write(7, 0, "Simple payback months")
    customer_sheet.write_formula(7, 1, '=IF(B4<=0,"no_payback",Inputs!B8/B4*12)')

    for name in ("Sales", "Revenue", "Costs", "Cash Flow", "Scenarios", "Dashboard", "Checks"):
        sheet = book.add_worksheet(name)
        sheet.write(0, 0, name, header)
        if fictional:
            sheet.write(1, 0, f"{DEMO_LABEL} fictional scenario")
    book.get_worksheet_by_name("Checks").write_formula(3, 0, '=IF(B4<=0,"no_payback","check")')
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
    return "passed"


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
    document.add_paragraph(
        f"Gross annual saving: {format_gbp(customer['gross_annual_saving_gbp'])}"
    )
    document.add_paragraph(
        f"Recurring annual net saving: {format_gbp(customer['recurring_annual_net_saving_gbp'])}"
    )
    document.add_paragraph(
        f"First-year net benefit: {format_gbp(customer['first_year_net_benefit_gbp'])}"
    )
    document.add_paragraph(customer.get("statement", ""))
    document.add_heading("Venture economics", level=1)
    document.add_paragraph(f"Operating result: {format_gbp(vendor['operating_result_gbp'])}")
    document.add_paragraph(
        f"Operating cash movement: {format_gbp(vendor['operating_cash_movement_gbp'])}"
    )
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
        "No customer interviews and no observed saving are included. "
        "Support status remains unreviewed."
    )
    document.save(path)


def write_deck(path: Path, project_name: str, model: dict) -> None:
    fictional = bool(model.get("fictional"))
    presentation = Presentation()
    presentation.slide_width = Inches(13.333)
    presentation.slide_height = Inches(7.5)

    def _slide(title: str, lines: list[str]) -> None:
        layout = (
            presentation.slide_layouts[1]
            if len(presentation.slide_layouts) > 1
            else presentation.slide_layouts[0]
        )
        slide = presentation.slides.add_slide(layout)
        slide.shapes.title.text = title
        body = slide.placeholders[1] if len(slide.placeholders) > 1 else None
        text = "\n".join(lines)
        if body is not None and hasattr(body, "text_frame"):
            body.text_frame.text = text
            for paragraph in body.text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(18)
        else:
            box = slide.shapes.add_textbox(Inches(0.7), Inches(1.8), Inches(11), Inches(4.5))
            box.text_frame.text = text

    banner = f"{DEMO_LABEL} — fictional" if fictional else "VentureLab"
    customer = model["customer"]
    vendor = model["vendor"]
    _slide(project_name, [banner, "Not observed research. Not a Cambridge submission."])
    _slide(
        "Customer economics",
        [
            f"Gross annual saving {format_gbp(customer['gross_annual_saving_gbp'])}",
            f"First-year net benefit {format_gbp(customer['first_year_net_benefit_gbp'])}",
            "Conditional on the stored assumptions.",
        ],
    )
    _slide(
        "Venture economics",
        [
            f"Operating result {format_gbp(vendor['operating_result_gbp'])}",
            f"Cash movement {format_gbp(vendor['operating_cash_movement_gbp'])}",
            "Prepaid cash is not earned revenue.",
        ],
    )
    _slide(
        "What is missing",
        [
            "No customer interviews.",
            "No observed energy saving.",
            "Do not mark this deck as reviewed research.",
        ],
    )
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
