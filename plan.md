# CloudSync: High-Performance Cloud File Synchronization Engine

**Project specification and implementation roadmap**

**Status:** Initial design / MVP  
**Primary language:** Python  
**Initial provider:** Google Drive  
**Future providers:** Microsoft OneDrive, SharePoint, Dropbox, Box, Amazon S3  
**Primary goal:** Build a reliable, concurrent, resource-efficient file synchronization engine that makes remote files available in local or external storage without requiring text extraction, chunking, or embeddings.

---

# 1. Project Vision

Build an open-source Python package that synchronizes files from cloud storage providers to a configurable local cache or external storage backend.

The package should focus on the infrastructure layer between cloud storage and downstream applications.

It should not be another RAG framework, document parser, or embedding library.

Its primary responsibilities are:

1. Discover files and folders from a remote provider.
2. Retrieve and normalize file metadata.
3. Download original files or provider-supported alternative representations.
4. Store files in local storage or a configurable object-storage backend.
5. Maintain a local metadata index.
6. Detect additions, modifications, deletions, and relevant permission changes.
7. Download only what is necessary during incremental synchronization.
8. Schedule work dynamically across concurrent workers.
9. Respect provider quotas and rate limits.
10. Recover from transient errors and interrupted synchronization.
11. Expose a stable Python API for downstream consumers.
12. Provide benchmarks that quantify the effect of concurrency, scheduling, caching, and storage choices.

The architecture must remain independent of any particular LLM, embedding model, parser, or vector database.

## 1.1 Core principle

**Separate file acquisition from file processing.**

The package should make original files or explicitly requested provider-generated representations available to downstream applications.

It should not automatically parse PDFs, extract DOCX text, perform OCR, chunk content, or generate embeddings.

For example:

```text
Google Drive / SharePoint / Dropbox
                 |
                 v
          Provider Connector
                 |
                 v
          Discovery Engine
                 |
                 v
          Task Scheduler
                 |
                 v
       Concurrent Download Engine
                 |
                 v
          Storage Backend
                 |
                 v
          Metadata Database
                 |
                 v
       Downstream Applications
```

Downstream applications can independently use Apache Tika, Unstructured, LlamaParse, custom parsers, OCR tools, or RAG frameworks.

---

# 2. Problem Statement

Cloud storage APIs provide access to files, but building a reliable synchronization system requires handling more than issuing download requests.

Challenges include:

- Large and deeply nested directory structures.
- Different metadata schemas across providers.
- API pagination.
- Request quotas and throttling.
- Network latency.
- Uneven file sizes.
- Interrupted downloads.
- Duplicate downloads.
- Local disk capacity.
- Concurrent writes.
- Files changing during synchronization.
- Deleted or moved files.
- Authentication and credential renewal.
- Provider-specific file representations.
- Incremental synchronization.
- Cache consistency.
- Multiple workers competing for limited API capacity.

The project should solve these problems through a provider-neutral synchronization engine with provider-specific adapters.

---

# 3. Goals and Non-Goals

## 3.1 MVP goals

The initial version must support:

- Google Drive using the official Google Drive API.
- Personal Google accounts through OAuth 2.0.
- File and folder discovery.
- Recursive traversal.
- Metadata normalization.
- Original file downloads.
- Google Docs, Sheets, and Slides export where supported.
- Local filesystem storage.
- SQLite metadata persistence.
- Asynchronous task execution.
- Bounded concurrency using semaphores.
- A dynamically populated work queue.
- Retry handling and exponential backoff.
- Basic request rate limiting.
- Incremental synchronization using the Drive Changes API.
- Checkpointing and restart recovery.
- File integrity verification where practical.
- Structured logging.
- Unit and integration tests.
- Reproducible performance benchmarks.
- Packaging and eventual publication on PyPI.

## 3.2 Non-goals for the initial version

Do not implement these unless the core engine is stable:

- Automatic document parsing.
- OCR or image recognition.
- Chunking and embedding generation.
- Vector database integration.
- An LLM-powered scheduler.
- A distributed multi-machine scheduler.
- A custom Rust execution engine.
- Every cloud storage provider.
- A complex web dashboard.
- Automatic permission inheritance resolution across every provider.
- Universal file compression or lossy conversion.
- Guaranteed global optimal concurrency.

These features can be evaluated later.

---

# 4. Technology Choices

Use stable, well-supported libraries and avoid unnecessary dependencies.

| Concern | Initial choice |
|---|---|
| Language | Python 3.11+ |
| Async execution | `asyncio` |
| HTTP client | `httpx` with async support |
| Google Drive integration | Official Google API client for discovery/authentication, or an explicitly tested direct HTTP implementation |
| Authentication | Google OAuth 2.0 libraries |
| Local metadata database | SQLite |
| Async SQLite access | `aiosqlite`, if needed |
| Local storage | Standard filesystem APIs |
| Configuration | Dataclasses or Pydantic |
| Retry policy | Small internal implementation or a well-maintained retry library |
| CLI | Typer, optional |
| Testing | pytest, pytest-asyncio |
| Mock HTTP | respx or an equivalent compatible tool |
| Coverage | pytest-cov |
| Benchmarking | pytest-benchmark or custom reproducible scripts |
| Linting | Ruff |
| Type checking | mypy or Pyright |
| Build backend | Hatchling or another standard PEP 517 backend |
| Packaging | `build` and `twine` |
| CI | GitHub Actions |

### Important implementation decision

Do not assume that replacing an SDK with `httpx` automatically improves performance.

Compare the official SDK and direct asynchronous HTTP access for the operations needed by the MVP. Choose the approach that provides the best combination of correctness, maintainability, authentication support, and measured performance.

Google Drive API support for HTTP/2, resumable downloads, byte ranges, and other transport features must be verified for the actual endpoint and operation before relying on them.

---

# 5. High-Level Architecture

Organize the application into independently testable modules.

```text
cloudsync/
├── pyproject.toml
├── README.md
├── LICENSE
├── PROJECT_SPEC.md
├── .gitignore
├── src/
│   └── cloudsync/
│       ├── __init__.py
│       ├── models.py
│       ├── config.py
│       ├── exceptions.py
│       ├── engine.py
│       ├── scheduler.py
│       ├── worker.py
│       ├── queue.py
│       ├── concurrency.py
│       ├── rate_limiter.py
│       ├── retry.py
│       ├── metrics.py
│       ├── logging_config.py
│       ├── storage/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── local.py
│       │   └── cache.py
│       ├── metadata/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   └── sqlite.py
│       ├── connectors/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   └── google_drive/
│       │       ├── __init__.py
│       │       ├── auth.py
│       │       ├── client.py
│       │       ├── discovery.py
│       │       ├── download.py
│       │       ├── changes.py
│       │       └── mapping.py
│       └── cli.py
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── performance/
│   └── fixtures/
├── examples/
└── benchmarks/
```

Keep the initial implementation small. Modules may be combined where separation would otherwise create unnecessary complexity.

Do not implement every file in this tree before testing the core workflow.

---

# 6. Core Data Models

Use typed models and stable internal identifiers.

## 6.1 RemoteFile

Represents a file discovered on a provider.

Suggested fields:

```python
@dataclass(frozen=True)
class RemoteFile:
    provider: str
    provider_file_id: str
    name: str
    mime_type: str
    size_bytes: int | None
    modified_at: datetime | None
    created_at: datetime | None
    parent_ids: tuple[str, ...]
    web_url: str | None
    etag: str | None
    checksum: str | None
    is_native_document: bool
    metadata: Mapping[str, object]
```

The exact fields should be adapted to actual provider capabilities.

Important requirements:

- Do not assume every provider supplies an ETag.
- Do not assume every file has a known size.
- Do not use a filename as a globally unique identifier.
- Preserve the provider's native file ID.
- Represent missing values explicitly.
- Keep provider-specific fields in a separate metadata mapping.
- Normalize timestamps to timezone-aware UTC values internally.

## 6.2 Folder

A folder is a remote resource that can contain child resources.

Store relationships using provider IDs rather than relying exclusively on paths.

A path is useful for presentation but is not a reliable permanent identity because files can move or be renamed.

Google Drive also permits certain folder relationships that do not behave like a simple, unique-parent filesystem tree. The internal model should not assume a strict tree unless the provider guarantees it.

## 6.3 LocalFileRef

Represents the local or external representation of a remote file.

```python
@dataclass(frozen=True)
class LocalFileRef:
    provider: str
    provider_file_id: str
    storage_uri: str
    representation: str
    size_bytes: int | None
    checksum: str | None
    synced_at: datetime
```

`storage_uri` should identify the stored object without assuming every backend has a local filesystem path.

For local storage, expose a `path` convenience property only when applicable.

## 6.4 SyncEvent

Represent synchronization outcomes explicitly.

Possible event types:

- `FILE_DISCOVERED`
- `DOWNLOAD_STARTED`
- `FILE_ADDED`
- `FILE_UPDATED`
- `FILE_UNCHANGED`
- `FILE_DELETED`
- `DOWNLOAD_FAILED`
- `PERMISSION_CHANGED`
- `SYNC_COMPLETED`

Events should include identifiers, timestamps, and relevant structured metadata.

Do not expose access tokens, refresh tokens, or sensitive file content in events or logs.

---

# 7. Provider Abstraction

Define a provider interface that separates remote operations from scheduling and storage.

Conceptually:

```python
class StorageProvider(Protocol):
    async def list_children(
        self,
        parent_id: str,
        page_token: str | None = None,
    ) -> Page[RemoteFile]:
        ...

    async def get_file(
        self,
        file_id: str,
    ) -> RemoteFile:
        ...

    async def download(
        self,
        file: RemoteFile,
        destination: Path,
    ) -> DownloadResult:
        ...

    async def list_changes(
        self,
        cursor: str,
    ) -> ChangePage:
        ...

    async def get_start_cursor(self) -> str:
        ...
```

This is an interface sketch, not a requirement to use these exact signatures.

The implementation must support pagination, errors, provider-specific representations, and cursor persistence.

### Provider-specific behavior

Google Drive should be the first implementation.

Other connectors should eventually implement the same internal contract, but provider-specific behavior must not be artificially hidden when it affects correctness.

For example:

- Google-native documents may need export operations.
- Ordinary binary files use download operations.
- Providers have different pagination and change-tracking semantics.
- Permission models differ.
- Some providers expose content hashes; others do not.

---

# 8. Discovery Engine

The discovery engine explores the remote folder structure and generates work for the scheduler.

It must not download all files before the download workers can start.

## 8.1 Dynamic discovery

Initial queue:

```text
ROOT FOLDER
```

A discovery worker processes the root and discovers:

```text
Finance
Engineering
HR
```

These are added to the queue.

Other workers can process those folders immediately.

As Engineering is explored, its child folders and files are discovered and scheduled.

This allows discovery and downloading to overlap.

## 8.2 Pagination

Every paginated API must be fully handled.

The implementation must:

- Follow page tokens.
- Avoid duplicate scheduling.
- Handle empty pages.
- Detect pagination failures.
- Respect API quota constraints.
- Persist enough state to resume discovery after interruption.

Do not assume a single listing request returns every child.

## 8.3 Deduplication

Use a stable task identity such as:

```text
provider + provider_file_id + operation + representation
```

Maintain in-flight task state so the same file is not downloaded multiple times concurrently.

---

# 9. Scheduling and Work Distribution

The scheduler is one of the primary learning and engineering goals.

It should be provider-independent.

## 9.1 Dynamic worker pool

Avoid permanently assigning each worker a specific folder.

Use a shared work queue.

Conceptually:

```python
async def worker(queue, engine):
    while True:
        task = await queue.get()

        try:
            if task is STOP:
                return

            await engine.execute(task)

        finally:
            queue.task_done()
```

This is a simplified illustration. Production code must handle exceptions, task accounting, cancellation, retries, and shutdown correctly.

A task may discover new work and add it to the same queue.

Workers that finish a small folder can immediately help with work discovered elsewhere.

## 9.2 Task types

Begin with:

- `DiscoverFolderTask`
- `DownloadFileTask`
- `VerifyFileTask`
- `DeleteCachedFileTask`

Add other task types only when necessary.

## 9.3 Task priorities

Start with FIFO scheduling.

Later, evaluate whether priorities improve performance.

Possible considerations:

- Retry tasks.
- Small files.
- Large files.
- Discovery tasks.
- Metadata refresh tasks.

Do not prioritize only by file size without measuring the consequences. Starvation of large files must be avoided.

## 9.4 Work stealing

A shared queue already provides basic dynamic load balancing.

Implement a more sophisticated work-stealing algorithm only if profiling demonstrates that a shared queue is a bottleneck.

Do not claim to implement work stealing if workers simply pull tasks from a common queue.

## 9.5 Queue backpressure

The queue must not grow without bound for large repositories.

Use a bounded queue or another controlled scheduling mechanism.

If discovery produces tasks faster than workers can consume them, the discovery stage should naturally slow down.

Take care to avoid deadlocks when workers both produce and consume work. Reserve capacity for task generation or use a design that cannot block every worker while it tries to enqueue children.

---

# 10. Concurrency Model: Asyncio, Threads, and Processes

The first version should use asynchronous I/O.

Do not introduce multiprocessing or Rust before measuring the Python implementation.

## 10.1 Asyncio

Use `asyncio` for concurrent network operations:

- API requests.
- Folder discovery.
- Download coordination.
- Retry waits.
- Asynchronous queue operations.

`asyncio` allows many tasks to make progress while other tasks wait for I/O. It does not, by itself, execute CPU-heavy Python code in parallel.

## 10.2 Threads

Use threads only when a required library performs blocking I/O and does not offer a suitable asynchronous interface, or when measurements demonstrate a benefit.

Do not create one operating-system thread per remote file.

Use a bounded executor when threads are needed.

## 10.3 Processes

Consider multiprocessing later for CPU-heavy work such as:

- Large-scale checksum computation, if profiling justifies it.
- CPU-intensive metadata transformations.
- Compression or transformations implemented in Python.

Downloading files should not require multiprocessing simply to achieve concurrency.

## 10.4 Execution model

Initial design:

```text
One Python process
       |
       v
Asyncio event loop
       |
       +---- Discovery tasks
       |
       +---- Download tasks
       |
       +---- Metadata tasks
       |
       +---- Retry and verification tasks
```

Use semaphores, queues, and explicit rate limiters to control resource use.

---

# 11. Semaphores and Concurrency Limits

A semaphore limits the number of operations that may hold a permit simultaneously.

It is not itself a rate limiter.

Example:

```python
download_semaphore = asyncio.Semaphore(10)

async def download_file(file):
    async with download_semaphore:
        await provider.download(file)
```

This permits at most ten operations to hold the download semaphore concurrently.

The actual implementation must choose where to acquire and release permits.

Do not hold an API semaphore while performing unrelated slow disk operations unless that is intentional.

## 11.1 Separate limits

Potential controls:

```python
ConcurrencyConfig(
    discovery_concurrency=10,
    metadata_concurrency=20,
    download_concurrency=10,
    storage_concurrency=8,
)
```

These values are examples, not assumed Google Drive limits.

Use provider-specific configuration and measured defaults.

A single semaphore should not automatically control every operation because listing, metadata requests, and content downloads can have different bottlenecks.

## 11.2 Adaptive concurrency

After fixed limits are stable, investigate an adaptive controller.

Signals may include:

- Request latency.
- HTTP 429 responses.
- Retry frequency.
- HTTP 5xx responses.
- Queue backlog.
- Connection errors.
- Download throughput.

A possible policy:

1. Start with a conservative concurrency limit.
2. Increase it gradually when requests succeed consistently and latency remains healthy.
3. Reduce it when throttling or repeated transient errors occur.
4. Enforce configured minimum and maximum values.
5. Add a cooldown to avoid oscillation.
6. Record each adjustment in metrics.

Important: adaptive concurrency is an optimization, not a substitute for documented provider quotas.

Changing the capacity of a semaphore while requests are active requires careful synchronization. Prefer an explicit concurrency-controller abstraction instead of modifying semaphore internals.

---

# 12. Rate Limiting

A rate limiter controls how frequently requests are initiated.

For example, a rate limit of ten requests per second constrains request starts over time. A semaphore with ten permits does not provide that guarantee.

The implementation may need both:

```text
Worker Pool
    |
    v
Rate Limiter
    |
    v
Concurrency Semaphore
    |
    v
Provider API
```

The precise ordering and permit lifetime should be designed carefully so that tasks do not hold scarce concurrency permits while waiting unnecessarily for rate-limit tokens.

## 12.1 Rate-limiter requirements

Support:

- Configurable request rates where provider quotas are known.
- Separate buckets for operation categories when appropriate.
- Handling of HTTP 429.
- `Retry-After` where provided.
- Exponential backoff with jitter.
- Cancellation-safe waiting.
- Metrics for throttling and waiting time.

Do not hard-code a universal Google Drive request rate.

Google quotas depend on API quota configuration and can change. Consult the current official documentation and test with the actual Cloud project.

The scheduler must remain correct when the provider lowers the effective available request rate.

---

# 13. Google Drive Integration

Use the official Google Drive API v3.

Documentation:

- API overview: https://developers.google.com/workspace/drive/api/guides/about-sdk
- Python quickstart: https://developers.google.com/workspace/drive/api/quickstart/python
- Files API: https://developers.google.com/workspace/drive/api/reference/rest/v3/files
- Download and export guide: https://developers.google.com/workspace/drive/api/guides/manage-downloads
- Changes API: https://developers.google.com/workspace/drive/api/guides/manage-changes
- Quotas: https://developers.google.com/workspace/drive/api/guides/limits

Verify current documentation before implementing each API operation.

## 13.1 Authentication

Support personal Google accounts through an OAuth desktop application.

Developer setup:

1. Create a Google Cloud project.
2. Enable the Google Drive API.
3. Configure the OAuth consent screen.
4. Create an OAuth desktop client.
5. Download credentials locally.
6. Authenticate the test account.
7. Store credentials securely.

Never commit OAuth client secrets, refresh tokens, access tokens, or real user files to GitHub.

Use the minimum scopes that support the selected features. Read-only access may be enough for initial discovery and download tests. Expand scopes only when required.

Google OAuth testing mode, verification requirements, and refresh-token behavior must be checked against the current Google documentation.

## 13.2 File discovery

Implement:

- Root discovery.
- Child listing.
- Pagination.
- Recursive traversal.
- MIME type handling.
- Metadata retrieval.
- Stable file IDs.
- Folder ID tracking.

Handle trashed files and shortcuts explicitly.

Avoid assuming every item with a folder-like name or MIME type behaves like a normal filesystem directory.

Use the correct Google Drive query and shared-drive parameters for the account and resources being accessed.

## 13.3 File downloading

Distinguish at least two cases.

### Binary files

Examples:

- PDF.
- ZIP.
- Uploaded DOCX.
- JPEG.
- MP4.
- Arbitrary binary data.

Use the supported Drive download operation.

### Google-native files

Examples:

- Google Docs.
- Google Sheets.
- Google Slides.

These may need export operations rather than ordinary binary download.

Represent the requested output format explicitly:

```python
Representation(
    mode="original",
)
```

or:

```python
Representation(
    mode="export",
    mime_type="text/csv",
)
```

The API must reject unsupported representations clearly.

A native Google document exported to CSV, HTML, PDF, or another format is a derived representation, not the original editable file. Store the representation type in metadata.

## 13.4 Streaming

Stream downloaded bytes to a temporary destination instead of buffering large files entirely in memory.

Conceptually:

```text
HTTP response stream
        |
        v
Temporary file
        |
        v
Size/checksum validation
        |
        v
Atomic finalization
```

If a download fails, do not expose the partial file as a successfully synchronized object.

## 13.5 Resuming downloads

Investigate HTTP range requests and resumable behavior for supported download endpoints.

Only resume when the server and operation support it and the stored partial file is known to match the current remote version.

Otherwise restart safely.

## 13.6 Changes API

Use the Drive Changes API to avoid rescanning and downloading the entire drive on every run.

Persist the change cursor.

The synchronization sequence should be:

1. Establish an initial baseline.
2. Discover and synchronize the initial set of files.
3. Persist a valid starting/change cursor.
4. Fetch subsequent change pages.
5. Schedule relevant additions and updates.
6. Process deletions and removed access where applicable.
7. Persist cursor progress safely.
8. Resume after interruption.

The exact bootstrap and cursor-commit sequence must follow Google Drive's documented semantics to avoid missing changes between initial discovery and ongoing synchronization.

Do not advance the durable cursor past changes that have not been safely recorded for processing. Use a transactional checkpoint or durable work ledger.

Handle invalidated cursors by performing the documented recovery procedure.

---

# 14. Storage Backend

The storage layer must not depend on Google Drive.

Define a common interface:

```python
class StorageBackend(Protocol):
    async def put(
        self,
        key: str,
        source: Path,
    ) -> StorageResult:
        ...

    async def get(
        self,
        key: str,
        destination: Path,
    ) -> None:
        ...

    async def exists(self, key: str) -> bool:
        ...

    async def delete(self, key: str) -> None:
        ...
```

Adapt the signatures to the needs of each backend.

## 14.1 Local filesystem

Implement this first.

Requirements:

- Configurable cache root.
- Safe filenames and paths.
- Temporary downloads.
- Atomic finalization where supported.
- Directory creation.
- File existence checks.
- Capacity monitoring where practical.
- Optional cache eviction in a later phase.

Do not construct paths directly from untrusted remote filenames. Use stable IDs or safe object keys to avoid traversal, collisions, and platform-specific path problems.

## 14.2 External storage

Later candidates:

- Amazon S3.
- Azure Blob Storage.
- Google Cloud Storage.
- MinIO.
- S3-compatible object stores.

Do not assume all storage backends support atomic rename or identical consistency semantics.

For large object-store uploads, use the backend's appropriate multipart or streaming mechanisms.

## 14.3 Storage key strategy

Prefer stable keys based on provider identity and file ID.

For example:

```text
google_drive/{account_id}/{file_id}/{representation}
```

Do not use a remote path as the sole storage key because a rename or move should not necessarily require downloading the content again.

The key design must prevent cross-account collisions and keep sensitive identifiers out of public URLs and logs.

---

# 15. Metadata Database and Cache

Use SQLite for the initial implementation.

Suggested logical tables:

### files

- provider
- account identifier
- provider file ID
- name
- MIME type
- parent IDs or relationships
- remote modified time
- remote version marker or checksum
- size
- current storage key
- representation
- local checksum
- sync status
- last successful sync time

### tasks

- task ID
- task type
- resource identity
- status
- retry count
- last error category
- next retry time
- creation time
- completion time

### sync_state

- provider
- account identifier
- cursor or change token
- checkpoint metadata
- last successful run

### Optional later tables

- permission snapshots
- sync events
- metrics summaries

Use transactions for state changes that must remain consistent.

Do not store OAuth secrets in this database unless a deliberate secure credential-storage design is implemented.

---

# 16. Incremental Synchronization and Consistency

A file should not be downloaded on every run merely because it exists remotely.

Compare available remote version information with local metadata.

Potential comparison fields:

- Provider revision/version.
- ETag.
- Modified time.
- Provider checksum.
- Size.

These are provider-dependent. Modified time and size alone are not reliable proof that content is unchanged.

Use a confidence-aware change-detection strategy.

## 16.1 Desired behavior

If 1,000 files have been synchronized and only ten files change:

- Discover the relevant changes.
- Schedule only necessary downloads.
- Leave unchanged files untouched.
- Process deletions.
- Update metadata.
- Preserve valid cache entries.

The goal is to minimize redundant network transfer while preserving correctness.

## 16.2 Deletions

Handle remote deletion explicitly.

Do not immediately erase local files merely because a listing request failed or a file temporarily became inaccessible.

Distinguish:

- Remote deletion.
- Access revoked.
- Temporary API error.
- Missing result caused by incomplete discovery.
- Local cache eviction.

Permission changes may require deleting cached content or marking it inaccessible, depending on the application's documented consistency and security model.

---

# 17. Retry and Error Handling

Classify errors rather than retrying everything indiscriminately.

Examples:

| Error | Expected handling |
|---|---|
| HTTP 429 | Respect `Retry-After` where present; back off |
| HTTP 5xx | Retry with exponential backoff and jitter |
| Network timeout | Retry within configured bounds |
| Authentication expiry | Refresh credentials when possible |
| Invalid credentials | Stop or require reauthentication |
| HTTP 403 | Inspect the reason; do not blindly retry |
| HTTP 404 | Reconcile whether the file was deleted or became inaccessible |
| Unsupported export | Report a permanent operation error |
| Disk full | Stop or defer safely; preserve recoverable state |
| Invalid local path | Report a local storage error |
| Checksum mismatch | Retry or mark the transfer as failed |

Set a maximum retry count or retry deadline.

Avoid infinite retries.

Retry delays must not block the entire worker pool.

---

# 18. Integrity and Safe Downloads

A file should become visible as synchronized only after successful transfer and validation.

Recommended flow:

1. Create a unique temporary file.
2. Stream data into it.
3. Track bytes received.
4. Verify expected size when known.
5. Verify a provider checksum when available and semantically appropriate.
6. Compute a local checksum if enabled.
7. Atomically finalize the local file where supported.
8. Commit metadata only after the stored representation is valid.

Do not compare different checksum algorithms or treat a provider-specific checksum as interchangeable with SHA-256.

Hashing should be optional and benchmarked. If the provider provides a reliable content hash for the relevant file type, use it when appropriate.

For native documents and exported representations, the original file may not have a directly comparable content checksum.

---

# 19. Observability and Metrics

Expose structured metrics for each synchronization run.

At minimum:

- Files discovered.
- Files scheduled.
- Files downloaded.
- Files skipped as unchanged.
- Files deleted.
- Failed tasks.
- Retry count.
- Number of active workers.
- Queue depth.
- API request count.
- HTTP 429 count.
- Request latency.
- Download throughput.
- Bytes downloaded.
- Disk-write duration.
- Time spent waiting for rate-limit tokens.
- Time spent waiting for semaphore permits.
- Total runtime.
- Peak memory usage where measurable.

Use these measurements to guide optimizations.

Do not log file contents, access tokens, refresh tokens, or other secrets.

---

# 20. Benchmarking Strategy

Performance claims must be based on reproducible measurements.

Do not invent performance numbers or claim a speedup without measuring it.

## 20.1 Benchmark scenarios

Create benchmark datasets or a controlled Google Drive test account containing:

1. Many small files.
2. Medium-sized files.
3. A small number of large files.
4. Mixed file sizes.
5. Deeply nested folders.
6. A wide folder containing many children.
7. A dataset with unchanged files.
8. A dataset with a small number of modified files.
9. A dataset with deletions.
10. A run interrupted and resumed.

Record total file count, size distribution, folder count, network conditions, and API quota configuration.

## 20.2 Compare concurrency settings

Start with fixed concurrency settings such as:

- 1
- 5
- 10
- 20
- 40

These are experimental values, not recommendations for every Google Drive account.

Measure:

- Total synchronization time.
- Files per second.
- MB per second.
- API requests per second.
- Throttling rate.
- Failure rate.
- Peak memory.
- CPU utilization.

Repeat runs and report medians and variability.

Keep the provider account, data, network conditions, and cache state as consistent as practical.

## 20.3 Compare execution models

Compare:

- Sequential Python.
- Concurrent `asyncio` Python.
- Python with bounded workers and a shared queue.
- Python with a fixed rate limiter and semaphore.
- Python with adaptive concurrency.
- Rust implementation of a measured CPU-intensive component, if justified.

Keep the algorithms and network conditions comparable.

A Rust implementation should not be credited with an improvement caused by a different concurrency limit, caching strategy, or number of API calls.

## 20.4 Rust decision criteria

Only consider Rust after profiling.

Potential candidates:

- CPU-heavy indexing.
- Large-scale hashing.
- High-volume metadata transformations.
- A demonstrated scheduler bottleneck.

Do not assume the scheduler is the bottleneck merely because it is written in Python.

For a network-bound workload, expect that reducing redundant requests and improving scheduling can matter much more than changing the implementation language.

---

# 21. Security and Privacy

The project may have access to private cloud documents. Security is a core requirement.

Implement:

- Minimum OAuth scopes.
- Secure credential handling.
- No committed secrets.
- Redacted logs.
- Safe local path handling.
- Temporary-file cleanup.
- Explicit account and storage namespaces.
- Careful deletion semantics.
- Clear cache retention policies.
- Least-privilege documentation.
- No public exposure of private cached files by default.

Document that local synchronization creates another copy of remote content. Revoked remote access does not automatically erase a previously downloaded local copy unless the synchronization policy explicitly handles it.

Do not describe a local cache as secure merely because the original provider uses authentication.

---

# 22. Testing Strategy

## 22.1 Unit tests

Test:

- Metadata normalization.
- Task identity.
- Queue accounting.
- Semaphore limits.
- Rate limiter behavior.
- Retry policies.
- Checkpoint persistence.
- Cache hit and miss behavior.
- Safe path generation.
- File integrity validation.
- Change-event handling.

## 22.2 Concurrency tests

Use controlled fake operations with artificial delays.

Verify that:

- Active downloads never exceed the configured limit.
- Tasks do not run twice unnecessarily.
- Queue accounting is correct.
- Exceptions do not permanently kill all workers.
- Cancellation does not leave the queue in an inconsistent state.
- Retries are bounded.
- A full bounded queue does not deadlock discovery.
- Shutdown completes cleanly.
- Adaptive concurrency stays within configured limits.

## 22.3 Integration tests

Use a dedicated Google test account and synthetic files.

Cover:

- OAuth setup.
- Listing.
- Recursive discovery.
- Downloading.
- Exporting Google-native documents.
- Pagination.
- Incremental changes.
- Deletions.
- Interrupted downloads.
- Restart recovery.
- Authentication expiry.

Integration tests that require credentials should be opt-in and must not run against a user's production drive by default.

## 22.4 Fault injection

Simulate:

- Timeouts.
- HTTP 429.
- HTTP 500.
- Connection resets.
- Expired credentials.
- Disk-full errors.
- Corrupt or partial downloads.
- Invalid checkpoints.
- Cursor invalidation.

The system should fail predictably and recover where possible.

---

# 23. Public Python API

Keep the public interface simple.

A conceptual example:

```python
from cloudsync import SyncEngine, SyncConfig
from cloudsync.connectors.google_drive import GoogleDriveConnector
from cloudsync.storage.local import LocalStorage

connector = GoogleDriveConnector.from_oauth(
    credentials_path="credentials.json",
)

storage = LocalStorage(
    root="./cloud-cache",
)

config = SyncConfig(
    discovery_concurrency=10,
    download_concurrency=10,
)

engine = SyncEngine(
    connector=connector,
    storage=storage,
    config=config,
)

result = await engine.sync()

print(result.files_downloaded)
print(result.bytes_downloaded)
print(result.files_skipped)
print(result.failures)
```

This is an illustrative API. Refine it as the implementation evolves.

Requirements:

- No authentication or network requests during package import.
- Explicit configuration.
- Clear exceptions.
- Typed public models.
- Async methods for asynchronous operations.
- Documented cancellation behavior.
- Stable public exports.
- Useful result objects.
- Support for dry-run or preview mode when practical.

Avoid exposing internal worker implementation details as mandatory public API.

---

# 24. CLI

After the Python API works, consider a small command-line interface.

Potential commands:

```bash
cloudsync auth google-drive
cloudsync discover
cloudsync sync
cloudsync status
cloudsync benchmark
```

The CLI should support a configuration file and clear progress reporting.

Do not print credentials.

A `status` command should report useful information such as:

- Last successful sync.
- Number of cached files.
- Number of pending tasks.
- Failed tasks.
- Total cached bytes.
- Provider connection status where available.

---

# 25. Python Package and PyPI Publishing

Use a standard `pyproject.toml` configuration.

The package should include:

- Name.
- Version.
- Description.
- Supported Python versions.
- Runtime dependencies.
- Optional dependency groups.
- License.
- Project URLs.
- README.
- Package discovery configuration.

Use a `src/` layout and test installation from a built wheel.

## 25.1 Development installation

```bash
python -m venv .venv
```

Activate the virtual environment and install development dependencies.

Then:

```bash
python -m pip install -e .
pytest
```

## 25.2 Build

```bash
python -m pip install build
python -m build
```

Inspect the resulting wheel and source distribution.

## 25.3 Test publishing

Use TestPyPI before publishing a public release.

```bash
python -m pip install twine
python -m twine check dist/*
```

Upload to TestPyPI using a securely configured token.

Test installing the package into a clean virtual environment.

## 25.4 Production publishing

Once the package is ready:

- Create or configure the PyPI project.
- Use a trusted publishing workflow from GitHub Actions when practical.
- Avoid hard-coding publishing tokens.
- Tag releases.
- Publish release notes.
- Verify installation from PyPI.

PyPI package names are unique. Check name availability before committing to a final project name.

Use semantic versioning or a clearly documented pre-1.0 versioning policy.

---

# 26. Continuous Integration

Configure GitHub Actions to run:

- Ruff linting.
- Formatting checks.
- Type checking.
- Unit tests.
- Coverage reporting.
- Package build.
- Installation smoke tests.

Integration tests requiring OAuth credentials should be isolated from ordinary pull-request CI.

Do not store real credentials in repository files or public logs.

Add a dependency update strategy and security scanning when practical.

---

# 27. Implementation Roadmap

Build incrementally. Every phase should leave the project runnable and tested.

## Phase 0: Repository and design

Tasks:

- Choose a provisional package name.
- Create the repository.
- Add the `src/` layout.
- Add `pyproject.toml`.
- Configure Ruff, pytest, and type checking.
- Write a short README.
- Define the initial public data models.
- Define the provider and storage interfaces.
- Add `.gitignore` rules for credentials, caches, and local data.

Deliverable: An installable package skeleton with passing tests.

## Phase 1: Minimal Google Drive integration

Tasks:

- Configure OAuth for a personal test account.
- List files and folders.
- Handle pagination.
- Retrieve normalized metadata.
- Download one binary file.
- Export one Google-native document.
- Save files to a local directory.
- Add structured error handling.

Deliverable: A reliable sequential prototype.

Do not implement adaptive scheduling yet.

## Phase 2: Concurrent downloads

Tasks:

- Add asynchronous HTTP operations where appropriate.
- Implement a shared task queue.
- Implement a bounded worker pool.
- Add semaphores.
- Add basic rate limiting.
- Add streaming downloads.
- Add retries and backoff.
- Measure maximum active operations.

Deliverable: A concurrent implementation with tested resource limits.

## Phase 3: Discovery and downloading pipeline

Tasks:

- Add recursive discovery.
- Generate tasks dynamically.
- Let discovery and downloads overlap.
- Add deduplication.
- Add queue backpressure.
- Handle worker exceptions and shutdown.
- Add progress metrics.

Deliverable: A dynamically balanced synchronization pipeline.

## Phase 4: Metadata persistence and restart recovery

Tasks:

- Add SQLite.
- Persist remote metadata.
- Persist local storage references.
- Track task states.
- Add checkpoints.
- Resume interrupted downloads safely.
- Prevent redundant downloads.
- Add fault-injection tests.

Deliverable: A restartable synchronization engine.

## Phase 5: Incremental synchronization

Tasks:

- Integrate the Drive Changes API.
- Persist change cursors.
- Handle modifications and deletions.
- Avoid losing changes across interrupted runs.
- Handle cursor invalidation.
- Reconcile incomplete operations.

Deliverable: A system that synchronizes changes instead of repeatedly fetching everything.

## Phase 6: Benchmarking and optimization

Tasks:

- Build repeatable synthetic workloads.
- Compare sequential and concurrent execution.
- Vary concurrency settings.
- Record throughput, memory, latency, and errors.
- Profile the implementation.
- Identify genuine bottlenecks.
- Test adaptive concurrency against a fixed baseline.

Deliverable: A benchmark report based on reproducible results.

## Phase 7: Public release

Tasks:

- Stabilize the public API.
- Complete documentation.
- Add examples.
- Add license and contribution guidelines.
- Configure CI.
- Test installation from a wheel.
- Publish a test release.
- Publish an initial PyPI release when ready.

Deliverable: A usable open-source package.

## Phase 8: Advanced extensions

Potential future work:

- SharePoint and OneDrive connectors.
- S3-compatible storage.
- External storage backends.
- Permission synchronization.
- Adaptive scheduling.
- Cache eviction.
- Additional integrity checks.
- Distributed workers.
- Rust acceleration for proven bottlenecks.

Do not start these extensions until the core engine is reliable.

---

# 28. Definition of Done for the MVP

The MVP is complete when all the following are true:

- [ ] A personal Google account can authenticate securely.
- [ ] The engine can discover nested folders.
- [ ] Pagination is handled correctly.
- [ ] Binary files can be downloaded.
- [ ] Google-native files can be exported to supported representations.
- [ ] Files are written safely to local storage.
- [ ] Metadata persists in SQLite.
- [ ] Concurrent downloads use a bounded worker pool.
- [ ] Semaphore limits are verified by automated tests.
- [ ] Rate limiting is separate from concurrency limiting.
- [ ] HTTP 429 responses are handled correctly.
- [ ] Transient errors use bounded retries.
- [ ] Failed transfers do not appear as successful cache entries.
- [ ] Restarting does not unnecessarily repeat completed work.
- [ ] Incremental changes can be synchronized.
- [ ] Deletions are handled deliberately.
- [ ] Credentials and private content are not leaked in logs.
- [ ] Unit tests and integration tests pass.
- [ ] A reproducible benchmark compares sequential and concurrent implementations.
- [ ] The package can be built and installed from a wheel.
- [ ] Documentation explains setup, security, limitations, and usage.

---

# 29. Design Principles

Keep these principles in mind throughout implementation.

1. **Correctness before speed.** A fast sync engine that silently misses files is not useful.
2. **Measure before optimizing.** Do not assume Rust, HTTP/2, or more workers will improve performance.
3. **Use bounded concurrency.** Never create an unbounded number of active download operations.
4. **Separate rate limiting from concurrency control.**
5. **Prefer asynchronous I/O for network-bound work.**
6. **Use a dynamic shared queue before implementing sophisticated work stealing.**
7. **Make storage and providers pluggable.**
8. **Keep parsing and embedding outside the core package.**
9. **Preserve stable resource identities.** Paths and filenames can change.
10. **Treat retries, checkpoints, and cancellation as first-class behavior.**
11. **Never assume a remote operation is idempotent without verifying its semantics.**
12. **Do not publish invented benchmark results.**
13. **Do not store credentials or private file content in Git.**
14. **Keep the public API smaller than the internal implementation.**
15. **Do not introduce Rust until profiling demonstrates a worthwhile use case.**

---

# 30. Instructions for the Coding Agent

Act as a senior Python infrastructure engineer.

Your task is to turn this specification into a working, maintainable open-source project.

Follow these instructions:

1. Inspect the existing repository before changing anything.
2. If the repository is empty, initialize the project structure.
3. Identify ambiguities and document important decisions.
4. Verify current Google Drive API behavior against official documentation when needed.
5. Implement the project in small, testable phases.
6. Do not generate the entire codebase in one pass.
7. Do not leave the repository with nonfunctional placeholders presented as completed features.
8. Add tests alongside each feature.
9. Run the tests after meaningful changes.
10. Fix failures before moving to the next phase.
11. Keep secrets, OAuth credentials, and downloaded private files out of source control.
12. Use typed models and clear interfaces.
13. Avoid unnecessary abstractions and dependencies.
14. Maintain an accurate README and update it as features become usable.
15. Never claim performance improvements without measured evidence.
16. Record important architecture decisions in short ADRs when useful.
17. Keep a `TODO.md` containing unfinished work and known limitations.
18. Prefer a working, reliable MVP over an ambitious but incomplete architecture.

## First tasks

Begin with the following:

1. Inspect the repository and determine its current state.
2. Propose a concise implementation plan based on this specification.
3. Create the minimal package skeleton and development tooling.
4. Implement the core models and provider/storage interfaces.
5. Add unit tests for those models and interfaces.
6. Run the test suite.
7. Report exactly what was implemented, which tests passed, and what remains.

Do not implement Rust, distributed workers, adaptive concurrency, or every provider in the first iteration.

**Initial milestone:** Build a small, working Google Drive-to-local-storage synchronization tool, then evolve it into a tested, concurrent, incremental synchronization library.
