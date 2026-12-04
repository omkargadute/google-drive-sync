# Test the CloudSync MVP on Windows

For a shorter command reference using your normal folder URL, see [COMMANDS.md](COMMANDS.md).
For individual files and other Google URL patterns, see [URL_SUPPORT.md](URL_SUPPORT.md).

Run these steps in **PowerShell**. All Python packages will be installed in a project-local virtual environment, keeping them separate from your system Python.

Test folder: https://drive.google.com/drive/folders/YOUR_FOLDER_ID

Folder ID: `YOUR_FOLDER_ID`

Use a Google account that can access and download files from this folder. The tool reads Drive and writes a local cache; it does not modify remote files.

## 1. Check Python

Open PowerShell and enter the project directory:

```powershell
cd "PATH_TO_CONNECTOR"
python --version
```

You need **Python 3.11 or newer**. If Python is unavailable, install it from https://www.python.org/downloads/windows/ and reopen PowerShell. If your installation uses the Windows launcher, try `py -3.11 --version`.

## 2. Create an isolated Python environment

Create a virtual environment named `.venv`:

```powershell
python -m venv .venv
```

If using the Windows launcher instead:

```powershell
py -3.11 -m venv .venv
```

Run only one of these creation commands. If `.venv` already exists from our earlier setup, you can reuse it and skip creation.

Verify that the environment is isolated:

```powershell
.\.venv\Scripts\python -c "import sys; print('Python:', sys.executable); print('Virtual environment:', sys.prefix != sys.base_prefix)"
```

Expected: the Python path ends in `.venv\Scripts\python.exe` and `Virtual environment: True`.

**Activation is optional.** Every command below explicitly uses the environment's executable, so you can copy the commands without changing PowerShell execution policy.

If you prefer an activated terminal, run:

```powershell
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, continue with the explicit paths below. To leave an activated environment later, run `deactivate`.

## 3. Install the library inside the environment

This MVP is not published on PyPI. Install it from the local project:

```powershell
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e ".[dev]"
```

The editable installation uses this project's source files. The `dev` extra installs the testing and development tools.

Verify installation:

```powershell
.\.venv\Scripts\python -m pip show cloudsync-lab-mvp
.\.venv\Scripts\cloudsync-lab --help
.\.venv\Scripts\python -m pytest -q
```

Expected: package details, CLI help, and a passing test suite.

## 4. Optional: test without Google credentials

Use a separate demo cache:

```powershell
.\.venv\Scripts\cloudsync-lab demo --cache cache/guide-demo --output demo-first.json
.\.venv\Scripts\cloudsync-lab demo --cache cache/guide-demo --output demo-second.json
```

With a fresh demo cache, the first run downloads 30 generated files and the second skips all 30. If the cache already exists, the first run may also skip files.

This validates local engine behavior. Artificial demo delays do not measure Google Drive or HTTP/2 performance.

## 5. Configure Google OAuth once

Open [Google Cloud Console](https://console.cloud.google.com/).

1. Create or select a project, for example `CloudSync Test`.
2. Under **APIs & Services → Library**, find **Google Drive API** and enable it.
3. Open **Google Auth Platform** and configure the app name and contact email.
4. Under **Audience**, choose **External** for a personal Google account. Keep the app in **Testing** and add the Google account you will use under **Test users**.
5. Under **Data Access**, add the scope `https://www.googleapis.com/auth/drive.readonly`.
6. Under **Clients → Create client**, choose **Desktop app**.
7. Download the client's JSON file.

Reference: [Google's Drive Python setup guide](https://developers.google.com/workspace/drive/api/quickstart/python).

Create the local credentials directory:

```powershell
New-Item -ItemType Directory -Force .secrets
```

Move the downloaded JSON file into that directory and rename it to `credentials.json`:

```text
Connector/
  .secrets/
    credentials.json
```

The requested read-only scope covers files readable by your Google account. The folder argument limits which folder this tool processes; it does not narrow the OAuth scope itself. Keep credentials and tokens local, outside source control.

## 6. Sign in

```powershell
.\.venv\Scripts\cloudsync-lab auth
```

In the browser, choose the Google account with access to your test folder and approve the requested read-only access.

Successful authentication creates `.secrets/token.json`. Do not share this file.

If sign-in reports that your account is not allowed to test the app, check that the same email is listed under **Audience → Test users** in the selected Cloud project.

## 7. Download your test folder

```powershell
.\.venv\Scripts\cloudsync-lab sync `
  --folder YOUR_FOLDER_ID `
  --cache cache/drive-test `
  --concurrency 5 `
  --output drive-first-report.json
```

PowerShell's backtick continues a command onto the next line; do not add spaces after it.

HTTP/2 is enabled by default, with HTTP/1.1 fallback. The tool prints the report location when the run completes; it does not currently show per-file progress.

Downloaded files live in `cache/drive-test/objects`. Their filenames are hashed; the report maps original names to local object paths. Google Docs and Slides export to PDF, and Sheets export to XLSX. Unsupported native types and download restrictions are reported separately.

Inspect the results:

```powershell
$report = Get-Content drive-first-report.json -Raw | ConvertFrom-Json
$report | Select-Object discovered, downloaded, skipped, elapsed_seconds, bytes_per_second
$report.failures
$report.transport.http_versions
$report.transport.unsupported
```

Check:

- `downloaded` is greater than zero if the folder contains supported files and this is a fresh cache.
- `failures` is empty.
- `http_versions` shows whether HTTP/2 was actually negotiated.
- `unsupported` identifies unsupported entries or download restrictions.

Reports include file names and IDs; treat them as private metadata.

## 8. Verify unchanged files are skipped

Run again against the **same cache**:

```powershell
.\.venv\Scripts\cloudsync-lab sync `
  --folder YOUR_FOLDER_ID `
  --cache cache/drive-test `
  --output drive-second-report.json
```

Inspect it:

```powershell
$report = Get-Content drive-second-report.json -Raw | ConvertFrom-Json
$report | Select-Object discovered, downloaded, skipped, elapsed_seconds
$report.failures
```

If nothing changed and the first run succeeded, expect zero downloads and the previously downloaded files counted as `skipped`.

## 9. Verify updates and restart recovery

### Update a file

1. Edit one test file in Drive.
2. Run the same sync command with `--output drive-update-report.json`.
3. Inspect the report. The changed file should download again; unchanged files should be skipped. Some edits may change provider metadata as well as content.

### Interrupt a download

1. Use a test folder with files large enough for the run to last several seconds.
2. Start sync using the same cache, ideally with a newly added large file.
3. Press **Ctrl+C** during transfer.
4. Rerun sync against the same cache.

Completed valid objects should be skipped. An interrupted file restarts from the beginning. This MVP does not resume partial byte ranges.

The MVP retains local copies when remote files disappear. Changes API tracking and automatic deletion are not implemented yet.

## 10. Compare HTTP/1.1 and HTTP/2

Leave the Drive dataset unchanged throughout the benchmark. Start with one repetition:

```powershell
.\.venv\Scripts\cloudsync-lab benchmark `
  --folder YOUR_FOLDER_ID `
  --repeats 1 `
  --cache benchmark-cache/first-test `
  --output drive-benchmark.json
```

This tests both protocol configurations at concurrency **1, 5, and 10**, with a cold and warm run for each. One repetition downloads the dataset approximately **six times** and keeps separate local caches.

View the timing summary:

```powershell
$benchmark = Get-Content drive-benchmark.json -Raw | ConvertFrom-Json
$benchmark.summaries | Format-Table
```

View the observed protocols and failures for each cold run:

```powershell
$benchmark.trials | ForEach-Object {
    [PSCustomObject]@{
        Http2Enabled = $_.http2_enabled
        Concurrency = $_.concurrency
        Seconds = $_.cold.elapsed_seconds
        Downloaded = $_.cold.downloaded
        Failures = @($_.cold.failures).Count
        Protocols = ($_.cold.transport.http_versions | ConvertTo-Json -Compress)
    }
} | Format-Table -AutoSize
```

For repeated measurements, use a **new cache directory**:

```powershell
.\.venv\Scripts\cloudsync-lab benchmark `
  --folder YOUR_FOLDER_ID `
  --repeats 3 `
  --cache benchmark-cache/repeated-test `
  --output drive-benchmark-repeated.json
```

Three repetitions download the dataset approximately **18 times**. Reports include elapsed time, payload throughput, sampled process memory, queue depth, active transfers, retries, throttling, response-header latency, and observed HTTP versions.

The default rate limit is five request starts per second. This experimental setting can dominate timing; use the same setting across comparisons. OS, network and remote caches are not controlled. Only compare successful runs on unchanged data, and confirm HTTP/2 was negotiated before attributing differences to that protocol.

## 11. What to share for review

Share the results from `drive-first-report.json`, `drive-second-report.json`, and `drive-benchmark.json`, or the specific error you encountered. Redact file names and IDs if sensitive. Never share `.secrets/credentials.json` or `.secrets/token.json`.

See [README.md](README.md) for implementation limits and [VALIDATION.md](VALIDATION.md) for the earlier local validation results.
