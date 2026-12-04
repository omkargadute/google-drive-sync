import asyncio
import sqlite3
from dataclasses import replace

import httpx
import pytest

from cloudsync_lab.core import sync
from cloudsync_lab.demo import Demo
from cloudsync_lab.drive import Drive


async def test_bounded_downloads_skip_and_repair(tmp_path):
    first = await sync(Demo(15), "root", tmp_path, 3)
    assert first["downloaded"] == 15
    assert not first["failures"]
    assert 1 < first["peak_active"] <= 3
    assert first["peak_queue"] <= 6
    second = await sync(Demo(15), "root", tmp_path, 3)
    assert second["skipped"] == 15
    path = next((tmp_path / "objects").iterdir())
    path.write_bytes(b"x" * path.stat().st_size)
    repaired = await sync(Demo(15), "root", tmp_path, 3)
    assert repaired["downloaded"] == 1
    assert repaired["skipped"] == 14


async def test_failed_stream_never_committed_and_restart(tmp_path):
    class Broken(Demo):
        async def chunks(self, item):
            yield b"partial"
            raise OSError("connection lost")

    result = await sync(Broken(1), "root", tmp_path, 2)
    assert len(result["failures"]) == 1
    with sqlite3.connect(tmp_path / "metadata.sqlite") as db:
        assert db.execute("SELECT count(*) FROM objects").fetchone()[0] == 0
    assert not list((tmp_path / "objects").glob("*.partial"))
    assert (await sync(Demo(1), "root", tmp_path))["downloaded"] == 1


async def test_changing_remote_not_committed(tmp_path):
    class Changing(Demo):
        async def current(self, item):
            return replace(item, version="2")

    result = await sync(Changing(1), "root", tmp_path)
    assert result["downloaded"] == 0
    assert len(result["failures"]) == 1


async def test_cancellation_recovers(tmp_path):
    task = asyncio.create_task(sync(Demo(30, delay=0.05), "root", tmp_path, 2))
    await asyncio.sleep(0.08)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    result = await sync(Demo(30), "root", tmp_path, 2)
    assert result["downloaded"] + result["skipped"] == 30
    assert not result["failures"]


async def test_corrupt_checksum_rejected(tmp_path):
    class Corrupt(Demo):
        async def chunks(self, item):
            async for chunk in super().chunks(item):
                yield b"z" * len(chunk)

    result = await sync(Corrupt(1), "root", tmp_path)
    assert result["downloaded"] == 0
    assert len(result["failures"]) == 1


async def test_account_namespaces_do_not_collide(tmp_path):
    await sync(Demo(1), "root", tmp_path)
    other = Demo(1)
    other.namespace = "another-account"
    assert (await sync(other, "root", tmp_path))["downloaded"] == 1


async def test_remote_update_and_disappearance_retains_cache(tmp_path):
    await sync(Demo(1), "root", tmp_path)

    class Updated(Demo):
        def content(self, index):
            return b"new content"

        async def discover(self, root):
            async for item in super().discover(root):
                yield replace(item, version="2")

    result = await sync(Updated(1), "root", tmp_path)
    assert result["downloaded"] == 1
    absent = await sync(Demo(0), "root", tmp_path)
    assert absent["discovered"] == 0
    with sqlite3.connect(tmp_path / "metadata.sqlite") as db:
        assert db.execute("SELECT count(*) FROM objects").fetchone()[0] == 1


async def test_duplicate_discovery_and_stale_partial_cleanup(tmp_path):
    class Duplicate(Demo):
        async def discover(self, root):
            async for item in super().discover(root):
                yield item
                yield item

    (tmp_path / "objects").mkdir()
    (tmp_path / "objects" / "abandoned.partial").write_bytes(b"unfinished")
    result = await sync(Duplicate(3), "root", tmp_path, 1)
    assert result["downloaded"] == 3
    assert result["discovered"] == 3
    assert not list((tmp_path / "objects").glob("*.partial"))


def drive_for_test(tmp_path, monkeypatch, handler):
    class Credentials:
        valid = True
        token = "fake-not-a-secret"

    monkeypatch.setattr(
        "cloudsync_lab.drive.Credentials.from_authorized_user_file", lambda *_: Credentials()
    )
    provider = Drive(tmp_path / "token.json", rate=10000)
    provider.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return provider


async def test_drive_pagination_exports_and_protocol_metrics(tmp_path, monkeypatch):
    def handler(request):
        if request.url.path.endswith("about"):
            return httpx.Response(200, json={"user": {"permissionId": "account"}})
        if request.url.path.endswith("files/root"):
            return httpx.Response(
                200, json={"id": "root", "mimeType": "application/vnd.google-apps.folder"}
            )
        if request.url.path.endswith("files"):
            if request.url.params.get("pageToken") == "page2":
                return httpx.Response(
                    200,
                    json={
                        "files": [
                            {
                                "id": "doc",
                                "name": "Doc",
                                "mimeType": "application/vnd.google-apps.document",
                                "version": "7",
                                "capabilities": {"canDownload": True},
                            }
                        ]
                    },
                )
            return httpx.Response(200, json={"files": [], "nextPageToken": "page2"})
        assert request.url.path.endswith("doc/export")
        assert request.url.params["mimeType"] == "application/pdf"
        return httpx.Response(200, content=b"pdf", extensions={"http_version": b"HTTP/2"})

    provider = drive_for_test(tmp_path, monkeypatch, handler)
    async with provider:
        items = [item async for item in provider.discover("root")]
        assert len(items) == 1
        assert b"".join([part async for part in provider.chunks(items[0])]) == b"pdf"
        assert provider.metrics()["http_versions"]["HTTP/2"] == 1


async def test_drive_retries_429_and_forbidden_is_permanent(tmp_path, monkeypatch):
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(403, json={"error": {"errors": [{"reason": "forbidden"}]}})

    async def no_sleep(_):
        pass

    monkeypatch.setattr("cloudsync_lab.drive.asyncio.sleep", no_sleep)
    provider = drive_for_test(tmp_path, monkeypatch, handler)
    try:
        with pytest.raises(httpx.HTTPStatusError):
            await provider.json("files", {})
        assert calls == 2
        assert provider.retries == 1
        assert provider.throttles == 1
    finally:
        await provider.client.aclose()
