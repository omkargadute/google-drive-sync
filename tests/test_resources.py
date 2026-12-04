import hashlib
import sqlite3

import httpx
import pytest

from cloudsync_lab.core import sync
from cloudsync_lab.drive import Drive
from cloudsync_lab.formats import DEFAULT_EXPORTS, DOC, DRAWING, SHEET, SLIDES
from cloudsync_lab.urls import parse_source


async def provider_with_handler(handler, source=None):
    provider = Drive(api_key="fake", rate=10000, source=source)
    await provider.client.aclose()
    provider.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return provider


@pytest.mark.parametrize(
    "url",
    [
        "https://drive.google.com/file/d/file/view",
        "https://drive.google.com/open?id=file",
        "https://drive.google.com/uc?id=file&export=download",
        "https://drive.usercontent.google.com/download?id=file&confirm=t",
        "file",
    ],
)
async def test_single_file_download_and_warm_skip_without_folder_listing(tmp_path, url):
    data = b"binary content"
    requests = []

    def handler(request):
        requests.append(request)
        assert request.url.path.endswith("files/file")
        if request.url.params.get("alt") == "media":
            return httpx.Response(200, content=data)
        return httpx.Response(
            200,
            json={
                "id": "file",
                "name": "sample.pdf",
                "version": "1",
                "mimeType": "application/pdf",
                "size": str(len(data)),
                "md5Checksum": hashlib.md5(data, usedforsecurity=False).hexdigest(),
            },
        )

    provider = await provider_with_handler(handler)
    async with provider:
        first = await sync(provider, url, tmp_path)
        second = await sync(provider, url, tmp_path)
    assert first["downloaded"] == 1 and not first["failures"]
    assert second["skipped"] == 1
    assert len(requests) == 4  # first metadata/download/recheck, then warm metadata


@pytest.mark.parametrize(
    "app,mime,fmt,expected",
    [
        ("document", DOC, None, DEFAULT_EXPORTS[DOC]),
        (
            "document",
            DOC,
            "docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
        ("spreadsheets", SHEET, None, DEFAULT_EXPORTS[SHEET]),
        ("spreadsheets", SHEET, "csv", "text/csv"),
        ("presentation", SLIDES, None, DEFAULT_EXPORTS[SLIDES]),
        (
            "presentation",
            SLIDES,
            "pptx",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ),
        ("drawings", DRAWING, None, DEFAULT_EXPORTS[DRAWING]),
        ("drawings", DRAWING, "svg", "image/svg+xml"),
    ],
)
async def test_native_exports_preserve_representation_on_recheck(
    tmp_path, app, mime, fmt, expected
):
    url = f"https://docs.google.com/{app}/d/native/" + (f"export?format={fmt}" if fmt else "edit")
    source = parse_source(url)

    def handler(request):
        if request.url.path.endswith("/export"):
            assert request.url.params["mimeType"] == expected
            assert "supportsAllDrives" not in request.url.params
            return httpx.Response(200, content=b"exported bytes")
        return httpx.Response(
            200, json={"id": "native", "name": "Document", "version": "2", "mimeType": mime}
        )

    # This path exercises parsed CLI input stored on the provider.
    provider = await provider_with_handler(handler, source)
    async with provider:
        result = await sync(provider, source.file_id, tmp_path)
        assert result["downloaded"] == 1 and not result["failures"]
        assert provider.metrics()["source"]["representation"] == expected
        assert bool(provider.metrics()["notes"]) == (fmt == "csv")
    with sqlite3.connect(tmp_path / "metadata.sqlite") as db:
        assert db.execute("SELECT count(*) FROM objects").fetchone()[0] == 1


async def test_different_representations_have_separate_cache_entries(tmp_path):
    exports = []

    def handler(request):
        if request.url.path.endswith("export"):
            exports.append(request.url.params["mimeType"])
            return httpx.Response(200, content=b"representation")
        return httpx.Response(
            200, json={"id": "doc", "name": "Doc", "version": "1", "mimeType": DOC}
        )

    provider = await provider_with_handler(handler)
    async with provider:
        for fmt in ("pdf", "docx", "pdf"):
            result = await sync(
                provider, f"https://docs.google.com/document/d/doc/export?format={fmt}", tmp_path
            )
            assert not result["failures"]
        assert result["skipped"] == 1
    assert len(exports) == 2


@pytest.mark.parametrize(
    "url,mime,can_download,error",
    [
        (
            "https://docs.google.com/document/d/item/export?format=png",
            DOC,
            True,
            "Unsupported export format",
        ),
        ("https://docs.google.com/document/d/item/edit", SHEET, True, "does not match"),
        (
            "https://drive.google.com/file/d/item/view",
            "application/vnd.google-apps.folder",
            True,
            "points to a folder",
        ),
        ("https://drive.google.com/drive/folders/item", "application/pdf", True, "non-folder"),
        (
            "https://drive.google.com/open?id=item",
            "application/vnd.google-apps.shortcut",
            True,
            "unsupported",
        ),
        ("https://drive.google.com/file/d/item/view", "application/pdf", False, "not permitted"),
    ],
)
async def test_resource_validation_prevents_wrong_download(url, mime, can_download, error):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "id": "item",
                "name": "item",
                "mimeType": mime,
                "capabilities": {"canDownload": can_download},
            },
        )

    provider = await provider_with_handler(handler)
    async with provider:
        with pytest.raises(ValueError, match=error):
            _ = [item async for item in provider.discover(url)]
    assert len(calls) == 1
