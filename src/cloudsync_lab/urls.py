"""Normalize supported Google links without fetching arbitrary input URLs."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

ID_PATTERN = r"[A-Za-z0-9_-]+"
TRACKING = {"usp", "authuser", "ouid", "rtpof", "sd", "pli", "hl"}


@dataclass(frozen=True)
class DriveSource:
    file_id: str
    kind: str = "unknown"
    resource_key: str | None = None
    export_format: str | None = None
    app: str | None = None
    notes: tuple[str, ...] = ()
    web_path: str | None = None
    web_params: tuple[tuple[str, str], ...] = ()

    def __str__(self) -> str:
        return self.file_id


def parse_source(value: str) -> DriveSource:
    value = value.strip()
    if not value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("Provide a Drive file/folder URL or ID without control characters")
    if re.fullmatch(ID_PATTERN, value):
        return DriveSource(value)
    url = urlsplit(value)
    if url.scheme != "https" or url.netloc not in {
        "drive.google.com",
        "docs.google.com",
        "drive.usercontent.google.com",
    }:
        raise ValueError("Use an HTTPS Google Drive or Google Docs URL")
    query = parse_qs(url.query, keep_blank_values=True)
    for key in ("id", "resourcekey", "format", "exportFormat"):
        if key in query and (len(query[key]) != 1 or not query[key][0]):
            raise ValueError(f"URL must contain exactly one nonempty {key} value")
    resource_key = query.get("resourcekey", [None])[0]
    if resource_key is not None and not re.fullmatch(ID_PATTERN, resource_key):
        raise ValueError("Invalid Drive resource key")
    path = url.path.rstrip("/")
    if url.netloc == "docs.google.com":
        published = re.fullmatch(
            rf"/(document|spreadsheets|presentation)/(?:u/\d+/)?d/(e/)?({ID_PATTERN})/(pub|pubhtml|embed)",
            path,
        )
        if published:
            return published_source(published, query, resource_key, url.fragment)
    kind, app, file_id, path_format = "unknown", None, None, None
    is_export = False
    if url.netloc == "drive.google.com":
        folder = re.fullmatch(rf"/drive/(?:u/\d+/)?folders/({ID_PATTERN})", path)
        file = re.fullmatch(rf"/file/(?:u/\d+/)?d/({ID_PATTERN})(?:/(?:view|preview|edit))?", path)
        if folder:
            kind, file_id = "folder", folder[1]
        elif file:
            kind, file_id = "file", file[1]
        elif path in {"/open", "/uc"}:
            file_id = query.get("id", [None])[0]
        else:
            raise ValueError(
                "Unsupported Drive URL; provide a file or folder link, not a navigation/search page"
            )
    elif url.netloc == "drive.usercontent.google.com":
        if path != "/download":
            raise ValueError("Unsupported Drive download URL")
        kind, file_id = "file", query.get("id", [None])[0]
    else:
        if path.startswith("/forms"):
            raise ValueError("Google Forms are not supported for file acquisition")
        if re.search(r"/d/e/", path) or path.endswith(("/pub", "/pubhtml", "/embed")):
            raise ValueError(
                "Published-to-web links are not supported yet; use the original sharing URL"
            )
        match = re.fullmatch(
            rf"/(document|spreadsheets|presentation|drawings)/(?:u/\d+/)?d/({ID_PATTERN})"
            rf"(?:/(edit|view|preview|present|export)(?:/([a-z0-9]+))?)?",
            path,
        )
        if not match:
            raise ValueError("Unsupported Google Docs editor URL")
        app, file_id, action, path_format = match.groups()
        kind = "file"
        is_export = action == "export"
        if path_format and not is_export:
            raise ValueError("Unsupported editor URL suffix")
    if not file_id or not re.fullmatch(ID_PATTERN, file_id):
        raise ValueError("URL is missing a valid Drive file/folder ID")
    if "id" in query and query["id"][0] != file_id:
        raise ValueError("Conflicting resource IDs in URL")
    formats = [query[key][0].lower() for key in ("format", "exportFormat") if key in query]
    if path_format:
        formats.append(path_format)
    if formats and not is_export:
        raise ValueError("Export format parameters require an editor export URL")
    if len(set(formats)) > 1:
        raise ValueError("Conflicting export formats in URL")
    export_format = formats[0] if formats else None
    if is_export:
        if not export_format:
            raise ValueError("Export URL must specify a format")
        selection = set(query) & SHEET_OPTIONS
        if app == "spreadsheets" and selection:
            return selected_sheet_source(file_id, resource_key, export_format, query, url.fragment)
        # The Drive export API accepts only mimeType. Never silently drop selections
        # such as gid, range, page size or print settings from a web export URL.
        unsupported = set(query) - TRACKING - {"resourcekey", "id", "format", "exportFormat"}
        if unsupported or url.fragment:
            raise ValueError(
                "Selected-sheet/range/print export options are not supported; use a basic export URL"
            )
    notes = ()
    if not is_export and (url.fragment or set(query) & {"gid", "range", "tab"}):
        notes = ("Editor selections are navigation only; acquisition uses the entire resource.",)
    return DriveSource(file_id, kind, resource_key, export_format, app, notes)


SHEET_OPTIONS = {
    "gid",
    "range",
    "r1",
    "r2",
    "c1",
    "c2",
    "size",
    "portrait",
    "fitw",
    "gridlines",
    "printtitle",
    "sheetnames",
    "pagenum",
    "fzr",
    "attachment",
    "top_margin",
    "bottom_margin",
    "left_margin",
    "right_margin",
    "scale",
}
BOOLEAN_OPTIONS = {
    "portrait",
    "fitw",
    "gridlines",
    "printtitle",
    "sheetnames",
    "fzr",
    "attachment",
    "single",
    "widget",
    "headers",
    "embedded",
    "start",
    "loop",
    "rm",
}


def single_values(query):
    for values in query.values():
        if len(values) != 1 or not values[0]:
            raise ValueError("Export parameters must have one nonempty value each")
    return {key: values[0] for key, values in query.items()}


def validate_options(options):
    for key, value in options.items():
        if key in BOOLEAN_OPTIONS and value not in {"true", "false"}:
            raise ValueError(f"{key} must be true or false")
        if key in {"gid", "r1", "r2", "c1", "c2", "delayms"} and not re.fullmatch(
            r"\d{1,10}", value
        ):
            raise ValueError(f"{key} must be a nonnegative integer")
        if key.endswith("_margin") and not re.fullmatch(r"\d{1,2}(?:\.\d{1,3})?", value):
            raise ValueError("Margins must be nonnegative numbers in inches")
        if key == "size" and value not in {
            "0",
            "1",
            "2",
            "3",
            "4",
            "5",
            "6",
            "7",
            "8",
            "9",
            "10",
            "letter",
            "legal",
            "tabloid",
            "A3",
            "A4",
            "A5",
            "B4",
            "B5",
        }:
            raise ValueError("Unsupported PDF paper size")
        if key == "scale" and value not in {"1", "2", "3", "4"}:
            raise ValueError("PDF scale must be 1, 2, 3 or 4")
        if key == "pagenum" and value not in {"UNDEFINED", "LEFT", "CENTER", "RIGHT"}:
            raise ValueError("Unsupported PDF page-number position")


def column_number(letters):
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - ord("A") + 1
    return number


def cell_range(value):
    match = re.fullmatch(
        r"\$?([A-Za-z]{1,3})\$?([1-9]\d{0,6})(?::\$?([A-Za-z]{1,3})\$?([1-9]\d{0,6}))?", value
    )
    if not match:
        raise ValueError(
            "Use a bounded A1 range such as A1:D20; sheet-qualified/open-ended ranges are not supported"
        )
    c1, r1 = column_number(match[1].upper()), int(match[2])
    c2, r2 = column_number((match[3] or match[1]).upper()), int(match[4] or match[2])
    if c2 < c1 or r2 < r1 or c2 > 18278:
        raise ValueError("Range ends must follow range starts and columns must not exceed ZZZ")
    return f"{match[1].upper()}{r1}:{(match[3] or match[1]).upper()}{r2}", {
        "r1": str(r1 - 1),
        "c1": str(c1 - 1),
        "r2": str(r2),
        "c2": str(c2),
    }


def selected_sheet_source(file_id, resource_key, fmt, query, fragment):
    values = single_values(query)
    allowed = TRACKING | SHEET_OPTIONS | {"resourcekey", "id", "format", "exportFormat"}
    if set(values) - allowed or fragment:
        raise ValueError(
            "Unsupported selected-sheet export option; use query parameters, not fragments"
        )
    if fmt not in {"csv", "pdf"}:
        raise ValueError(
            "Selected-sheet exports support CSV or PDF; XLSX/other formats cannot be guaranteed to honor a selection"
        )
    options = {key: value for key, value in values.items() if key in SHEET_OPTIONS}
    if "gid" not in options:
        raise ValueError("Selected-sheet/range/print export options require an explicit gid")
    validate_options(options)
    bounds = {"r1", "c1", "r2", "c2"}
    if "range" in options and bounds & options.keys():
        raise ValueError("Use either an A1 range or row/column bounds, not both")
    if bounds & options.keys():
        if not bounds <= options.keys():
            raise ValueError("Supply all four bounds: r1, c1, r2, c2")
        if int(options["r2"]) <= int(options["r1"]) or int(options["c2"]) <= int(options["c1"]):
            raise ValueError("Range bounds must have exclusive ends greater than starts")
    notes = (
        "Public Sheets web export; no API key or OAuth is sent. No remote revision marker is available; re-download each run.",
    )
    # Keep CSV on the literal web export endpoint. Unlike gviz, this avoids query
    # type inference/header transformations of the exported cell values.
    if fmt == "csv":
        if set(options) - {"gid", "range"}:
            raise ValueError(
                "CSV exports support gid and an optional bounded A1 range, not PDF print options"
            )
        if "range" in options:
            options["range"], _ = cell_range(options["range"])
    elif "range" in options:
        _, coordinates = cell_range(options.pop("range"))
        options.update(coordinates)
    if resource_key:
        options["resourcekey"] = resource_key
    options["format"] = fmt
    return DriveSource(
        file_id,
        "web-sheet",
        resource_key,
        fmt,
        "spreadsheets",
        notes,
        f"/spreadsheets/d/{file_id}/export",
        tuple(sorted(options.items())),
    )


def published_source(match, query, resource_key, fragment):
    app, publication_prefix, file_id, action = match.groups()
    values = single_values(query)
    if "id" in values and values["id"] != file_id:
        raise ValueError("Conflicting resource IDs in URL")
    if fragment:
        raise ValueError("Published selections must use supported query parameters, not fragments")
    if app == "document":
        if action != "pub":
            raise ValueError("Published Docs require a /pub URL")
        allowed = {"embedded"}
        fmt = "html"
    elif app == "presentation":
        if action not in {"pub", "embed"}:
            raise ValueError("Published Slides require a /pub or /embed URL")
        allowed = {"start", "loop", "delayms", "rm"}
        fmt = "html"
    else:
        if action not in {"pub", "pubhtml"}:
            raise ValueError("Published Sheets require a /pub or /pubhtml URL")
        allowed = {"output", "gid", "single", "widget", "headers"}
        fmt = values.get("output", "html")
        if fmt not in {"html", "csv", "tsv", "pdf", "xlsx", "ods"}:
            raise ValueError("Published Sheets output must be html, csv, tsv, pdf, xlsx or ods")
        if action == "pubhtml" and fmt != "html":
            raise ValueError("Use /pub?output=... for published file exports")
        if fmt in {"csv", "tsv"} and "gid" not in values:
            raise ValueError("Published CSV/TSV requires an explicit gid to identify the sheet")
        if fmt in {"xlsx", "ods"} and "gid" in values:
            raise ValueError(
                "Published XLSX/ODS exports cannot guarantee a selected sheet; omit gid or use CSV/PDF"
            )
        if values.get("single") == "true" and "gid" not in values:
            raise ValueError("single=true requires an explicit gid")
    if set(values) - TRACKING - allowed - {"resourcekey", "id"}:
        raise ValueError(
            "Unsupported published-content option; range exports require the original public Sheets export URL"
        )
    options = {key: value for key, value in values.items() if key in allowed}
    validate_options(options)
    if resource_key:
        options["resourcekey"] = resource_key
    path = f"/{app}/d/{publication_prefix or ''}{file_id}/{action}"
    notes = (
        "Published representation, not the original Drive file. No API key or OAuth is sent.",
        "No remote revision marker is available; re-download each run. HTML may depend on external assets and publication updates can lag.",
    )
    return DriveSource(
        file_id, "published", resource_key, fmt, app, notes, path, tuple(sorted(options.items()))
    )
