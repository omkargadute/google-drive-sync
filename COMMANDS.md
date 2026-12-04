# Commands for your Google Drive folder

For public access using your developer API key instead of OAuth, see [PUBLIC_ACCESS.md](PUBLIC_ACCESS.md).
For published pages and selected-sheet/range exports, see [STAGE2_TESTING.md](STAGE2_TESTING.md).

Run commands from PowerShell in the project directory:

```powershell
cd "PATH_TO_CONNECTOR"
```

## 1. Install — once

Create the isolated environment if it does not already exist, then install:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
```

Skip environment creation if you already completed it. Your existing editable install
automatically sees the new URL support.

## 2. Authenticate — once, or when credentials expire

After saving your desktop OAuth JSON to `.secrets/credentials.json`:

```powershell
.\.venv\Scripts\cloudsync-lab auth
```

Sign in with the account that can access the folder. A URL does not replace OAuth.
See [the full setup guide](TESTING_GUIDE.md) for Google Cloud setup.

## 3. Set your source URL — once per terminal

```powershell
$driveUrl = "https://drive.google.com/drive/folders/YOUR_FOLDER_ID"
```

## 4. Download or update the local cache — whenever needed

```powershell
.\.venv\Scripts\cloudsync-lab sync --url $driveUrl --cache cache/drive-test --concurrency 5 --http2 --output drive-sync-report.json
```

Run the same command again to check for updates. Unchanged valid files are skipped.
The first run can also skip files if this cache was used earlier.

You can also paste the URL directly:

```powershell
.\.venv\Scripts\cloudsync-lab sync --url "https://drive.google.com/drive/folders/YOUR_FOLDER_ID" --cache cache/drive-test --output drive-sync-report.json
```

## 5. Read the sync results

```powershell
$report = Get-Content drive-sync-report.json -Raw | ConvertFrom-Json
$report | Select-Object discovered, downloaded, skipped, elapsed_seconds, bytes_per_second
$report.failures
$report.transport.http_versions
$report.decisions | Format-Table name, action, path -AutoSize
```

Downloaded bytes: `cache/drive-test/objects`.
Metadata index: `cache/drive-test/metadata.sqlite`.
Report: `drive-sync-report.json`.
Names are mapped to hashed object paths in download decisions.

## 6. Benchmark — separate from normal sync

Use a fresh directory for every benchmark invocation:

```powershell
$trialCache = "benchmark-cache/run-" + (Get-Date -Format "yyyyMMdd-HHmmss-fff")
.\.venv\Scripts\cloudsync-lab benchmark --url $driveUrl --repeats 1 --cache $trialCache --output drive-benchmark.json
```

This compares HTTP/1.1-only and HTTP/2-enabled runs at concurrency 1, 5 and 10.
One repetition downloads approximately six copies of the dataset into separate caches.
Keep the remote dataset unchanged. Use `--repeats 3` later for repeated measurements.

```powershell
$benchmark = Get-Content drive-benchmark.json -Raw | ConvertFrom-Json
$benchmark.summaries | Format-Table
```

## Options explained

| Option | Purpose |
|---|---|
| `--url` | Source Drive folder URL. `--folder` is an equivalent alias accepting a URL or raw ID. |
| `--cache` | Destination directory for downloaded objects and the metadata index. |
| `--output` | JSON report filename; overwritten on a subsequent run with the same filename. |
| `--concurrency` | Maximum simultaneous file transfers for `sync`; default 5. |
| `--http2` | Enable HTTP/2 negotiation for `sync`; enabled by default. |
| `--no-http2` | Use HTTP/1.1 for `sync`. |
| `--rate` | Maximum request-start rate; default 5 per second. Separate from concurrency. |
| `--repeats` | Benchmark repetitions per protocol/concurrency combination. |
| `--token` | OAuth token file; defaults to `.secrets/token.json`. |

The URL option also accepts individual Drive files, Google Docs/Sheets/Slides/Drawings,
download links and basic export URLs. See [URL_SUPPORT.md](URL_SUPPORT.md).
Arbitrary website URLs are not supported. It reads Drive and writes a local cache; it does not
upload changes or delete cached copies when remote files disappear.
