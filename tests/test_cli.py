import json
from pathlib import Path

import pytest

from quartermaster import cli


def test_import_shipmind_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".shipmind").mkdir()
    (tmp_path / ".shipmind" / "sites.json").write_text("{}")
    monkeypatch.setattr("sys.argv", ["quartermaster", "import-shipmind"])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["copied"] == ["sites.json"]
    assert (tmp_path / ".quartermaster" / "sites.json").exists()
