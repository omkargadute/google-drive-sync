from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sqlite3
import time
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Protocol

import psutil
from filelock import FileLock

from .errors import SourceAccessError


@dataclass(frozen=True)
class RemoteFile:
    id: str
    name: str
    version: str
    representation: str = "original"
    size: int | None = None
    md5: str | None = None


class Provider(Protocol):
    namespace: str

    def discover(self, root: str) -> AsyncIterator[RemoteFile]: ...
    async def chunks(self, item: RemoteFile) -> AsyncIterator[bytes]:
        yield b""

    async def current(self, item: RemoteFile) -> RemoteFile: ...


@dataclass
class Metrics:
    discovered: int = 0
    downloaded: int = 0
    skipped: int = 0
    bytes_downloaded: int = 0
    peak_active: int = 0
    peak_queue: int = 0
    peak_rss_bytes: int = 0
    elapsed_seconds: float = 0
    failures: list[dict] = field(default_factory=list)
    decisions: list[dict] = field(default_factory=list)


async def sync(provider: Provider, root: str, cache: Path, concurrency: int = 5) -> dict:
    if concurrency < 1:
        raise ValueError("Concurrency must be positive")
    cache.mkdir(parents=True, exist_ok=True)
    # Fail promptly if another process is using this cache.
    with FileLock(str(cache / "sync.lock"), timeout=0):
        return await _sync(provider, root, cache, concurrency)


async def _sync(provider: Provider, root: str, cache: Path, concurrency: int) -> dict:
    metrics = Metrics()
    started = time.perf_counter()
    db = sqlite3.connect(cache / "metadata.sqlite")
    db.execute(
        "CREATE TABLE IF NOT EXISTS objects "
        "(key TEXT PRIMARY KEY, version TEXT, path TEXT, sha256 TEXT, size INTEGER)"
    )
    queue: asyncio.Queue = asyncio.Queue(maxsize=concurrency * 2)
    active = 0
    seen: set[str] = set()
    objects = cache / "objects"
    objects.mkdir(exist_ok=True)
    # Only temporary files owned by this engine are cleaned, under the cache lock.
    for partial in objects.glob("*.partial"):
        partial.unlink()

    async def sample():
        process = psutil.Process()
        while True:
            metrics.peak_rss_bytes = max(metrics.peak_rss_bytes, process.memory_info().rss)
            await asyncio.sleep(0.02)

    async def produce():
        async for item in provider.discover(root):
            key = hashlib.sha256(
                json.dumps([provider.namespace, item.id, item.representation]).encode()
            ).hexdigest()
            if key in seen:
                continue
            seen.add(key)
            metrics.discovered += 1
            await queue.put((key, item))
            metrics.peak_queue = max(metrics.peak_queue, queue.qsize())
        for _ in range(concurrency):
            await queue.put(None)

    async def transfer(key: str, item: RemoteFile):
        nonlocal active
        row = db.execute(
            "SELECT version,path,sha256,size FROM objects WHERE key=?", (key,)
        ).fetchone()
        if row and row[0] == item.version and item.version:
            target = cache / row[1]
            if target.is_file() and target.stat().st_size == row[3]:
                # Verify local edits/corruption rather than trusting size alone.
                digest = await asyncio.to_thread(hash_file, target)
                if digest == row[2]:
                    metrics.skipped += 1
                    metrics.decisions.append(
                        {
                            "id": item.id,
                            "name": item.name,
                            "representation": item.representation,
                            "path": str(target),
                            "action": "skip",
                            "reason": "version and local hash match",
                        }
                    )
                    return
        active += 1
        metrics.peak_active = max(metrics.peak_active, active)
        temporary = objects / f"{key}.partial"
        sha = hashlib.sha256()
        md5 = hashlib.md5(usedforsecurity=False)
        size = 0
        try:
            # Bounded disk writes are offloaded so disk I/O does not block networking.
            with temporary.open("wb") as output:
                async for chunk in provider.chunks(item):
                    await disk_io(output.write, chunk)
                    sha.update(chunk)
                    md5.update(chunk)
                    size += len(chunk)
                    metrics.bytes_downloaded += len(chunk)
                await disk_io(output.flush)
                await disk_io(os.fsync, output.fileno())
            if item.size is not None and size != item.size:
                raise ValueError("Downloaded size mismatch")
            if item.md5 and md5.hexdigest() != item.md5:
                raise ValueError("Downloaded checksum mismatch")
            latest = await provider.current(item)
            if latest.version != item.version:
                raise ValueError("Remote version changed during transfer; rerun sync")
            # Immutable content key keeps the old committed object valid across a crash.
            final = objects / f"{key}-{sha.hexdigest()}"
            os.replace(temporary, final)
            with db:
                db.execute(
                    "INSERT OR REPLACE INTO objects VALUES (?,?,?,?,?)",
                    (key, item.version, str(final.relative_to(cache)), sha.hexdigest(), size),
                )
            metrics.downloaded += 1
            metrics.decisions.append(
                {
                    "id": item.id,
                    "name": item.name,
                    "representation": item.representation,
                    "action": "download",
                    "path": str(final),
                }
            )
        finally:
            active -= 1
            temporary.unlink(missing_ok=True)

    async def worker():
        while True:
            task = await queue.get()
            try:
                if task is None:
                    return
                key, item = task
                try:
                    await transfer(key, item)
                except Exception as exc:  # noqa: BLE001 -- isolate per-file failures
                    # Do not record raw HTTP exceptions, which may contain sensitive URLs.
                    failure = {"id": item.id, "error": type(exc).__name__}
                    if isinstance(exc, SourceAccessError):
                        failure["reason"] = str(exc)
                    metrics.failures.append(failure)
            finally:
                queue.task_done()

    sampler = asyncio.create_task(sample())
    try:
        async with asyncio.TaskGroup() as group:
            group.create_task(produce())
            for _ in range(concurrency):
                group.create_task(worker())
    finally:
        sampler.cancel()
        await asyncio.gather(sampler, return_exceptions=True)
        db.close()
    metrics.elapsed_seconds = time.perf_counter() - started
    result = asdict(metrics)
    result["bytes_per_second"] = metrics.bytes_downloaded / metrics.elapsed_seconds
    return result


def hash_file(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


async def disk_io(operation, *args):
    """Finish an in-flight disk operation before cancellation closes its file."""
    task = asyncio.create_task(asyncio.to_thread(operation, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise
