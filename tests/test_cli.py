import argparse

import pytest

from cloudsync_lab.cli import folder_id, main


@pytest.mark.parametrize(
    "value",
    [
        "abc-123_X",
        "https://drive.google.com/drive/folders/abc-123_X",
        "https://drive.google.com/drive/folders/abc-123_X/?usp=sharing",
        "https://drive.google.com/drive/u/0/folders/abc-123_X",
    ],
)
def test_folder_id_accepts_folder_links_and_ids(value):
    assert folder_id(value) == "abc-123_X"


@pytest.mark.parametrize(
    "value",
    [
        "https://example.com/drive/folders/abc",
        "https://drive.google.com/file/d/abc/view",
        "https://drive.google.com.evil.example/drive/folders/abc",
        "",
    ],
)
def test_folder_id_rejects_unrelated_and_file_links(value):
    with pytest.raises(argparse.ArgumentTypeError):
        folder_id(value)


def test_cli_rejects_unsupported_selection_formats_before_authentication(monkeypatch, capsys):
    monkeypatch.setattr(
        "sys.argv",
        [
            "cloudsync-lab",
            "sync",
            "--access",
            "public",
            "--url",
            "https://docs.google.com/spreadsheets/d/abc/export?format=xlsx&gid=123",
        ],
    )
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "Selected-sheet exports support CSV or PDF" in capsys.readouterr().err


def test_cli_missing_key_exits_with_clear_message(monkeypatch, capsys):
    monkeypatch.delenv("GOOGLE_DRIVE_API_KEY", raising=False)
    monkeypatch.setattr(
        "sys.argv",
        [
            "cloudsync-lab",
            "sync",
            "--access",
            "public",
            "--url",
            "https://drive.google.com/file/d/abc/view",
        ],
    )
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    assert "Set GOOGLE_DRIVE_API_KEY" in capsys.readouterr().err
