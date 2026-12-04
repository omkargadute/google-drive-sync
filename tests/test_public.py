import argparse
from types import SimpleNamespace

import httpx
import pytest

from cloudsync_lab.cli import folder_id, make_drive
from cloudsync_lab.core import sync
from cloudsync_lab.drive import Drive


async def test_public_sync_uses_key_without_oauth_and_propagates_resource_keys(
    tmp_path, monkeypatch
):
    def forbidden_oauth(*_):
        pytest.fail("Public mode must not load OAuth credentials")

    monkeypatch.setattr(
        "cloudsync_lab.drive.Credentials.from_authorized_user_file", forbidden_oauth
    )
    file = {
        "id": "file",
        "name": "test.bin",
        "mimeType": "application/octet-stream",
        "version": "1",
        "size": "3",
        "resourceKey": "child-key",
    }

    def handler(request):
        assert request.headers["X-Goog-Api-Key"] == "test-key"
        assert "authorization" not in request.headers
        assert "key=" not in str(request.url)
        assert not request.url.path.endswith("about")
        if request.url.path.endswith("files/root"):
            assert request.headers["X-Goog-Drive-Resource-Keys"] == "root/root-key"
            return httpx.Response(
                200, json={"id": "root", "mimeType": "application/vnd.google-apps.folder"}
            )
        if request.url.path.endswith("files"):
            assert request.headers["X-Goog-Drive-Resource-Keys"] == "root/root-key"
            assert request.url.params["includeItemsFromAllDrives"] == "true"
            return httpx.Response(200, json={"files": [file]})
        assert request.headers["X-Goog-Drive-Resource-Keys"] == "file/child-key"
        if request.url.params.get("alt") == "media":
            return httpx.Response(200, content=b"abc")
        return httpx.Response(200, json=file)

    args = SimpleNamespace(
        access="public",
        rate=10000,
        folder=folder_id("https://drive.google.com/drive/u/2/folders/root?resourcekey=root-key"),
    )
    monkeypatch.setenv("GOOGLE_DRIVE_API_KEY", "test-key")
    provider = make_drive(args, True)
    await provider.client.aclose()
    provider.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with provider:
        assert provider.namespace == "google-drive:public"
        result = await sync(provider, str(args.folder), tmp_path)
        assert result["downloaded"] == 1
        assert not result["failures"]
        assert provider.metrics()["access_mode"] == "public"
        assert "test-key" not in str(result)


async def test_private_folder_fails_before_listing(tmp_path):
    paths = []

    def handler(request):
        paths.append(request.url.path)
        return httpx.Response(404)

    provider = Drive(api_key="test-key", rate=10000)
    await provider.client.aclose()
    provider.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with provider:
        with pytest.raises(httpx.HTTPStatusError):
            _ = [item async for item in provider.discover("private")]
    assert len(paths) == 1


def test_missing_key_is_clear_and_does_not_fallback_to_oauth(monkeypatch):
    monkeypatch.delenv("GOOGLE_DRIVE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="Set GOOGLE_DRIVE_API_KEY"):
        make_drive(SimpleNamespace(access="public"), True)


def test_resource_key_is_preserved_and_invalid_header_input_rejected():
    parsed = folder_id("https://drive.google.com/drive/folders/root?resourcekey=abc_123")
    assert parsed == "root"
    assert parsed.resource_key == "abc_123"
    with pytest.raises(argparse.ArgumentTypeError):
        folder_id("https://drive.google.com/drive/folders/root?resourcekey=abc%0d%0aHeader")
