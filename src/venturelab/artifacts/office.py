"""Verify generated Office files in isolated LibreOffice processes."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from openpyxl import load_workbook
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from venturelab.artifacts.render import converter_capability, format_gbp, inspect_workbook_formulas
from venturelab.finance.presentation import DEMO_LABEL, present_case

_OFFICE_SLOT = threading.BoundedSemaphore(1)
_CONVERSION_TIMEOUT = 60


class OfficeCheckError(ValueError):
    """A converter failed or its output did not match the finance engine."""


def _convert(binary: str, sources: list[Path], output: Path, profile: Path, file_type: str) -> None:
    output.mkdir(parents=True, exist_ok=True)
    args = [
        binary,
        f"-env:UserInstallation={profile.as_uri()}",
        "--headless",
        "--norestore",
        "--convert-to",
        file_type,
        "--outdir",
        str(output),
        *(str(path.resolve()) for path in sources),
    ]
    environment = dict(os.environ, MAX_CONCURRENCY="2", OMP_NUM_THREADS="2", SAL_DISABLE_OPENCL="1")
    if os.name == "posix":
        args = [sys.executable, "-m", "venturelab.artifacts._office_runner", str(_CONVERSION_TIMEOUT), *args]
    try:
        with (
            _OFFICE_SLOT,
            subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=os.name == "posix",
                env=environment,
            ) as process,
        ):
            try:
                code = process.wait(timeout=_CONVERSION_TIMEOUT + 5)
            finally:
                # Closing the pipe asks the POSIX supervisor to kill and reap the whole Office process group.
                process.stdin.close()
                if process.poll() is None:
                    if os.name != "posix":
                        process.kill()
                    process.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OfficeCheckError("The Office converter was unavailable or timed out.") from exc
    suffix = "." + file_type.split(":")[0]
    if code or not all((output / path.with_suffix(suffix).name).is_file() for path in sources):
        raise OfficeCheckError("The Office converter did not produce all expected files.")


def _verify_values(path: Path, customer: dict, vendor: dict) -> int:
    model = present_case(customer, vendor, {})
    c = model["customer"]
    v = model["vendor"]
    expected = {
        "Customer Value": {
            "B2": c["addressable_annual_bill_gbp"],
            "B3": c["gross_annual_saving_gbp"],
            "B4": c["recurring_annual_net_saving_gbp"],
            "B5": c["first_year_net_benefit_gbp"],
            "B6": c["first_year_costs_gbp"],
            "B7": c["first_year_roi"],
            "B8": c["simple_payback_months"] if c["simple_payback_months"] is not None else "no_payback",
        },
        "Dashboard": {
            "B2": c["gross_annual_saving_gbp"],
            "B3": v["earned_subscription_revenue_gbp"],
            "B4": model["vendor_months"][-1]["cash_gbp"],
            "B5": v["operating_result_gbp"],
            "B6": v["operating_cash_movement_gbp"],
            "B7": v["closing_deferred_subscription_revenue_gbp"],
        },
        "Sales": {},
        "Revenue": {},
        "Cash Flow": {},
        "Scenarios": {},
    }
    for n, month in enumerate(model["vendor_months"], 5):
        expected["Sales"][f"D{n}"] = month["active_sites"]
        expected["Revenue"].update(
            {
                f"B{n}": month["subscription_receipts_gbp"],
                f"C{n}": month["subscription_revenue_gbp"],
                f"E{n}": month["deferred_revenue_gbp"],
            }
        )
        expected["Cash Flow"][f"E{n}"] = month["cash_gbp"]
    for n, scenario in enumerate(model["scenarios"], 2):
        expected["Scenarios"].update(
            {
                f"B{n}": scenario["gross_annual_saving_gbp"],
                f"C{n}": scenario["recurring_annual_net_saving_gbp"],
                f"D{n}": scenario["first_year_net_benefit_gbp"],
                f"E{n}": scenario["simple_payback_months"]
                if scenario["simple_payback_months"] is not None
                else "no_payback",
            }
        )
    # Use an ordinary workbook to avoid rescanning a read-only sheet for each cell.
    book = load_workbook(path, data_only=True)
    try:
        for name, cells in expected.items():
            for cell, target in cells.items():
                actual = book[name][cell].value
                if target is None:
                    matches = actual is None or actual == ""
                elif target == "no_payback":
                    matches = actual == target
                else:
                    tolerance = (
                        Decimal("0.0000001")
                        if (name == "Customer Value" and cell in {"B7", "B8"})
                        or (name == "Scenarios" and cell.startswith("E"))
                        else Decimal("0.004")
                    )
                    matches = (
                        isinstance(actual, (float, int))
                        and abs(Decimal(str(actual)) - Decimal(str(target))) <= tolerance
                    )
                if not matches:
                    raise OfficeCheckError(f"{name}!{cell} did not match the Python model.")
    finally:
        book.close()
    return sum(len(cells) for cells in expected.values())


def check_workbook(path: Path, customer: dict, vendor: dict) -> dict:
    """Clear both caches, calculate baseline and changed inputs in Calc, and verify model outputs."""
    binary = converter_capability()["libreoffice_binary"]
    if not binary:
        return {"status": "not_run", "reason": "LibreOffice is unavailable; workbook is a draft."}
    try:
        if inspect_workbook_formulas(path) != "passed":
            raise OfficeCheckError("Workbook formula inspection failed.")
        with TemporaryDirectory(prefix="venturelab-calc-", dir=path.parent) as folder:
            root = Path(folder).resolve()
            original, changed = root / "baseline.xlsx", root / "changed.xlsx"
            book = load_workbook(path)
            try:
                # Saving in openpyxl clears formula caches; Calc must actually evaluate these workbooks.
                book.save(original)
                rate = (
                    "0.25" if Decimal(str(customer["reduction_on_addressable"])) == Decimal(".10") else "0.10"
                )
                sites = int(vendor["new_sites_per_month"])
                alternate = 1 if sites == 0 else sites - 1
                modified_vendor = {
                    **vendor,
                    "new_sites_per_month": alternate,
                    "renew_expiring": not vendor.get("renew_expiring", False),
                }
                book["Inputs"]["B5"] = float(rate)
                book["Inputs"]["B11"] = alternate
                book["Inputs"]["B20"] = int(modified_vendor["renew_expiring"])
                book.save(changed)
            finally:
                book.close()
            out = root / "calculated"
            _convert(binary, [original, changed], out, root / "profile", "xlsx:Calc MS Excel 2007 XML")
            baseline = _verify_values(out / original.name, customer, vendor)
            perturbation = _verify_values(
                out / changed.name, {**customer, "reduction_on_addressable": rate}, modified_vendor
            )
            if inspect_workbook_formulas(out / original.name) != "passed":
                raise OfficeCheckError("Recalculation failed to preserve workbook formulas.")
            (out / original.name).replace(path)
            return {
                "status": "passed",
                "baseline_cells": baseline,
                "changed_cells": perturbation,
                "changed_inputs": {
                    "reduction_on_addressable": rate,
                    "new_sites_per_month": alternate,
                    "renew_expiring": modified_vendor["renew_expiring"],
                },
            }
    except OfficeCheckError as exc:
        return {"status": "failed", "reason": str(exc)}
    except (OSError, BadZipFile, KeyError) as exc:
        return {"status": "failed", "reason": f"Workbook could not be verified ({type(exc).__name__})."}


def render_previews(report: Path, deck: Path, model: dict) -> dict:
    """Render both documents and require the model's labelled figures in the PDF text."""
    binary = converter_capability()["libreoffice_binary"]
    if not binary:
        return {"status": "not_run", "reason": "LibreOffice is unavailable."}
    figures = [
        model["customer"]["gross_annual_saving_gbp"],
        model["customer"]["first_year_net_benefit_gbp"],
        model["vendor"]["operating_result_gbp"],
        model["vendor"]["operating_cash_movement_gbp"],
    ]
    required = [format_gbp(v) for v in figures]
    if model["fictional"]:
        required.append(DEMO_LABEL)
    try:
        with TemporaryDirectory(prefix="venturelab-preview-", dir=report.parent) as folder:
            root = Path(folder).resolve()
            _convert(binary, [report, deck], root / "pdf", root / "profile", "pdf")
            pages = {}
            for source in (report, deck):
                pdf = root / "pdf" / source.with_suffix(".pdf").name
                with pdf.open("rb") as file:
                    reader = PdfReader(file)
                    pages[source.stem] = len(reader.pages)
                    page_text = [" ".join((page.extract_text() or "").split()) for page in reader.pages]
                text = " ".join(page_text)
                if not page_text or not all(page_text) or any(v not in text for v in required):
                    raise OfficeCheckError(
                        f"{source.stem} PDF did not preserve the model figures and labels."
                    )
            for source in (report, deck):
                destination = source.with_suffix(".pdf")
                (root / "pdf" / destination.name).replace(destination)
        return {"status": "passed", "pages": pages}
    except OfficeCheckError as exc:
        return {"status": "failed", "reason": str(exc)}
    except (OSError, PdfReadError) as exc:
        return {"status": "failed", "reason": f"PDF could not be verified ({type(exc).__name__})."}
