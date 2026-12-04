# Remaining work

- Run OAuth and live Drive integration against a dedicated account/folder.
- Public API-key mode is implemented and mocked tests pass; run live public sync using PUBLIC_ACCESS.md.
- User supplied a successful public-mode live report (one PDF; four HTTP/2 responses).
- Stage 1 URL handlers implemented; run live native exports and individual-file/cache checks from URL_SUPPORT.md.
- Published Docs/Sheets/Slides and explicit Sheets CSV/PDF selection handlers are implemented.
- Live CSV/PDF selection and published Docs, Sheets and Slides checks passed.
- Add conditional revalidation for anonymous web exports only when server validators are demonstrably reliable.
- Published HTML assets are not bundled; selected XLSX/ODS, named/open-ended ranges and private web exports remain unsupported.
- Run the repeated transport matrix; no real HTTP/2 performance result exists yet.
- Add structured run logs, CPU/disk/semaphore metrics and a typed public API contract.
- Persist a durable task ledger and retry scheduling; currently rescan safely on restart.
- Add Drive Changes bootstrap/cursor transactions, folder-scope move handling and explicit tombstones.
- Add optional orphan collection and capacity limits; currently retain orphan/old objects.
- Test expired auth, disk-full, hard process termination, retry exhaustion and Windows locking.
- Harden credential storage and publication requirements before distributing to users.
- Add CI, static type checking, license and release automation before public release.
