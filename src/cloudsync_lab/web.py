"""Anonymous published-content and selected-Sheets acquisition.

These endpoints are not Drive API resources. No API key, OAuth header or saved
browser session is ever loaded by this provider.
"""

import asyncio
import hashlib
import json
import random
import re
import time
from collections import Counter
from dataclasses import replace
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

import httpx

from .core import RemoteFile
from .errors import SourceAccessError
from .urls import DriveSource

MIMES = {
    "html": "text/html",
    "csv": "text/csv",
    "tsv": "text/tab-separated-values",
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
}


def allowed_web_url(value):
    try:
        url = urlsplit(str(value))
        return (
            url.scheme == "https"
            and not url.username
            and not url.password
            and url.port is None
            and (
                url.hostname == "docs.google.com"
                or (url.hostname or "").endswith(".googleusercontent.com")
            )
        )
    except ValueError:
        return False


def validate_payload(fmt, content_type, prefix):
    mime = content_type.partition(";")[0].strip().lower()
    lowered = prefix.lstrip(b"\xef\xbb\xbf \r\n\t").lower()
    html = mime in {"text/html", "application/xhtml+xml"} or lowered.startswith(
        (b"<!doctype html", b"<html")
    )
    if fmt != "html" and html:
        raise SourceAccessError(
            "Google returned an HTML access/error page instead of the requested export"
        )
    if fmt == "pdf" and b"%PDF-" not in prefix[:1024]:
        raise SourceAccessError("Google did not return a valid PDF export")
    if fmt in {"xlsx", "ods"} and not prefix.startswith(b"PK\x03\x04"):
        raise SourceAccessError("Google did not return the requested spreadsheet container")
    if fmt == "html":
        if not html:
            raise SourceAccessError("Google did not return a published HTML representation")
        title = re.search(rb"<title[^>]*>(.*?)</title>", lowered, re.DOTALL)
        title_text = title[1].strip() if title else b""
        if (
            title_text.startswith((b"sign in", b"page not found", b"access denied"))
            or b"sorry, unable to open the file at this time" in lowered
            or b"the file you have requested does not exist" in lowered
            or b'id="identifierid"' in lowered
        ):
            raise SourceAccessError("Publication is unavailable or requires sign-in")
    if fmt in {"csv", "tsv"} and mime not in {
        "text/csv",
        "application/csv",
        "text/tab-separated-values",
        "text/plain",
        "application/octet-stream",
    }:
        raise SourceAccessError("Google did not return a CSV/TSV export")


class WebExport:
    namespace = "google-web:anonymous"

    def __init__(self, source: DriveSource, http2=True, rate=5):
        if source.kind not in {"published", "web-sheet"} or not source.web_path:
            raise ValueError("WebExport requires a parsed publication or selected-sheet URL")
        if source.export_format not in MIMES:
            raise ValueError("Unsupported public web export format")
        if rate <= 0:
            raise ValueError("Request rate must be positive")
        self.source = source
        self.client = httpx.AsyncClient(
            http2=http2, timeout=httpx.Timeout(60, connect=15), follow_redirects=False
        )
        self.rate = rate
        self.gate = asyncio.Lock()
        self.last_start = 0.0
        self.requests = self.retries = self.throttles = 0
        self.rate_wait = 0.0
        self.protocols = Counter()
        self.statuses = Counter()
        self.latencies = []
        self.notes = list(source.notes)
        self.source_info = {
            "id": source.file_id,
            "kind": source.kind,
            "app": source.app,
            "output_format": source.export_format,
            "options": {k: v for k, v in source.web_params if k != "resourcekey"},
        }

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.client.aclose()

    async def discover(self, root):
        if str(root) != self.source.file_id:
            raise ValueError("Source ID does not match the configured web export")
        fmt = self.source.export_format
        # Include every semantic option. Tracking parameters never enter this key.
        # Resource keys grant access and must not define the stored representation.
        options = [(k, v) for k, v in self.source.web_params if k != "resourcekey"]
        selection = hashlib.sha256(json.dumps([self.source.web_path, options]).encode()).hexdigest()
        representation = f"{MIMES[fmt]};selection={selection}"
        yield RemoteFile(
            f"{self.source.kind}:{self.source.app}:{self.source.file_id}",
            f"{self.source.app}-{self.source.file_id}.{fmt}",
            "",
            representation,
        )

    async def current(self, item):
        # There is no trustworthy revision marker for the publication/web export.
        # Returning an empty version deliberately prevents unchanged-file shortcuts.
        return replace(item, version="")

    async def request(self):
        initial = self.client.build_request(
            "GET",
            "https://docs.google.com" + self.source.web_path,
            params=dict(self.source.web_params),
        ).url
        url = initial
        redirects = 0
        attempt = 0
        while True:
            if not allowed_web_url(url):
                raise SourceAccessError(
                    "Export redirected to sign-in or an unsupported host; no credentials were sent"
                )
            async with self.gate:
                wait = max(0, self.last_start + 1 / self.rate - time.monotonic())
                self.rate_wait += wait
                await asyncio.sleep(wait)
                self.last_start = time.monotonic()
            response = None
            self.requests += 1
            started = time.perf_counter()
            try:
                response = await self.client.send(
                    self.client.build_request("GET", url), stream=True
                )
                self.latencies.append(time.perf_counter() - started)
                self.protocols[response.http_version] += 1
                self.statuses[str(response.status_code)] += 1
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("Location")
                    await response.aclose()
                    redirects += 1
                    if not location or redirects > 5:
                        raise SourceAccessError(
                            "Export redirect limit exceeded or redirect location is missing"
                        )
                    url = httpx.URL(urljoin(str(url), location))
                    continue
                if response.status_code in {429, 500, 502, 503, 504}:
                    self.throttles += response.status_code == 429
                    retry_after = response.headers.get("Retry-After", "0")
                    await response.aclose()
                    if attempt == 4:
                        raise SourceAccessError("Public export retry budget exhausted")
                    try:
                        delay = float(retry_after)
                    except ValueError:
                        try:
                            delay = max(
                                0, parsedate_to_datetime(retry_after).timestamp() - time.time()
                            )
                        except (ValueError, TypeError):
                            delay = 0
                    self.retries += 1
                    await asyncio.sleep(max(delay, 2**attempt + random.random()))
                    attempt += 1
                    continue
                if response.is_error:
                    raise SourceAccessError(
                        f"Public export returned HTTP {response.status_code}; check publication/sharing and download permissions"
                    )
                return response
            except httpx.TransportError:
                if response:
                    await response.aclose()
                if attempt == 4:
                    raise SourceAccessError(
                        "Public export connection failed after bounded retries"
                    ) from None
                self.retries += 1
                await asyncio.sleep(2**attempt + random.random())
                attempt += 1
            except BaseException:
                if response:
                    await response.aclose()
                raise

    async def chunks(self, item):
        response = await self.request()
        try:
            iterator = response.aiter_bytes(64 * 1024)
            first = await anext(iterator, b"")
            validate_payload(
                self.source.export_format, response.headers.get("Content-Type", ""), first
            )
            if first:
                yield first
            async for chunk in iterator:
                yield chunk
        finally:
            await response.aclose()

    def metrics(self):
        ordered = sorted(self.latencies)
        return {
            "access_mode": "anonymous-web",
            "source": self.source_info,
            "notes": self.notes,
            "requests": self.requests,
            "retries": self.retries,
            "throttles": self.throttles,
            "rate_wait_seconds": self.rate_wait,
            "http_versions": dict(self.protocols),
            "statuses": dict(self.statuses),
            "unsupported": [],
            "request_headers_p50_seconds": ordered[len(ordered) // 2] if ordered else 0,
            "request_headers_p95_seconds": ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]
            if ordered
            else 0,
        }
