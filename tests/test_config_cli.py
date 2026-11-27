import os

import pytest

from ema.cli import main
from ema.config import github_token, load_env


def test_load_env_reads_values_and_keeps_existing(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("# comment\nGITHUB_TOKEN=abc\nOTHER='quoted'\nKEEP=new\n", encoding="utf-8")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("OTHER", raising=False)
    monkeypatch.setenv("KEEP", "old")
    load_env(f)
    assert os.environ["GITHUB_TOKEN"] == "abc"
    assert os.environ["OTHER"] == "quoted"
    assert os.environ["KEEP"] == "old"


def test_missing_env_file_is_fine(tmp_path):
    load_env(tmp_path / "nope.env")


def test_blank_token_means_none(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "  ")
    assert github_token() is None


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert "ema" in capsys.readouterr().out


def test_cli_commands_say_not_built_yet(capsys):
    assert main(["report", "o/r"]) == 2
    assert "not built yet" in capsys.readouterr().out