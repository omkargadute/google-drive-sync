import pytest

from cloudsync_lab.urls import parse_source


@pytest.mark.parametrize(
    "url,kind,app,fmt",
    [
        ("https://drive.google.com/drive/folders/abc", "folder", None, None),
        ("https://drive.google.com/drive/u/2/folders/abc?usp=sharing", "folder", None, None),
        ("https://drive.google.com/file/d/abc/view", "file", None, None),
        ("https://drive.google.com/file/u/1/d/abc/preview", "file", None, None),
        ("https://drive.google.com/file/d/abc", "file", None, None),
        ("https://drive.google.com/open?id=abc", "unknown", None, None),
        ("https://drive.google.com/uc?export=download&id=abc", "unknown", None, None),
        (
            "https://drive.usercontent.google.com/download?id=abc&export=download&confirm=t",
            "file",
            None,
            None,
        ),
        ("https://docs.google.com/document/d/abc/edit", "file", "document", None),
        ("https://docs.google.com/document/u/0/d/abc/preview", "file", "document", None),
        ("https://docs.google.com/spreadsheets/d/abc/edit#gid=123", "file", "spreadsheets", None),
        ("https://docs.google.com/presentation/d/abc/present", "file", "presentation", None),
        ("https://docs.google.com/drawings/d/abc/edit", "file", "drawings", None),
        ("https://docs.google.com/document/d/abc/export?format=docx", "file", "document", "docx"),
        (
            "https://docs.google.com/spreadsheets/d/abc/export?format=xlsx",
            "file",
            "spreadsheets",
            "xlsx",
        ),
        (
            "https://docs.google.com/spreadsheets/d/abc/export?exportFormat=csv",
            "file",
            "spreadsheets",
            "csv",
        ),
        ("https://docs.google.com/presentation/d/abc/export/pdf", "file", "presentation", "pdf"),
        ("https://docs.google.com/drawings/d/abc/export/svg", "file", "drawings", "svg"),
        ("abc", "unknown", None, None),
    ],
)
def test_supported_families(url, kind, app, fmt):
    source = parse_source(url)
    assert source.file_id == "abc"
    assert (source.kind, source.app, source.export_format) == (kind, app, fmt)


@pytest.mark.parametrize(
    "url",
    [
        "https://drive.google.com/drive/my-drive",
        "https://drive.google.com/drive/shared-with-me",
        "https://drive.google.com/drive/search?q=abc",
        "https://drive.google.com/open",
        "https://drive.google.com/open?id=abc&id=def",
        "https://drive.google.com/file/d/abc/view?id=def",
        "https://drive.google.com/file/d/abc/view?resourcekey=",
        "https://docs.google.com/forms/d/e/abc/viewform",
        "https://forms.gle/abc",
        "https://docs.google.com/document/d/abc/copy",
        "https://docs.google.com/document/d/abc/export",
        "https://docs.google.com/document/d/abc/export?format=pdf&exportFormat=docx",
        "https://docs.google.com/spreadsheets/d/abc/export?format=csv#gid=123",
        "https://docs.google.com/document/d/abc/export?format=pdf&size=A4",
        "https://docs.google.com/document/d/abc/edit?format=pdf",
        "https://drive.google.com.evil.example/file/d/abc/view",
        "https://drive.google.com@evil.example/file/d/abc/view",
        "https://drive.google.com:443/file/d/abc/view",
        "http://drive.google.com/file/d/abc/view",
        "https://drive.google.com/file/d/ab%2Fc/view",
        "https://drive.google.com/file/d/ab\nc/view",
    ],
)
def test_unsupported_or_ambiguous_urls_fail_before_network(url):
    with pytest.raises(ValueError):
        parse_source(url)


def test_navigation_notes_and_resource_keys():
    source = parse_source(
        "https://docs.google.com/spreadsheets/d/abc/edit?resourcekey=secret#gid=123"
    )
    assert source.resource_key == "secret"
    assert source.notes
    assert source.export_format is None
