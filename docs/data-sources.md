# Reference data

The local library holds global benchmarks. Keep private BOQs and quotations out of
these imports. The four records in `backend/examples/reference-demo.csv` are invented
material rates for testing. They are independent of the sample BOQ.

## Run locally

From the repository root with Docker Desktop running, use the following commands.
Paths passed to the import scripts resolve relative to `backend/`.

```powershell
npm run projects:start
npm run references:validate -- examples/reference-demo.csv examples/reference-demo.json
npm run references:import -- examples/reference-demo.csv examples/reference-demo.json
npm run references:import -- examples/reference-demo.csv examples/reference-demo.json
npm run dev
```

The first command starts the local database and applies migrations. Validation prints
a JSON report without writing to the database and exits nonzero on rejected rows.
Import writes valid rows, quarantines invalid ones and fails if no valid rows remain.
A repeat produces a duplicate audit event. In **Reference sources**, refresh to see
each completed snapshot, search by code, unit or description, and inspect recent runs.
The latest import label refers to import time within a source and edition. It says
nothing about the current market or the date a price takes effect.

## Prepare a source

Obtain a permitted copy directly from the publisher. Confirm the edition, region,
price basis, usage terms and page numbers manually. Two candidate publications are
[Colombo BSR 2026](https://eng.chiefsec.wp.gov.lk/si/wp-content/uploads/2026/02/BSR-2026-COLOMBO.pdf) and the
[Western Province price list 2025](https://eng.chiefsec.wp.gov.lk/si/wp-content/uploads/2025/04/Material-price-list-2025.pdf).
Neither publication is bundled. The layouts and usage permissions need verification
against the original files. Some price lists mix equipment, labour and materials.
Select only pages or records of the declared type. Never compare a composite work
item directly with a material-only price.

Store the source file and a JSON manifest under the ignored `data/raw/` directory.
Copy the sample manifest and set these fields.

- Use a stable `source_key` for each schedule or distinct section. Set the edition,
  title, publisher, region, page count, currency (LKR) and usage notes.
- For real sources set `synthetic` to false, provide a public HTTPS `source_url` and
  `retrieved_at` including the time zone. Include `effective_from` and `effective_to`
  only where documented, using YYYY-MM-DD.
- Choose `material_reference_rate` or `schedule_work_item_rate`.
- For a PDF, add `pages` as a list of up to 50 distinct one-based page numbers.
  Use text PDFs with ruled tables and a header row containing code, description,
  unit and rate. Six-column work schedules use the final metric unit and rate.
  Image-only pages and unrecognized layouts need manual review. Confirm the number
  of rows and check the extracted prices against the original before relying on them.
- For a reviewed UTF-8 CSV extract omit `pages`. Use the exact header
  `code,description,unit,amount,page` with original page references.
  The file hash identifies the supplied extract. Keep the publication separately.
- Limit each file to 32 MiB and 5,000 rows. Validate before importing. Example command
  for a locally supplied PDF and manifest is
  `npm run references:validate -- ../data/raw/schedule.pdf ../data/raw/schedule.json`.
  Replace `references:validate` with `references:import` to load it.

## Integrity and access

Only the local operator command uses the local administrative database connection.
The API login has read-only access to global sources, runs and accepted rates.
The local workbench exposes these records to anyone using this computer.
Raw inputs are archived by SHA-256 under `data/raw/references/` outside Git.
Keep this directory and the database volume together when backing up.

The source key, edition, file digest and parser version identify a completed import.
A second digest over sorted normalized rates catches reordered clean datasets.
Reformatted inputs with rejections are reviewed separately. A corrected price produces
a new snapshot. Repeated item codes within a file are all quarantined to avoid silently
choosing a price. Missing effective dates remain unknown. Inspect rejected records by
run ID in `constructiq.ingestion_rejections` or run validation on the archived input
with the original file extension and manifest. Parser failures can be retried.
