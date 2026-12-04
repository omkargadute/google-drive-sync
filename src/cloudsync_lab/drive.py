from __future__ import annotations

import asyncio
import random
import time
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import httpx
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from .core import RemoteFile
from .formats import APP_MIMES, DEFAULT_EXPORTS, export_mime
from .urls import DriveSource, parse_source

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
BASE = "https://www.googleapis.com/drive/v3"
FOLDER = "application/vnd.google-apps.folder"
EXPORTS = DEFAULT_EXPORTS
FIELDS = "id,name,mimeType,size,md5Checksum,version,resourceKey,capabilities(canDownload)"


def authenticate(credentials: Path, token: Path):
    flow = InstalledAppFlow.from_client_secrets_file(str(credentials), SCOPES)
    creds = flow.run_local_server(port=0)
    token.parent.mkdir(parents=True, exist_ok=True)
    token.write_text(creds.to_json(), encoding="utf-8")


class Drive:
    def __init__(
        self,
        token: Path | None = None,
        http2: bool = True,
        rate: float = 5,
        *,
        api_key: str | None = None,
        source: DriveSource | None = None,
    ):
        if rate <= 0:
            raise ValueError("Request rate must be positive")
        if not api_key and token is None:
            raise ValueError("Provide an API key for public access or an OAuth token path")
        if api_key and token is not None:
            raise ValueError("Select either API-key access or OAuth, not both")
        self.api_key = api_key
        self.source = source
        self.source_info: dict = {}
        self.notes: list[str] = []
        self.resource_keys: dict[str, str] = {}
        self.creds = (
            Credentials.from_authorized_user_file(str(token), SCOPES) if not api_key else None
        )
        self.token = token
        self.client = httpx.AsyncClient(http2=http2, timeout=httpx.Timeout(60, connect=15))
        self.rate = rate
        self.gate = asyncio.Lock()
        self.auth_gate = asyncio.Lock()
        self.last_start = 0.0
        self.requests = 0
        self.retries = 0
        self.throttles = 0
        self.rate_wait = 0.0
        self.latencies: list[float] = []
        self.protocols: Counter = Counter()
        self.statuses: Counter = Counter()
        self.unsupported: list[dict] = []
        self.namespace = ""

    async def __aenter__(self):
        try:
            if self.api_key:
                self.namespace = "google-drive:public"
                return self
            about = await self.json("about", {"fields": "user(permissionId)"})
            self.namespace = "google-drive:" + about["user"]["permissionId"]
            return self
        except BaseException:
            await self.client.aclose()
            raise

    async def __aexit__(self, *_):
        await self.client.aclose()

    async def headers(self):
        if self.api_key:
            return {"X-Goog-Api-Key": self.api_key}
        async with self.auth_gate:
            if not self.creds.valid:
                await asyncio.to_thread(self.creds.refresh, Request())
                self.token.write_text(self.creds.to_json(), encoding="utf-8")
            return {"Authorization": f"Bearer {self.creds.token}"}

    async def request(self, path, params):
        for attempt in range(5):
            headers = await self.headers()
            # Send keys only for resources referenced by this request.
            referenced = [
                file_id
                for file_id in self.resource_keys
                if path.split("/")[1:2] == [file_id]
                or f"'{file_id}' in parents" in params.get("q", "")
            ]
            if referenced:
                headers["X-Goog-Drive-Resource-Keys"] = ",".join(
                    f"{file_id}/{self.resource_keys[file_id]}" for file_id in referenced
                )
            async with self.gate:
                wait = max(0, self.last_start + 1 / self.rate - time.monotonic())
                self.rate_wait += wait
                await asyncio.sleep(wait)
                self.last_start = time.monotonic()
            self.requests += 1
            started = time.perf_counter()
            response = None
            try:
                request = self.client.build_request(
                    "GET", f"{BASE}/{path}", params=params, headers=headers
                )
                response = await self.client.send(request, stream=True)
                self.latencies.append(time.perf_counter() - started)
                self.protocols[response.http_version] += 1
                self.statuses[str(response.status_code)] += 1
                retryable = response.status_code in {429, 500, 502, 503, 504}
                if response.status_code == 403:
                    await response.aread()
                    try:
                        reasons = {
                            e.get("reason") for e in response.json()["error"].get("errors", [])
                        }
                        retryable = bool(reasons & {"rateLimitExceeded", "userRateLimitExceeded"})
                    except (ValueError, KeyError, TypeError):
                        pass
                if retryable:
                    if response.status_code in {429, 403}:
                        self.throttles += 1
                    retry_after = response.headers.get("Retry-After", "0")
                    await response.aclose()
                    if attempt == 4:
                        raise RuntimeError("Provider retry budget exhausted")
                    try:
                        delay = float(retry_after)
                    except ValueError:
                        from email.utils import parsedate_to_datetime

                        try:
                            delay = max(
                                0, parsedate_to_datetime(retry_after).timestamp() - time.time()
                            )
                        except (ValueError, TypeError):
                            delay = 0
                    self.retries += 1
                    await asyncio.sleep(max(delay, 2**attempt + random.random()))
                    continue
                response.raise_for_status()
                return response
            except httpx.TransportError:
                if response:
                    await response.aclose()
                if attempt == 4:
                    raise
                self.retries += 1
                await asyncio.sleep(2**attempt + random.random())
            except BaseException:
                if response:
                    await response.aclose()
                raise
        raise RuntimeError("Unreachable retry state")

    async def json(self, path, params):
        response = await self.request(path, params)
        try:
            await response.aread()
            return response.json()
        finally:
            await response.aclose()

    def normalize(self, data, representation=None):
        self.remember_resource_key(data)
        mime = data["mimeType"]
        representation = representation or export_mime(mime)
        return RemoteFile(
            data["id"],
            data["name"],
            data.get("version", ""),
            representation,
            int(data["size"]) if "size" in data and representation == "original" else None,
            data.get("md5Checksum") if representation == "original" else None,
        )

    async def discover(self, root):
        source = self.source if self.source and self.source.file_id == root else parse_source(root)
        root = source.file_id
        if source.resource_key:
            self.resource_keys[root] = source.resource_key
        self.notes = list(source.notes)
        root_data = await self.json(
            f"files/{quote(root, safe='')}",
            {"fields": FIELDS, "supportsAllDrives": "true"},
        )
        self.remember_resource_key(root_data)
        mime = root_data["mimeType"]
        is_folder = mime == FOLDER
        if source.kind == "folder" and not is_folder:
            raise ValueError("Folder URL points to a non-folder resource")
        if source.kind == "file" and is_folder:
            raise ValueError("File URL points to a folder; use its folder sharing URL")
        if source.app and APP_MIMES[source.app] != mime:
            raise ValueError("Editor URL does not match the resource's actual document type")
        self.source_info = {
            "id": root,
            "kind": "folder" if is_folder else "file",
            "mime_type": mime,
        }
        if not is_folder:
            if self.unavailable(root_data):
                raise ValueError("Source type is unsupported or downloading is not permitted")
            representation = export_mime(mime, source.export_format)
            self.source_info["representation"] = representation
            if representation in {"text/csv", "text/tab-separated-values"}:
                self.notes.append(
                    "CSV/TSV export contains only the first sheet, not the entire workbook."
                )
            yield self.normalize(root_data, representation)
            return
        folders = [root]
        seen = set()
        while folders:
            folder = folders.pop()
            if folder in seen:
                continue
            seen.add(folder)
            escaped = folder.replace("\\", "\\\\").replace("'", "\\'")
            page = None
            while True:
                params = {
                    "q": f"'{escaped}' in parents and trashed=false",
                    "fields": f"nextPageToken,files({FIELDS})",
                    "pageSize": 1000,
                    "supportsAllDrives": "true",
                    "includeItemsFromAllDrives": "true",
                }
                if page:
                    params["pageToken"] = page
                data = await self.json("files", params)
                for item in data.get("files", []):
                    self.remember_resource_key(item)
                    mime = item["mimeType"]
                    if mime == FOLDER:
                        folders.append(item["id"])
                    elif self.unavailable(item):
                        self.unsupported.append(
                            {"id": item["id"], "reason": "unsupported type or download denied"}
                        )
                    else:
                        yield self.normalize(item)
                page = data.get("nextPageToken")
                if not page:
                    break

    async def current(self, item):
        return self.normalize(
            await self.json(
                f"files/{quote(item.id, safe='')}", {"fields": FIELDS, "supportsAllDrives": "true"}
            ),
            representation=item.representation,
        )

    async def chunks(self, item):
        path = f"files/{quote(item.id, safe='')}"
        params = {"alt": "media", "supportsAllDrives": "true"}
        if item.representation != "original":
            path += "/export"
            params = {"mimeType": item.representation}
        response = await self.request(path, params)
        try:
            async for chunk in response.aiter_bytes(256 * 1024):
                yield chunk
        finally:
            await response.aclose()

    def metrics(self):
        ordered = sorted(self.latencies)
        return {
            "access_mode": "public" if self.api_key else "oauth",
            "source": self.source_info,
            "notes": self.notes,
            "requests": self.requests,
            "retries": self.retries,
            "throttles": self.throttles,
            "rate_wait_seconds": self.rate_wait,
            "http_versions": dict(self.protocols),
            "statuses": dict(self.statuses),
            "request_headers_p50_seconds": ordered[len(ordered) // 2] if ordered else 0,
            "request_headers_p95_seconds": ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]
            if ordered
            else 0,
            "unsupported": self.unsupported,
        }

    def remember_resource_key(self, data):
        if data.get("resourceKey"):
            self.resource_keys[data["id"]] = data["resourceKey"]

    def unavailable(self, data):
        mime = data["mimeType"]
        return (
            mime.startswith("application/vnd.google-apps.") and mime not in EXPORTS
        ) or not data.get("capabilities", {}).get("canDownload", bool(self.api_key))
