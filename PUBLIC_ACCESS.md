# Public Drive access with your developer API key

Individual files, Docs/Sheets/Slides/Drawings, download links and basic export URLs
are also supported now. See [URL_SUPPORT.md](URL_SUPPORT.md) for examples and limits.
For published content and selected-sheet/range exports without any credentials, see
[STAGE2_TESTING.md](STAGE2_TESTING.md). Use `provider_for_source` from that guide in
backends that need to accept both Drive API and published/web-export URLs.

Public mode uses one API key configured by the backend operator. End users provide
a publicly accessible folder URL and do not sign in. No OAuth token is loaded and
there is no fallback to a logged-in account if a public request fails.

## 1. Set the key in the PowerShell terminal used for testing

```powershell
cd "PATH_TO_CONNECTOR"
$env:GOOGLE_DRIVE_API_KEY = "YOUR_DEVELOPER_API_KEY"
```

If you already set it in this terminal, do not repeat it. This check prints only its presence:

```powershell
[bool]$env:GOOGLE_DRIVE_API_KEY
```

Expected: `True`. Never send the key in chat or commit it to source control.
Restrict the key to Google Drive API in your Google Cloud project.

## 2. Update your editable installation if needed

```powershell
.\.venv\Scripts\python -m pip install -e ".[dev]"
```

An existing editable installation already uses the changed source. No new dependency
is required for API-key mode.

## 3. Sync the public folder

```powershell
.\.venv\Scripts\cloudsync-lab sync `
  --access public `
  --url "https://drive.google.com/drive/u/2/folders/YOUR_FOLDER_ID" `
  --cache cache/public-test `
  --concurrency 5 `
  --http2 `
  --output public-sync-report.json
```

The owner must grant public access, such as **Anyone with the link**, and permit
downloads. The `/u/2/` browser account selector does not affect backend access.
Keep any `resourcekey` query parameter when copying a sharing URL.

Public mode checks root metadata first. An inaccessible root fails rather than being
treated as an empty folder. Child download restrictions and unsupported formats are
reported. Private content is not made accessible by an API key.

## 4. Inspect results and verify caching

```powershell
$report = Get-Content public-sync-report.json -Raw | ConvertFrom-Json
$report | Select-Object discovered, downloaded, skipped, elapsed_seconds
$report.failures
$report.transport.access_mode
$report.transport.http_versions
$report.transport.unsupported
```

Expected access mode: `public`. Rerun the same sync command to verify unchanged files
are skipped. Public objects use a separate cache identity from OAuth objects.

## 5. Optional benchmark

```powershell
$trialCache = "benchmark-cache/public-" + (Get-Date -Format "yyyyMMdd-HHmmss-fff")
.\.venv\Scripts\cloudsync-lab benchmark `
  --access public `
  --url "https://drive.google.com/drive/u/2/folders/YOUR_FOLDER_ID" `
  --repeats 1 `
  --cache $trialCache `
  --output public-benchmark.json
```

One repetition downloads approximately six copies of the dataset. Keep the dataset
unchanged and use a fresh cache directory for each benchmark invocation.

## Library use in an async backend

```python
import os
from pathlib import Path

from cloudsync_lab.core import sync
from cloudsync_lab.drive import Drive
from cloudsync_lab.urls import parse_source

async def acquire_public_url(url: str, tenant_cache: Path):
    source = parse_source(url)
    async with Drive(api_key=os.environ["GOOGLE_DRIVE_API_KEY"], http2=True, source=source) as provider:
        result = await sync(provider, source.file_id, tenant_cache, concurrency=5)
        result["transport"] = provider.metrics()
        return result
```

Pass a cache directory chosen by your backend, isolated per tenant. These are MVP
interfaces and may change. Public mode is still credentialed at the application level;
anonymous downloading without an API key is not implemented.

References: [public folder listing](https://developers.google.com/workspace/drive/api/guides/search-files#list_files_in_a_public_folder),
[API key headers](https://docs.cloud.google.com/docs/authentication/api-keys-use),
[resource keys](https://developers.google.com/workspace/drive/api/guides/resource-keys).
