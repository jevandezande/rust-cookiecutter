"""Tests for `check_hooks.py`, in a scratch repository."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from check_hooks import PREK_MARKER, hook_types, main

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Enter a scratch repository with this project's `prek.toml` and no hooks.

    Git sets `GIT_DIR` and others while it runs a hook, which would send `prek install` to the
    real repository when these tests run on push; so would a global `core.hooksPath`.
    """
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    config = tmp_path / "gitconfig"
    config.touch()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("CI", raising=False)

    root = tmp_path / "repository"
    root.mkdir()
    shutil.copyfile(REPO_ROOT / "prek.toml", root / "prek.toml")
    monkeypatch.chdir(root)
    subprocess.run(["git", "init", "--quiet"], check=True)
    return root


def write_scripts(root: Path) -> Path:
    """Write the hook scripts prek installs where Git config cannot hold them.

    Returns:
        Hooks directory
    """
    hooks = root / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    for kind in hook_types(root / "prek.toml"):
        (hooks / kind).write_text(f"#!/bin/sh\n{PREK_MARKER}\n", encoding="utf-8")
        (hooks / kind).chmod(0o755)
    return hooks


@pytest.mark.usefixtures("repository")
def test_hooks_prek_installs_pass(capsys: pytest.CaptureFixture[str]) -> None:
    """Hooks are missing in a fresh clone, and found once the installed prek writes them."""
    assert main() == 1
    assert "pre-push hook is missing" in capsys.readouterr().err

    subprocess.run(["prek", "install"], capture_output=True, check=True)
    assert main() == 0


def test_an_overwritten_script_is_reported(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A script another tool wrote over prek's is named, and the intact one is not."""
    hooks = write_scripts(repository)
    assert main() == 0

    # What a plain `git lfs install` writes
    (hooks / "pre-push").write_text('#!/bin/sh\ngit lfs pre-push "$@"\n', encoding="utf-8")
    assert main() == 1
    errors = capsys.readouterr().err
    assert "pre-push hook is not installed by prek" in errors
    assert "pre-commit" not in errors


@pytest.mark.usefixtures("repository")
def test_a_disabled_registration_is_reported() -> None:
    """A hook registered in Git config but switched off does not count as installed."""
    for kind in ("pre-commit", "pre-push"):
        subprocess.run(["git", "config", f"hook.prek-managed-{kind}.command", "prek"], check=True)
    assert main() == 0

    subprocess.run(["git", "config", "hook.prek-managed-pre-push.enabled", "false"], check=True)
    assert main() == 1
