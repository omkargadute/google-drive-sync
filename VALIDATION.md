# MVP validation — 2026-10-28

## Stage 2 published/selected-export update

- Full suite: **138 passed**. Ruff checks, source/wheel build and built-wheel module smoke check passed.
- New tests cover publication paths/options, selected CSV/PDF normalization, invalid
  ranges, format restrictions, credential-free provider routing, allowed/blocked
  redirects, access/error payloads, cache separation, re-download behavior and bounded retries.
- Live public Google sample: CSV `C1:D2` exactly matched the full export's corresponding
  2×2 slice; a range PDF returned a PDF signature (35,622 bytes). Both used HTTP/2.
- The same sample was not available as a publication: `/pubhtml` returned 401 and
  produced a failure with no successful cached object.
- Live published Slides check passed with a user-provided link. The connector saved
  2,608,873 bytes of HTML in about 0.60 seconds with HTTP 200 over HTTP/2 and no
  credentials. Live published Docs and Sheets also passed with user-provided links.
  Docs saved 311,204 bytes in about 0.64 seconds and Sheets saved 63,903 bytes in
  about 0.58 seconds. Both returned HTTP 200 over HTTP/2 without credentials.
  Instructions and limits are in [STAGE2_TESTING.md](STAGE2_TESTING.md).

## Stage 1 URL support update

- Full suite after URL-handler changes: **89 passed**; Ruff checks passed.
- Source distribution and wheel build passed; new URL/format modules imported from the built wheel.
- Tests cover file/folder routing, native document types, requested formats, representation
  cache separation, warm skips, public restrictions, ambiguous/unsafe URLs, resource keys,
  and clear CLI errors for unsupported export selections.
- New URL families were validated against mocked API responses. Live native export and
  URL-family checks remain to be run with the user's API key; see [URL_SUPPORT.md](URL_SUPPORT.md).

## Public API-key mode update

- Full suite after public-mode changes: **22 passed**; Ruff checks passed.
- Mocked tests verify public-mode sync without OAuth loading, API keys in headers
  rather than URLs, resource-key propagation, root-access failure, and missing-key errors.
- Live public mode has not been run: `GOOGLE_DRIVE_API_KEY` was not available to the
  agent process. Set it in the terminal running the command in [PUBLIC_ACCESS.md](PUBLIC_ACCESS.md).
- The earlier live OAuth report supplied by the user showed 15 downloaded files,
  no failures, and HTTP/2 on all 32 requests. That does not validate API-key mode.

Environment: Windows, Python 3.11.9. Live Google credentials were not used.

- `python -m pytest -q`: **10 passed**.
- `python -m ruff check src tests`: passed.
- `python -m build`: wheel and source distribution built successfully.
- Wheel import smoke check with isolated Python: passed.
- CLI help: passed.

Synthetic provider demo:

| Measurement | Cold run | Warm run |
|---|---:|---:|
| Files discovered | 30 | 30 |
| Files downloaded | 30 | 0 |
| Files skipped | 0 | 30 |
| Payload bytes | 10,506,240 | 0 |
| Peak active transfers | 5 | 0 |
| Peak queue depth | 10 | 10 |
| Failures | 0 | 0 |

Raw local results: `demo-cold-report.json` and `demo-warm-report.json`.
These are single synthetic runs with artificial delay, not performance comparisons.
Mocked HTTP/2 responses test metric collection only, not protocol negotiation.

Awaiting user setup: desktop OAuth credentials and dedicated Google Drive folder ID.
Real authentication, server behavior, HTTP/2 negotiation and throughput remain unverified.
