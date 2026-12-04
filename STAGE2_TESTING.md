# Stage 2: published URLs and selected-sheet exports

The normal `sync --url` command now recognizes published Docs/Sheets/Slides and
explicit Sheets selections. They use an **anonymous web provider**, separate from
the Drive API connector. No API key, OAuth token, or saved browser cookies are loaded
or sent for these sources. Existing file/folder and native export commands keep their
previous behavior.

No reinstall is needed for an editable installation. There are no new dependencies.

## 1. Published Docs

In a test document, choose **File → Share → Publish to web**, publish it, and copy
the published link. Sharing a file with “Anyone with the link” and publishing it are
different actions. Organization policy can restrict publication visibility.

```powershell
.\.venv\Scripts\cloudsync-lab sync `
  --url "https://docs.google.com/document/d/e/YOUR_PUBLICATION_ID/pub" `
  --cache cache/published-doc `
  --output published-doc-report.json
```

Expected representation: **HTML** of the published page. This is not a PDF/DOCX or
the original editable document. The HTML can reference external scripts, images and
styles; the tool does not produce a self-contained offline website.

## 2. Published Sheets

Publish a test spreadsheet using the same menu. You can publish the workbook or
individual sheets. Use the actual published link provided by Google.

```powershell
.\.venv\Scripts\cloudsync-lab sync `
  --url "https://docs.google.com/spreadsheets/d/e/YOUR_PUBLICATION_ID/pubhtml?gid=0&single=true" `
  --cache cache/published-sheet `
  --output published-sheet-report.json
```

For a published CSV, use the published `/pub` endpoint with an explicit sheet ID:

```powershell
.\.venv\Scripts\cloudsync-lab sync `
  --url "https://docs.google.com/spreadsheets/d/e/YOUR_PUBLICATION_ID/pub?output=csv&gid=0" `
  --cache cache/published-sheet `
  --output published-csv-report.json
```

Accepted published Sheets output formats: `html`, `csv`, `tsv`, `pdf`, `xlsx`, `ods`.
CSV/TSV require `gid`. Selected-sheet XLSX/ODS is rejected because the selection cannot
be guaranteed; use a whole-publication workbook export without `gid`, or CSV/PDF.
Not every output is guaranteed to be available for every publication; Google can
reject an export. Range selection on published links is not supported: use the
original publicly shared spreadsheet export URL in the next section.

## 3. Published Slides

```powershell
.\.venv\Scripts\cloudsync-lab sync `
  --url "https://docs.google.com/presentation/d/e/YOUR_PUBLICATION_ID/pub?start=false&loop=false&delayms=3000" `
  --cache cache/published-slides `
  --output published-slides-report.json
```

`/embed` URLs are also recognized. The result is the published **HTML viewer**, not
a PPTX/PDF or separately downloaded slides and assets. To acquire PDF/PPTX, use the
original public presentation's stage 1 export link.

## 4. Export one selected sheet as CSV

Use the **original spreadsheet ID**, not its publication ID. The spreadsheet must
allow anonymous access and downloading. `gid` identifies the desired tab; it is not
necessarily `0` and is not the tab's position.

```powershell
.\.venv\Scripts\cloudsync-lab sync `
  --url "https://docs.google.com/spreadsheets/d/YOUR_SPREADSHEET_ID/export?format=csv&gid=123456" `
  --cache cache/selected-sheet `
  --output selected-sheet-report.json
```

## 5. Export a bounded range as CSV

```powershell
.\.venv\Scripts\cloudsync-lab sync `
  --url "https://docs.google.com/spreadsheets/d/YOUR_SPREADSHEET_ID/export?format=csv&gid=123456&range=A1:D20" `
  --cache cache/selected-sheet `
  --output range-csv-report.json
```

Supported ranges are a cell or bounded rectangle, such as `A1`, `B2:D20`, or
`$A$1:$D$20`. In PowerShell use **single quotes** around URLs containing `$` to
preserve those literal dollar signs. Open-ended, named, sheet-qualified, reversed,
and multi-range selections are rejected.

CSV output can omit trailing empty rows/columns. It exports cell values rather than
formulas, formatting or the complete workbook. The web CSV endpoint is used directly;
the library does not use a visualization query that could infer column types.

## 6. Export a range as PDF

```powershell
.\.venv\Scripts\cloudsync-lab sync `
  --url "https://docs.google.com/spreadsheets/d/YOUR_SPREADSHEET_ID/export?format=pdf&gid=123456&range=B2:D20&size=A4&portrait=true&fitw=true&gridlines=false" `
  --cache cache/selected-sheet `
  --output range-pdf-report.json
```

The A1 range is converted to the row/column bounds used by Google's PDF exporter.
Alternatively provide all four bounds directly:

```text
.../export?format=pdf&gid=123456&r1=1&c1=1&r2=20&c2=4
```

Starts are zero-based; ends are exclusive. This example selects `B2:D20`.
Do not mix `range` with row/column bounds.

Implemented PDF options: `size`, `portrait`, `fitw`, `gridlines`, `printtitle`,
`sheetnames`, `pagenum`, `fzr`, `attachment`, `scale`, and the four margin parameters
(`top_margin`, `bottom_margin`, `left_margin`, `right_margin`). Booleans must be
`true`/`false`; margins are nonnegative numbers in inches. Unsupported options fail
before a network request rather than silently changing the export.

Explicit selections support **CSV and PDF**. XLSX and other formats with selections
remain rejected. An editor link such as `/edit#gid=123` remains a navigation link;
it acquires the whole workbook as before. To request a selection, use `/export` with
query parameters.

## 7. Inspect the report

```powershell
$report = Get-Content range-pdf-report.json -Raw | ConvertFrom-Json
$report | Select-Object discovered, downloaded, skipped, bytes_downloaded, elapsed_seconds
$report.transport.access_mode
$report.transport.source
$report.transport.notes
$report.transport.http_versions
$report.failures
$report.decisions | Format-Table name, representation, path -AutoSize
```

Expected access mode for these sources: `anonymous-web`. A successful run discovers
and downloads one object. A failed publication or export is listed in `failures`
with a safe `reason`; it never becomes a successful cache entry.

Selections, output formats and publication paths have separate cache identities.
Changing the tab/range therefore does not overwrite another selection's metadata.

**Repeat runs re-download these web representations.** They have no trustworthy
remote revision marker in this implementation, so the tool does not claim them
unchanged. Ordinary Drive API downloads still support unchanged-file skipping.
Web sources also do not promise a consistent snapshot if the source changes during
the transfer. Published updates may lag the original document.

The provider checks content type and basic file signatures, and rejects recognized
login/error HTML instead of storing it as an export. HTML error-page detection is
best-effort, not a guarantee about the semantics of every returned web page.
Redirects are limited to HTTPS Google Docs and Googleusercontent download hosts;
sign-in and unrelated hosts are rejected. Private content is not accessed through
browser sessions or an OAuth fallback.

## 8. Use from an async backend

```python
import os
from pathlib import Path

from cloudsync_lab.core import sync
from cloudsync_lab.providers import provider_for_source
from cloudsync_lab.urls import parse_source

async def acquire(url: str, tenant_cache: Path):
    source = parse_source(url)
    async with provider_for_source(
        source, api_key=os.environ.get("GOOGLE_DRIVE_API_KEY"), http2=True
    ) as provider:
        result = await sync(provider, source.file_id, tenant_cache, concurrency=5)
        result["transport"] = provider.metrics()
        return result
```

The factory selects an anonymous provider for stage 2 sources. API keys are used
only for ordinary public Drive API sources. Use backend-chosen cache directories
isolated per tenant.

## 9. What was checked live

Using the public spreadsheet linked in Google's Charts documentation:

- A CSV selection of `C1:D2` exactly matched the corresponding 2×2 slice of a full CSV export.
- A PDF range export returned a PDF signature and 35,622 bytes. The PDF's rendered
  cell contents were not independently inspected.
- Both exports used HTTP/2 and sent no API key or OAuth credentials.
- A `/pubhtml` request for that same non-published resource returned HTTP 401 and was
  reported as a failure, with no cached object. Public sharing does not imply publication.

Published Docs, Sheets and Slides also passed live HTML acquisition checks with
user-provided publication links. All three used HTTP/2 without credentials.

References: [Google publishing instructions](https://support.google.com/docs/answer/183965),
[Google's PDF export sample](https://developers.google.com/apps-script/samples/automations/generate-pdfs),
[public spreadsheet and range documentation](https://developers.google.com/chart/interactive/docs/spreadsheets).
