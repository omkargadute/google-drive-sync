import argparse
import asyncio
import json
import os
import random
import statistics
from pathlib import Path

import httpx

from .core import sync
from .demo import Demo
from .drive import authenticate
from .providers import provider_for_source
from .urls import DriveSource, parse_source


class FolderID(str):
    resource_key: str | None = None


def folder_id(value: str) -> str:
    """Compatibility helper for callers explicitly expecting folders."""
    try:
        source = parse_source(value)
        if source.kind == "file":
            raise ValueError("Use a Google Drive folder URL or folder ID")
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None
    result = FolderID(source.file_id)
    result.resource_key = source.resource_key
    return result


def source_argument(value):
    try:
        return parse_source(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def readable_error(exc):
    if isinstance(exc, ExceptionGroup):
        messages = [readable_error(child) for child in exc.exceptions]
        return "; ".join(messages) if all(messages) else None
    if isinstance(exc, ValueError):
        return str(exc)
    if isinstance(exc, httpx.HTTPStatusError):
        return (
            f"Google Drive returned HTTP {exc.response.status_code}. "
            "Check source access, download permissions, and API-key configuration."
        )
    return None


def make_drive(args, http2):
    if isinstance(getattr(args, "folder", None), DriveSource) and args.folder.web_path:
        return provider_for_source(args.folder, http2=http2, rate=args.rate)
    if args.access == "public":
        key = os.environ.get("GOOGLE_DRIVE_API_KEY", "").strip()
        if not key:
            raise ValueError(
                "Set GOOGLE_DRIVE_API_KEY in this terminal before using --access public"
            )
        provider = provider_for_source(args.folder, api_key=key, http2=http2, rate=args.rate)
    else:
        provider = provider_for_source(args.folder, token=args.token, http2=http2, rate=args.rate)
    resource_key = getattr(args.folder, "resource_key", None)
    if resource_key:
        provider.resource_keys[str(args.folder)] = resource_key
    if isinstance(args.folder, DriveSource):
        provider.source = args.folder
    return provider


async def run(args):
    if args.command == "demo":
        result = await sync(Demo(), "root", args.cache, args.concurrency)
    elif args.command == "sync":
        async with make_drive(args, args.http2) as provider:
            result = await sync(provider, str(args.folder), args.cache, args.concurrency)
            result["transport"] = provider.metrics()
    else:
        if args.repeats < 1:
            raise ValueError("Repeats must be positive")
        trials = [
            (h2, n, repeat)
            for h2 in (False, True)
            for n in (1, 5, 10)
            for repeat in range(args.repeats)
        ]
        random.Random(42).shuffle(trials)
        if any((args.cache / f"h2-{h2}-n-{n}-r-{repeat}").exists() for h2, n, repeat in trials):
            raise ValueError(
                "Benchmark trial cache already exists; choose a fresh --cache directory"
            )
        rows = []
        for h2, n, repeat in trials:
            # Separate caches prevent earlier trials from turning cold runs into warm ones.
            cache = args.cache / f"h2-{h2}-n-{n}-r-{repeat}"
            if cache.exists():
                raise ValueError("Benchmark cache already exists; choose a fresh --cache directory")
            async with make_drive(args, h2) as provider:
                cold = await sync(provider, str(args.folder), cache, n)
                cold["transport"] = provider.metrics()
            async with make_drive(args, h2) as provider:
                warm = await sync(provider, str(args.folder), cache, n)
                warm["transport"] = provider.metrics()
            rows.append(
                {
                    "http2_enabled": h2,
                    "concurrency": n,
                    "repeat": repeat,
                    "cold": cold,
                    "warm": warm,
                }
            )
            print(f"Completed HTTP/2={h2}, concurrency={n}, repeat={repeat + 1}", flush=True)
            args.output.write_text(json.dumps({"trials": rows}, indent=2), encoding="utf-8")
        summaries = []
        for h2 in (False, True):
            for n in (1, 5, 10):
                values = [
                    r["cold"]["elapsed_seconds"]
                    for r in rows
                    if r["http2_enabled"] == h2 and r["concurrency"] == n
                ]
                summaries.append(
                    {
                        "http2_enabled": h2,
                        "concurrency": n,
                        "median_seconds": statistics.median(values),
                        "min_seconds": min(values),
                        "max_seconds": max(values),
                    }
                )
        result = {
            "trials": rows,
            "summaries": summaries,
            "notes": "Local caches isolated; remote/network caches uncontrolled. Rate limit shared across operation types. Failed or changing datasets invalidate speed comparisons.",
        }
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Report saved to {args.output}")
    if result.get("failures") or any(
        row[phase]["failures"] for row in result.get("trials", []) for phase in ("cold", "warm")
    ):
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Read-only Drive synchronization experiment")
    sub = parser.add_subparsers(dest="command", required=True)
    auth = sub.add_parser("auth")
    auth.add_argument("--credentials", type=Path, default=Path(".secrets/credentials.json"))
    auth.add_argument("--token", type=Path, default=Path(".secrets/token.json"))
    for name in ("demo", "sync", "benchmark"):
        cmd = sub.add_parser(name)
        cmd.add_argument(
            "--cache",
            type=Path,
            default=Path("cache" if name != "benchmark" else "benchmark-cache"),
        )
        cmd.add_argument("--output", type=Path, default=Path(f"{name}-report.json"))
        if name != "demo":
            cmd.add_argument(
                "--folder",
                "--url",
                dest="folder",
                type=source_argument,
                required=True,
                help="Drive file/folder, Docs/Sheets/Slides/Drawings, download/export URL, or raw ID",
            )
            cmd.add_argument("--token", type=Path, default=Path(".secrets/token.json"))
            cmd.add_argument(
                "--access",
                choices=("public", "oauth"),
                default="oauth",
                help="public uses GOOGLE_DRIVE_API_KEY; oauth uses --token (default)",
            )
            cmd.add_argument(
                "--rate",
                type=float,
                default=5,
                help="Experimental request starts/sec, not a Google quota",
            )
        if name == "benchmark":
            cmd.add_argument("--repeats", type=int, default=3)
        else:
            cmd.add_argument("--concurrency", type=int, default=5)
        if name == "sync":
            cmd.add_argument("--http2", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()
    if args.command == "auth":
        authenticate(args.credentials, args.token)
    else:
        try:
            asyncio.run(run(args))
        except (ValueError, httpx.HTTPStatusError, ExceptionGroup) as exc:
            message = readable_error(exc)
            if message is None:
                raise
            parser.exit(1, f"Error: {message}\n")


if __name__ == "__main__":
    main()
