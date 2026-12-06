import argparse
import stat

import pytest

from scripts.release_start import public_url
from scripts.setup_env import prepare


def test_fresh_tokens_differ_between_installs_and_survive_restart(tmp_path):
    first = tmp_path / "one/.env"
    second = tmp_path / "two/.env"
    values = prepare(first, {"KALI_PUBLIC_URL": "https://agent.example.com"})
    assert prepare(first) == values
    other = prepare(second)
    keys = ("KALI_MCP_TOKEN", "KALI_ADMIN_TOKEN", "KALI_WORKER_TOKEN")
    assert len({values[k] for k in keys} | {other[k] for k in keys}) == 6
    assert all(len(values[k]) >= 24 for k in keys)
    assert stat.S_IMODE(first.stat().st_mode) == 0o600


def test_existing_env_is_preserved_and_template_gets_missing_tokens(tmp_path):
    path = tmp_path / ".env"
    path.write_text("# retained\nKALI_PUBLIC_URL=https://old.example.com\nQIMING_PORT=9000\n")
    values = prepare(path, {"KALI_PUBLIC_URL": "https://new.example.com"})
    assert values["KALI_PUBLIC_URL"] == "https://new.example.com"
    assert values["QIMING_PORT"] == "9000"
    assert path.read_text().startswith("# retained\n")


@pytest.mark.parametrize(
    "value",
    [
        "https://user:secret@example.com",
        "https://example.com/x",
        "https://example.com?key=value",
        "http://example.com\nBAD=yes",
    ],
)
def test_startup_url_cannot_embed_credentials_or_env_assignments(value):
    with pytest.raises(argparse.ArgumentTypeError):
        public_url(value)
