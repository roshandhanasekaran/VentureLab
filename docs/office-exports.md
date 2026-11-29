# Financial exports

The project finance calculation and the fixture workflow produce a workbook, a commercial brief, a pitch deck, a video script, monthly CSV data and the model as JSON. Each artifact points to the assumption version used for calculation and has a SHA-256 checksum. The workbench can open checked PDF previews of the brief and deck.

The workbook exposes the customer assumptions and annual vendor terms on the Inputs sheet. Sales, earned revenue, cash receipts, direct costs and balances use formulas. Renewal and expiry follow their cohorts at month 13 and beyond. The earned-revenue schedule allocates rounded cumulative amounts so that a full year's recognition ties to the annual fee, including residual pennies.

## Verify an export

Install LibreOffice Calc, Writer and Impress. VentureLab looks for the `libreoffice` or `soffice` command on PATH. Set `VENTURELAB_OFFICE_BINARY` to select a particular installation. Verification uses an isolated user profile for each conversion and opens only the Office files VentureLab generated itself.

Open Financials, calculate the project and inspect the resulting deliverables. In `export-checks.json`, `baseline_cells` and `changed_cells` count the compared cells. The verifier clears cached values, changes the saving rate, customer starts and renewal policy in a temporary copy, asks Calc to evaluate both files, and compares their results with the Python engine. The downloadable workbook contains the recalculated original scenario. Its comparison includes customer ROI and payback, every month's earned revenue, receipts, deferred revenue, closing cash and all three customer savings scenarios.

The PDF check renders the Word and PowerPoint originals. It counts pages, checks each page contains text, and compares the material figures and fixture marking in both outputs with the same model. The checks receipt carries the assumption version alongside these results. When the converter is missing, Office files remain available as drafts with `not_run`. A conversion error or numerical mismatch records `failed` and its reason.

Start the service and open the report or deck in Deliverables. Clients can also use the authenticated `pdf_path` returned in the artifact or its preview metadata. The download response includes the SHA-256 of the stored file. Historical artifacts retain their original bytes when assumptions change.

Run the end-to-end Office checks from the repository root.

```sh
uv run --frozen pytest -q tests/unit/test_office_exports.py
```

The dedicated acceptance test uses the real converter and HTTP download routes. Without LibreOffice it records a skip. The ordinary API fixtures exercise generation and explicit draft status with conversion unavailable.

[Download the verified fictional case](examples/fictional-building-controls.zip). The bundle includes the editable workbook, report and deck alongside two rendered PDFs, model data, a script, individual file hashes and the calculation receipt. The recorded run compares 85 values in the original scenario and 85 after changing inputs.

Project finance exports use GBP and annually prepaid, 12-month contracts. Supply the annual fee to calculate monthly earned revenue. The optional `monthly_earn_gbp` field records the first month's share; later months can differ by one penny as cumulative revenue is rounded. For example, an annual £100.02 fee earns £8.34 in month one and £8.33 in month two for a single site. The full year earns £100.02. With renewal enabled, every expiring cohort renews, including previously renewed cohorts.

Historical assumptions retain their original values. The API exposes `calculation_validation` on each version. A currency, term length or monthly amount incompatible with the calculation requires a corrected version before the project can recalculate or begin a new financial workflow. Previously saved reports remain accessible. Fictional project, customer, vendor or linked evidence inputs mark the resulting model, financial files and workflow as `DEMO / FIXTURE`. If a historical file predates this labelling, its download and preview metadata flag the discrepancy and preserve the original bytes.
