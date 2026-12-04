import sqlite3
from types import SimpleNamespace

import httpx
import pytest

from cloudsync_lab.cli import make_drive
from cloudsync_lab.core import sync
from cloudsync_lab.errors import SourceAccessError
from cloudsync_lab.providers import provider_for_source
from cloudsync_lab.urls import parse_source
from cloudsync_lab.web import WebExport, allowed_web_url, validate_payload


@pytest.mark.parametrize(
    "url,kind,fmt,expected",
    [
        ("https://docs.google.com/document/d/e/pubid/pub", "published", "html", {}),
        (
            "https://docs.google.com/document/d/legacy/pub?embedded=true",
            "published",
            "html",
            {"embedded": "true"},
        ),
        (
            "https://docs.google.com/spreadsheets/d/e/pubid/pubhtml?gid=0&single=true",
            "published",
            "html",
            {"gid": "0", "single": "true"},
        ),
        (
            "https://docs.google.com/spreadsheets/d/e/pubid/pub?output=csv&gid=12",
            "published",
            "csv",
            {"gid": "12", "output": "csv"},
        ),
        (
            "https://docs.google.com/presentation/d/e/pubid/embed?start=false&loop=true&delayms=3000",
            "published",
            "html",
            {"start": "false", "loop": "true", "delayms": "3000"},
        ),
        (
            "https://docs.google.com/spreadsheets/d/book/export?format=csv&gid=0&range=$A$1:B2",
            "web-sheet",
            "csv",
            {"format": "csv", "gid": "0", "range": "A1:B2"},
        ),
        (
            "https://docs.google.com/spreadsheets/d/book/export?format=pdf&gid=0&range=B2:D5&portrait=false",
            "web-sheet",
            "pdf",
            {
                "format": "pdf",
                "gid": "0",
                "r1": "1",
                "c1": "1",
                "r2": "5",
                "c2": "4",
                "portrait": "false",
            },
        ),
        (
            "https://docs.google.com/spreadsheets/d/book/export?format=pdf&gid=0&r1=0&c1=0&r2=5&c2=2",
            "web-sheet",
            "pdf",
            {"format": "pdf", "gid": "0", "r1": "0", "c1": "0", "r2": "5", "c2": "2"},
        ),
    ],
)
def test_stage_two_url_normalization(url, kind, fmt, expected):
    source = parse_source(url)
    assert source.kind == kind
    assert source.export_format == fmt
    assert dict(source.web_params) == expected
    assert source.web_path


@pytest.mark.parametrize(
    "suffix",
    [
        "format=csv&gid=0&range=B3:A1",
        "format=csv&gid=0&range=A:A",
        "format=csv&gid=0&range=Sheet1!A1:B2",
        "format=csv&gid=0&range=A0:B2",
        "format=csv&gid=0&range=A1:ZZZZ2",
        "format=pdf&range=A1:B2",
        "format=pdf&gid=0&range=A1:B2&r1=0&c1=0&r2=2&c2=2",
        "format=pdf&gid=0&r1=0&c1=0&r2=0&c2=2",
        "format=pdf&gid=0&r1=0",
        "format=xlsx&gid=0",
        "format=csv&gid=0&portrait=true",
        "format=pdf&gid=-1",
        "format=pdf&gid=0&gid=1",
        "format=pdf&gid=0&portrait=yes",
        "format=pdf&gid=0&scale=99",
        "format=pdf&gid=0&evil=https://example.com",
        "format=pdf&gid=0&left_margin=-1",
        "format=pdf&gid=0&range=",
    ],
)
def test_bad_selections_fail_before_requests(suffix):
    with pytest.raises(ValueError):
        parse_source("https://docs.google.com/spreadsheets/d/book/export?" + suffix)


@pytest.mark.parametrize(
    "url",
    [
        "https://docs.google.com/document/d/e/pubid/pub?format=pdf",
        "https://docs.google.com/spreadsheets/d/e/pubid/pub?output=csv",
        "https://docs.google.com/spreadsheets/d/e/pubid/pub?output=csv&gid=0&range=A1:B2",
        "https://docs.google.com/spreadsheets/d/e/pubid/pubhtml?output=pdf",
        "https://docs.google.com/presentation/d/e/pubid/embed?start=maybe",
        "https://docs.google.com/presentation/d/e/pubid/embed?delayms=-1",
        "https://docs.google.com/document/d/e/pubid/pub#gid=0",
    ],
)
def test_bad_publication_options_fail(url):
    with pytest.raises(ValueError):
        parse_source(url)


async def test_backend_factory_routes_without_loading_secrets():
    source = parse_source("https://docs.google.com/document/d/e/pubid/pub")
    async with provider_for_source(source) as provider:
        assert isinstance(provider, WebExport)
        assert provider.source == source


@pytest.mark.parametrize(
    "url",
    [
        "http://docs.google.com/test",
        "https://accounts.google.com/ServiceLogin",
        "https://docs.google.com.evil.example/test",
        "https://evil.example/test",
        "https://docs.google.com@127.0.0.1/test",
        "https://docs.google.com:8443/test",
        "https://127.0.0.1/test",
    ],
)
def test_redirect_allowlist(url):
    assert not allowed_web_url(url)


async def web_provider(url, handler):
    provider = WebExport(parse_source(url), rate=10000)
    await provider.client.aclose()
    provider.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return provider


async def test_publication_streams_without_any_credentials_and_redownloads(tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_DRIVE_API_KEY", "must-not-be-sent")
    source = parse_source("https://docs.google.com/document/d/e/pubid/pub")
    provider = make_drive(SimpleNamespace(folder=source, access="oauth", rate=10000), True)
    assert isinstance(provider, WebExport)  # no token file or API-key lookup
    await provider.client.aclose()
    bodies = [
        b"<html><title>Published Doc</title>one</html>",
        b"<html><title>Published Doc</title>two</html>",
    ]

    def handler(request):
        assert "authorization" not in request.headers
        assert "x-goog-api-key" not in request.headers
        assert request.url.host == "docs.google.com"
        return httpx.Response(200, content=bodies.pop(0), headers={"Content-Type": "text/html"})

    provider.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with provider:
        first = await sync(provider, source.file_id, tmp_path)
        second = await sync(provider, source.file_id, tmp_path)
        assert first["downloaded"] == second["downloaded"] == 1
        assert second["skipped"] == 0
        assert provider.metrics()["access_mode"] == "anonymous-web"
        assert provider.metrics()["notes"]
    assert first["decisions"][0]["path"] != second["decisions"][0]["path"]


async def test_selected_sheet_options_and_redirects_no_credentials(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        assert "authorization" not in request.headers and "x-goog-api-key" not in request.headers
        if request.url.host == "docs.google.com":
            assert request.url.params["gid"] == "17"
            assert request.url.params["range"] == "A1:B2"
            return httpx.Response(
                302, headers={"Location": "https://doc-export.googleusercontent.com/data"}
            )
        return httpx.Response(
            200,
            content=b"a,b\n1,2",
            headers={"Content-Type": "text/csv"},
            extensions={"http_version": b"HTTP/2"},
        )

    provider = await web_provider(
        "https://docs.google.com/spreadsheets/d/book/export?format=csv&gid=17&range=A1:B2", handler
    )
    async with provider:
        result = await sync(provider, "book", tmp_path)
    assert result["downloaded"] == 1 and not result["failures"]
    assert len(calls) == 2


@pytest.mark.parametrize(
    "location",
    [
        "https://accounts.google.com/ServiceLogin",
        "https://evil.example/data",
        "http://docs.google.com/data",
    ],
)
async def test_unsafe_redirect_is_not_followed_and_never_committed(tmp_path, location):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(302, headers={"Location": location})

    provider = await web_provider("https://docs.google.com/document/d/e/pubid/pub", handler)
    async with provider:
        result = await sync(provider, "pubid", tmp_path)
    assert len(calls) == 1
    assert result["downloaded"] == 0
    assert result["failures"][0]["reason"]
    with sqlite3.connect(tmp_path / "metadata.sqlite") as db:
        assert db.execute("SELECT count(*) FROM objects").fetchone()[0] == 0


@pytest.mark.parametrize(
    "fmt,ctype,payload",
    [
        ("csv", "text/html", b"<html>Sign in</html>"),
        ("pdf", "text/plain", b"not a PDF"),
        ("xlsx", "application/octet-stream", b"error"),
        ("html", "text/html", b"<html><title>Sign in - Google Accounts</title></html>"),
        ("html", "text/html", b"<html>The file you have requested does not exist</html>"),
    ],
)
def test_error_payloads_are_rejected(fmt, ctype, payload):
    with pytest.raises(SourceAccessError):
        validate_payload(fmt, ctype, payload)


async def test_selection_cache_identity_is_separate(tmp_path):
    def handler(request):
        return httpx.Response(200, content=b"a,b", headers={"Content-Type": "text/csv"})

    for gid in ("0", "1"):
        provider = await web_provider(
            f"https://docs.google.com/spreadsheets/d/book/export?format=csv&gid={gid}", handler
        )
        async with provider:
            result = await sync(provider, "book", tmp_path)
            assert result["downloaded"] == 1
    with sqlite3.connect(tmp_path / "metadata.sqlite") as db:
        assert db.execute("SELECT count(*) FROM objects").fetchone()[0] == 2


async def test_web_retries_are_bounded_and_reported(tmp_path, monkeypatch):
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"Retry-After": "0"})

    import asyncio

    original_sleep = asyncio.sleep

    async def no_sleep(_):
        await original_sleep(0)

    monkeypatch.setattr("cloudsync_lab.web.asyncio.sleep", no_sleep)
    provider = await web_provider("https://docs.google.com/document/d/e/pubid/pub", handler)
    async with provider:
        result = await sync(provider, "pubid", tmp_path)
    assert calls == 5
    assert provider.retries == 4
    assert result["downloaded"] == 0
    assert "retry budget" in result["failures"][0]["reason"]
