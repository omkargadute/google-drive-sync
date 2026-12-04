# Supported Google Drive URLs

Stage 2 adds published Docs/Sheets/Slides, selected-sheet CSV/PDF exports, bounded
ranges and validated PDF options. See [STAGE2_TESTING.md](STAGE2_TESTING.md) for exact
commands, anonymous access behavior and cache limitations. The table below describes
the original stage 1 patterns, which remain supported.

Use the same command for any supported file or folder URL:

```powershell
.\.venv\Scripts\cloudsync-lab sync `
  --access public `
  --url "PASTE_GOOGLE_URL_HERE" `
  --cache cache/url-tests `
  --output url-test-report.json
```

Set `GOOGLE_DRIVE_API_KEY` in this terminal first. Public mode uses the developer's
key and never loads an end user's OAuth token. Existing editable installations
automatically use these changes; no new dependency or reinstall is needed.

## Accepted URL families

`ID` below is a placeholder, not a real resource.

| Family | Examples | Behavior |
|---|---|---|
| Folder | `https://drive.google.com/drive/folders/ID` | Recursively discover accessible children. |
| Account-qualified folder | `https://drive.google.com/drive/u/2/folders/ID` | Same behavior; browser account selection does not select backend credentials. |
| File | `https://drive.google.com/file/d/ID/view` | Download one resource. `/preview`, `/edit`, no suffix, and `/file/u/0/d/ID/view` are also recognized. |
| Legacy open | `https://drive.google.com/open?id=ID` | Metadata decides file versus folder. |
| Download | `https://drive.google.com/uc?export=download&id=ID` | Extract ID, then use the API; no confirmation-page scraping. |
| Download host | `https://drive.usercontent.google.com/download?id=ID&export=download` | Extract stable ID; do not replay temporary confirmation parameters. |
| Google Docs | `https://docs.google.com/document/d/ID/edit` | Default export: PDF. |
| Google Sheets | `https://docs.google.com/spreadsheets/d/ID/edit#gid=123` | Default export: whole workbook as XLSX; navigation selections are reported in notes. |
| Google Slides | `https://docs.google.com/presentation/d/ID/present` | Default export: PDF. |
| Google Drawings | `https://docs.google.com/drawings/d/ID/edit` | Default export: PDF. |
| Basic query export | `https://docs.google.com/document/d/ID/export?format=docx` | Honor the requested supported representation. |
| Basic path export | `https://docs.google.com/presentation/d/ID/export/pdf` or `https://docs.google.com/drawings/d/ID/export/svg` | Honor the path format. |
| Raw ID | `ID` | Metadata decides file versus folder. |

Editor URLs also support `/view`, `/preview`, no action suffix, and account-qualified
paths such as `/document/u/0/d/ID/edit`. Standard sharing/tracking parameters are
accepted. Preserve `resourcekey=...` in a copied link; the library forwards it only
to API requests referencing that resource.

Actual API metadata determines resource type. A folder URL pointing to a file or an
editor URL pointing to a different native document type is rejected. Shortcuts and
other unsupported native types remain unsupported; listing a folder reports them
separately. A direct unsupported source fails clearly.

## Export formats

| Native type | Implemented basic formats |
|---|---|
| Docs | pdf, docx, txt, odt, rtf, epub, md, html, zip |
| Sheets | xlsx, ods, pdf, zip, csv, tsv |
| Slides | pdf, pptx, odp, txt |
| Drawings | pdf, png, jpg/jpeg, svg |

Format is specified in the URL, for example:

```powershell
.\.venv\Scripts\cloudsync-lab sync --access public --url "https://docs.google.com/document/d/YOUR_DOC_ID/export?format=docx" --cache cache/url-tests --output docx-report.json
```

`exportFormat` is accepted as an alternative to `format`. Conflicting format
parameters are rejected. Unsupported combinations (such as Docs to PNG) fail before
content download. Binary files download as original bytes.

CSV/TSV exports contain **only the first sheet** and are explicitly noted in the
report. For all sheets, use XLSX. Native export limits and provider permissions still
apply; implementing a URL handler does not guarantee Google will allow that export.

The resource ID and representation are part of cache identity. PDF and DOCX exports
of one document have independent entries; different view URLs for the same resource
and representation share an entry. A second unchanged run should skip the object.

## Unsupported selections and links

- Sheets CSV/PDF selections now support `gid`, bounded `range`, and validated PDF
  options. Unsupported selection/format combinations are still rejected.
- Editor navigation fragments (sheet, slide, heading) do not request partial exports.
  Acquisition uses the whole resource; `transport.notes` states this when present.
- Published-to-web URLs (`/d/e/.../pub`, `/pubhtml`, `/embed`) now use a separate
  anonymous handler. A publication identifier is not treated as a Drive file ID.
- Google Forms, `forms.gle`, account navigation/search pages, arbitrary websites,
  HTTP URLs, and unrecognized URL structures are rejected.
- Private resources still require authorized access. An API key grants no private-file permissions.
- URL parsing does not follow user-supplied redirects or send the API key to supplied
  URLs. All downloads use the fixed Google Drive API origin.

## Inspect a run

```powershell
$report = Get-Content url-test-report.json -Raw | ConvertFrom-Json
$report | Select-Object discovered, downloaded, skipped, elapsed_seconds
$report.transport.source
$report.transport.notes
$report.transport.unsupported
$report.failures
$report.decisions | Format-Table name, action, representation, path -AutoSize
```

For a single supported resource, expect one discovered item and either one download
or one skip. Inspect `transport.source.representation` for the chosen export format.
The `path` in download decisions points to an extensionless, hashed cache object.

## Suggested live checks

1. Use a public PDF file URL and confirm one download, then one skip on rerun.
2. Use a public folder URL and confirm recursive discovery still works.
3. Use public Docs, Sheets, Slides and Drawings links and inspect exported content.
4. Use a Docs DOCX export URL, then PDF for the same document; verify separate cache objects.
5. Use a selected-sheet CSV/PDF URL and verify the chosen cells; unsupported formats must fail clearly.
6. Try a private link with public mode; expect an access error without an OAuth fallback.

These new families have mocked integration coverage. Live export behavior must be
verified with public test resources and your configured API key.

References: [Drive file metadata](https://developers.google.com/workspace/drive/api/reference/rest/v3/files),
[native export formats](https://developers.google.com/workspace/drive/api/guides/ref-export-formats),
[export operation and limits](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/export),
[resource keys](https://developers.google.com/workspace/drive/api/guides/resource-keys).
