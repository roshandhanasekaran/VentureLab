"""Actual Calc, Writer and Impress acceptance plus converter lifecycle checks."""

from __future__ import annotations

import hashlib
import io
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from venturelab.artifacts import office
from venturelab.artifacts.render import converter_capability, write_workbook
from venturelab.finance.presentation import present_case
from venturelab.fixture_case import CUSTOMER, VENDOR


def _require_office():
    if not converter_capability()["libreoffice_binary"]:
        pytest.skip("LibreOffice is required for actual Office acceptance")


def test_downloaded_case_files_are_rendered_and_recalculated(client, monkeypatch):
    _require_office()
    monkeypatch.setattr(office, "converter_capability", converter_capability)
    project = client.post(
        "/api/projects", json={"name": "Predictive Building Controls", "fictional": True}
    ).json()
    prefix = f"/api/projects/{project['id']}"
    assert (
        client.post(prefix + "/assumptions", json={"customer": CUSTOMER, "vendor": VENDOR}).status_code == 201
    )
    generated = client.post(prefix + "/finance/calculate", json={})
    assert generated.status_code == 200, generated.text
    artifacts = {a["kind"]: a for a in generated.json()["artifacts"]}
    for a in artifacts.values():
        download = client.get(a["download_path"])
        assert (
            download.status_code == 200 and hashlib.sha256(download.content).hexdigest() == a["content_hash"]
        )
    receipt = client.get(artifacts["export_checks"]["download_path"]).json()
    assert receipt["workbook"]["status"] == artifacts["workbook"]["recalculation_status"] == "passed"
    assert receipt["workbook"]["changed_cells"] == receipt["workbook"]["baseline_cells"] >= 85
    assert receipt["workbook"]["changed_inputs"]["reduction_on_addressable"] == "0.10"
    assert receipt["pdf_previews"]["status"] == "passed"
    book = load_workbook(
        io.BytesIO(client.get(artifacts["workbook"]["download_path"]).content), data_only=True
    )
    assert [book["Customer Value"][f"B{i}"].value for i in range(2, 8)] == [
        72000,
        14400,
        8400,
        2400,
        12000,
        0.2,
    ]
    assert [book["Dashboard"][f"B{i}"].value for i in range(4, 8)] == [198700, -33300, 98700, 132000]
    book.close()
    for kind, pages in (("report", 1), ("deck", 4)):
        a = artifacts[kind]
        metadata = client.get(f"/api/artifacts/{a['id']}/preview").json()
        assert metadata["pdf_rendered"] and metadata["pdf_path"] == a["pdf_path"]
        response = client.get(a["pdf_path"])
        assert response.status_code == 200 and response.headers["content-type"].startswith("application/pdf")
        assert response.headers["X-VentureLab-Demo-Label"] == "DEMO / FIXTURE"
        pdf = PdfReader(io.BytesIO(response.content))
        assert len(pdf.pages) == pages
        text = " ".join(" ".join((p.extract_text() or "").split()) for p in pdf.pages)
        assert all(v in text for v in ("DEMO / FIXTURE", "£14,400", "£2,400", "-£33,300", "£98,700"))
    assert "£2,400" in client.get(artifacts["video_script"]["download_path"]).text


def test_partial_first_year_summary_covers_both_months():
    model = present_case(CUSTOMER, {**VENDOR, "horizon_months": 2}, {})
    period = model["vendor"]
    # Ten installations, 15 active site-months and two months of fixed expenditure.
    assert Decimal(period["earned_subscription_revenue_gbp"]) == 6000
    assert Decimal(period["operating_result_gbp"]) == -22050
    assert Decimal(period["operating_cash_movement_gbp"]) == 19950
    assert Decimal(period["closing_cash_gbp"]) == 119950


def test_malformed_conversion_outputs_are_failed_checks(tmp_path, monkeypatch):
    monkeypatch.setattr(office, "converter_capability", lambda: {"libreoffice_binary": "converter"})

    def corrupt(binary, sources, out, profile, file_type):
        out.mkdir()
        for source in sources:
            (out / source.with_suffix("." + file_type.split(":")[0]).name).write_bytes(b"truncated")

    monkeypatch.setattr(office, "_convert", corrupt)
    xlsx = tmp_path / "model.xlsx"
    write_workbook(xlsx, CUSTOMER, VENDOR, True)
    assert office.check_workbook(xlsx, CUSTOMER, VENDOR)["status"] == "failed"
    previews = office.render_previews(
        tmp_path / "brief.docx", tmp_path / "deck.pptx", present_case(CUSTOMER, VENDOR, {"fictional": True})
    )
    assert previews["status"] == "failed"
    assert not list(tmp_path.glob("*.pdf"))


def test_calc_rejects_formula_that_passes_only_original_case(tmp_path):
    _require_office()
    path = tmp_path / "model.xlsx"
    vendor = {**VENDOR, "horizon_months": 25, "renew_expiring": True, "prepaid_subscription_gbp": "4800.01"}
    write_workbook(path, CUSTOMER, vendor, True)
    assert office.check_workbook(path, CUSTOMER, vendor)["status"] == "passed"
    book = load_workbook(path, data_only=True)
    assert book["Revenue"]["B17"].value == 48000.10
    assert book["Revenue"]["B29"].value == 72000.15
    assert book["Sales"]["D29"].value == 125
    book.close()
    book = load_workbook(path)
    book["Customer Value"]["B3"] = "=Inputs!B3*0.12"
    book.save(path)
    book.close()
    failure = office.check_workbook(path, CUSTOMER, vendor)
    assert failure["status"] == "failed" and "B3" in failure["reason"]


@pytest.mark.skipif(
    sys.platform != "linux", reason="uses Linux process state to verify descendant termination"
)
def test_converter_supervisor_kills_descendants_when_parent_pipe_closes(tmp_path):
    marker = tmp_path / "pids"
    script = (
        "import os,sys,time,subprocess;from pathlib import Path;"
        "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(90)']);"
        "Path(sys.argv[1]).write_text(str(os.getpid())+' '+str(child.pid));time.sleep(90)"
    )
    with subprocess.Popen(
        [
            sys.executable,
            "-m",
            "venturelab.artifacts._office_runner",
            "15",
            sys.executable,
            "-c",
            script,
            str(marker),
        ],
        stdin=subprocess.PIPE,
        start_new_session=True,
    ) as runner:
        deadline = time.monotonic() + 5
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert marker.is_file()
        runner.stdin.close()
        assert runner.wait(timeout=5) == 124
    for pid in map(int, marker.read_text().split()):
        path = Path(f"/proc/{pid}/stat")
        assert not path.exists() or path.read_bytes().rsplit(b")", 1)[1].split()[0] == b"Z"
