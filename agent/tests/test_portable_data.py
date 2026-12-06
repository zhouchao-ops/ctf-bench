import hashlib
import json
import shutil
from pathlib import Path

import pytest

from scripts.prepare_data import prepare

ROOT = Path(__file__).resolve().parents[1]


def test_original_data_is_complete_and_matches_archive_manifest(tmp_path):
    data = tmp_path / "data"
    prepare(ROOT, data)
    manifest = json.loads((data / "original-package/exports/source-manifest.json").read_text())
    assert manifest["counts"] == {"skills": 5, "tools": 31, "toolsets": 1}
    for source, expected in manifest["files"].items():
        if source.startswith("integrations/claude/skills/"):
            target = data / "skills" / Path(source).relative_to("integrations/claude/skills")
        else:
            target = data / "original-package" / source
        assert target.is_file() and not target.is_symlink()
        assert hashlib.sha256(target.read_bytes()).hexdigest() == expected


def test_restart_and_copy_to_another_server_preserve_edits_and_runtime_data(tmp_path):
    data = tmp_path / "source/data"
    prepare(ROOT, data)
    skill = data / "skills/toolbox-evolve/SKILL.md"
    skill.write_text(skill.read_text() + "\nLocal additions\n")
    (skill.parent / "references").mkdir()
    (skill.parent / "references/local.txt").write_text("learned information")
    (data / "toolbox.db").write_bytes(b"existing runtime database")
    (data / "tools.yaml").write_text("existing active tools")
    (data / "original-package/exports/tools.json").unlink()
    before = {str(p.relative_to(data)): p.read_bytes() for p in data.rglob("*") if p.is_file()}
    # Restore under a different host path; restarting must not revert local changes.
    restored = tmp_path / "other-server/another-project/data"
    shutil.copytree(data, restored)
    assert prepare(ROOT, restored) == []
    after = {
        str(p.relative_to(restored)): p.read_bytes() for p in restored.rglob("*") if p.is_file()
    }
    assert after == before
    assert not any(p.is_symlink() for p in restored.rglob("*"))


def test_host_specific_skill_link_is_rejected(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data/skills").symlink_to(ROOT / "integrations/claude/skills")
    with pytest.raises(ValueError, match="符号链接"):
        prepare(ROOT, tmp_path / "data")
