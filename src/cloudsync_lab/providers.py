"""Select the acquisition provider for a validated Google URL."""

from pathlib import Path

from .drive import Drive
from .urls import DriveSource, parse_source
from .web import WebExport


def provider_for_source(
    source: DriveSource | str,
    *,
    api_key: str | None = None,
    token: Path | None = None,
    http2: bool = True,
    rate: float = 5,
) -> Drive | WebExport:
    source = parse_source(source) if isinstance(source, str) else source
    if source.web_path:
        return WebExport(source, http2=http2, rate=rate)
    return Drive(token, api_key=api_key, http2=http2, rate=rate, source=source)
