"""Basic whole-resource formats supported by the Drive export API."""

DOC = "application/vnd.google-apps.document"
SHEET = "application/vnd.google-apps.spreadsheet"
SLIDES = "application/vnd.google-apps.presentation"
DRAWING = "application/vnd.google-apps.drawing"

PDF = "application/pdf"
EXPORT_FORMATS = {
    DOC: {
        "pdf": PDF,
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "txt": "text/plain",
        "odt": "application/vnd.oasis.opendocument.text",
        "rtf": "application/rtf",
        "epub": "application/epub+zip",
        "md": "text/markdown",
        "html": "text/html",
        "zip": "application/zip",
    },
    SHEET: {
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "ods": "application/vnd.oasis.opendocument.spreadsheet",
        "pdf": PDF,
        "zip": "application/zip",
        "csv": "text/csv",
        "tsv": "text/tab-separated-values",
    },
    SLIDES: {
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "odp": "application/vnd.oasis.opendocument.presentation",
        "pdf": PDF,
        "txt": "text/plain",
    },
    DRAWING: {
        "pdf": PDF,
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "svg": "image/svg+xml",
    },
}
DEFAULT_EXPORTS = {DOC: PDF, SHEET: EXPORT_FORMATS[SHEET]["xlsx"], SLIDES: PDF, DRAWING: PDF}
APP_MIMES = {"document": DOC, "spreadsheets": SHEET, "presentation": SLIDES, "drawings": DRAWING}


def export_mime(mime: str, requested: str | None = None) -> str:
    if requested is None:
        return DEFAULT_EXPORTS.get(mime, "original")
    supported = EXPORT_FORMATS.get(mime, {})
    if requested not in supported:
        choices = ", ".join(supported) or "none (binary files download as original)"
        raise ValueError(
            f"Unsupported export format '{requested}' for this resource. Supported: {choices}"
        )
    return supported[requested]
