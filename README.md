# CloudSync Lab MVP

CloudSync Lab is a Python library and CLI that downloads Google Drive files,
folders, and Google Workspace exports into a local cache. It supports public Drive
links through a developer API key and published Google Docs, Sheets, and Slides
through anonymous web requests. Authorized Drive access is available through OAuth.

The connector streams downloads with bounded concurrency, verifies file integrity
where metadata is available, and uses SQLite to skip unchanged Drive files. The
benchmark command compares HTTP/1.1 and HTTP/2 on fresh and warm caches. Live tests
confirmed HTTP/2 negotiation and cache reuse. The initial two-file benchmark is a
smoke test and provides limited evidence about performance at scale.

The project is an MVP and requires Python 3.11 or newer. Install it from source.

## Roadmap

1. Make cache management suitable for repeat backend runs with disk limits, safe
   cleanup of superseded objects, and clearer failure reporting.
2. Add incremental Drive synchronization with durable change cursors, folder move
   handling, and explicit deletion tracking.
3. Publish repeated benchmarks on larger workloads and measure the effect of file
   sizes, request limits, and concurrency on throughput.
4. Stabilize the Python API, add CI and release automation, and prepare a PyPI release.
   Evaluate additional storage providers once the Drive connector is stable.

`sync --url` supports folders, individual files, Docs, Sheets, Slides, Drawings,
legacy open/download links and basic native export links. See [URL_SUPPORT.md](URL_SUPPORT.md)
for patterns, export choices, and live test examples. Metadata determines the operation.

Stage 2 supports published content and explicit Sheets selections through a separate
anonymous web provider. See [STAGE2_TESTING.md](STAGE2_TESTING.md). Unlike Drive API
objects, these representations are re-downloaded each run because no remote revision
marker is used.

For public folders with your backend's API key and no end-user OAuth, see
[PUBLIC_ACCESS.md](PUBLIC_ACCESS.md). Pass `--access public`; existing commands default
to OAuth for compatibility.

## Install and validate on Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\cloudsync-lab demo
.\.venv\Scripts\cloudsync-lab demo --output demo-warm-report.json
```

The first demo downloads 30 generated files; the second should skip all 30.
Demo latency is artificial and says nothing about real Drive or HTTP/2 performance.

## Google OAuth setup

1. Create a dedicated Google Cloud project and enable **Google Drive API**.
2. Configure the Google Auth Platform consent screen (branding, audience and data access).
   For a personal account choose External, keep the app in Testing and add your Google
   test account as a test user.
3. Create an OAuth client with application type **Desktop app**. Download its JSON
   to `.secrets/credentials.json` (create `.secrets` locally).
4. Run the command below and authorize the dedicated account in your browser.

```powershell
.\.venv\Scripts\cloudsync-lab auth
```

The app requests `drive.readonly`, allowing discovery and downloads of existing files.
**This scope covers your account's readable Drive files, not just the selected folder.**
Folder selection limits the tool's behavior, not the OAuth permission itself.
Tokens remain in `.secrets/token.json`; protect that directory with your OS account
permissions. Do not share it, commit it, or include it in reports. This MVP uses local
token files, not an encrypted credential vault. External testing apps may require
reauthorization when refresh tokens expire.

Official references:
[OAuth quickstart](https://developers.google.com/workspace/drive/api/quickstart/python),
[scope selection](https://developers.google.com/workspace/drive/api/guides/api-specific-auth),
[download/export behavior](https://developers.google.com/workspace/drive/api/guides/manage-downloads).

## Prepare a test folder

Use a dedicated folder in the test account's My Drive. Suggested workload: 100 small
files (1–64 KiB), 10 medium files (1–10 MiB), one large file (100 MiB), nested folders,
and one each Google Doc, Sheet and Slide. Create/upload these manually; the tool never
writes to Drive. The folder ID is the portion after `/folders/` in its browser URL.

Docs and Slides export to PDF; Sheets export to XLSX. This avoids silently exporting
only one sheet to CSV. Ordinary files download as original bytes. Unsupported native
types, shortcuts and download-denied entries are reported separately. Export API
limits apply; large exports may fail and will not become valid cache entries.

```powershell
.\.venv\Scripts\cloudsync-lab sync --folder YOUR_FOLDER_ID
.\.venv\Scripts\cloudsync-lab sync --folder YOUR_FOLDER_ID --output warm-report.json
```

The JSON report maps remote names and IDs to local object paths. Treat reports as
private metadata. Cached filenames use safe hashed keys, not original filenames.
Remote disappearance or access loss never deletes the existing cached copy. Local
edits are detected by hashing and overwritten on a subsequent successful download.
This is a cache, not an editable two-way mirror or versioned backup.

## Benchmark

```powershell
.\.venv\Scripts\cloudsync-lab benchmark --folder YOUR_FOLDER_ID --repeats 3 --cache benchmark-cache --output benchmark-report.json
```

Runs HTTP/1.1-only and HTTP/2-enabled configurations at concurrency 1, 5 and 10.
Each trial has a fresh local cache followed by a warm scan. Trial order is shuffled
with seed 42. Use a new cache directory for every benchmark invocation. Freeze the
test dataset during measurements. Full matrix: 18 cold + 18 warm runs at three repeats;
budget bandwidth accordingly. Server and OS caches remain uncontrolled.

Reports record elapsed time, payload bytes (including failed attempts), throughput,
peak active transfers, queue depth, sampled process RSS, failures, decisions, HTTP
statuses, retry counts, rate-limit wait time, response-header latency p50/p95, and
**observed HTTP versions**. Memory is process RSS, not machine-wide usage; 20 ms
sampling may miss short peaks. Request latency ends at response headers, while total
runtime includes downloads, hashing and disk work. Account identification occurs
before the sync timer but is included in transport request counts.

HTTP/2 is enabled using `httpx[http2]`; negotiation may fall back to HTTP/1.1. Do not
claim an HTTP/2 speedup unless the observed versions confirm it and all compared runs
completed successfully on the same data. The default 5 request-starts/sec is a
conservative experimental setting, **not a documented Google quota**. Change `--rate`
consistently across trials. It can dominate results and obscure transport differences.

## Reliability model and limits

- Discovery overlaps downloads through a bounded queue. Discovery itself is sequential.
- Stable identity includes account, provider file ID and representation.
- Binary size/MD5 checks, local SHA-256, and post-transfer remote version checks gate
  publication. Native exports lack a comparable provider checksum.
- Temporary files are never indexed. Immutable content objects are finalized before
  SQLite commit; a crash between them leaves an orphan, not a pointer to partial data.
  Orphans and superseded versions are retained for now; monitor disk space.
- One process per cache via a filesystem lock. Interrupted transfers restart from zero;
  completed objects are verified and skipped. Cancellation cleans partial files.
- Transient request failures have bounded retries and jitter. Stream-body failures are
  reported and retried on the next invocation. A changed remote version is also retried
  on the next invocation. No snapshot consistency across an entire folder is promised.
- No Changes API, deletions, permission enforcement, eviction,
  power-loss durability guarantee, live dashboard or adaptive concurrency yet.
- Shared-drive request parameters are included, but shared-drive behavior has not been fully validated.
- Reports contain file IDs/names but never deliberately record credentials or contents.
  Unexpected CLI tracebacks may include URLs; redact before sharing.

## Development

```powershell
.\.venv\Scripts\python -m ruff check src tests
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m build
```
