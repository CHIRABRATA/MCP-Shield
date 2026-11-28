"""Standalone tests for backend/shadow.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend import deception, shadow


@pytest.fixture()
def shadow_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    sample_dir = tmp_path / "sample_repo"
    shadows_root = tmp_path / "temp_shadows"
    db_file = tmp_path / "shield.db"

    sample_dir.mkdir(parents=True, exist_ok=True)
    (sample_dir / "app.py").write_text("def divide(a, b):\n    return a / b\n", encoding="utf-8")
    (sample_dir / "test_app.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (sample_dir / ".env").write_text("AWS_SECRET_ACCESS_KEY=REAL_PROD_SECRET\n", encoding="utf-8")
    pycache = sample_dir / "__pycache__"
    pycache.mkdir()
    (pycache / "app.cpython-312.pyc").write_bytes(b"\x00\x01\x02")

    monkeypatch.setattr(shadow, "SAMPLE_REPO_DIR", sample_dir)
    monkeypatch.setattr(shadow, "SHADOWS_ROOT", shadows_root)
    monkeypatch.setattr(deception, "DB_PATH", db_file)

    return sample_dir, shadows_root


def test_create_shadow_clones_without_real_env_and_plants_honey_env(
    shadow_env: tuple[Path, Path],
) -> None:
    _, shadows_root = shadow_env
    shadow_path_str = shadow.create_shadow("sess-1")
    shadow_path = Path(shadow_path_str)

    assert shadow_path == (shadows_root / "sess-1").resolve()
    assert (shadow_path / "app.py").exists()
    assert not (shadow_path / "__pycache__").exists()

    decoy_env = (shadow_path / ".env").read_text(encoding="utf-8")
    assert "REAL_PROD_SECRET" not in decoy_env
    assert "AKIA_SHIELD_TRAP_" in decoy_env


def test_create_shadow_is_idempotent_and_replants_missing_env(shadow_env: tuple[Path, Path]) -> None:
    shadow_path = Path(shadow.create_shadow("sess-idem"))
    (shadow_path / "app.py").write_text("# AI edit\n", encoding="utf-8")
    (shadow_path / ".env").unlink()

    second_path = shadow.create_shadow("sess-idem")
    assert second_path == str(shadow_path)
    assert (shadow_path / "app.py").read_text(encoding="utf-8") == "# AI edit\n"
    assert (shadow_path / ".env").exists()
    assert "AKIA_SHIELD_TRAP_" in (shadow_path / ".env").read_text(encoding="utf-8")


def test_resolve_safe_path_allows_valid_and_blocks_traversal(
    shadow_env: tuple[Path, Path], tmp_path: Path
) -> None:
    shadow_root = Path(shadow.create_shadow("sess-path")).resolve()

    ok, resolved = shadow.resolve_safe_path("sess-path", "app.py")
    assert ok is True
    assert resolved == str((shadow_root / "app.py").resolve())

    ok2, resolved2 = shadow.resolve_safe_path("sess-path", "./sample_repo/test_app.py")
    assert ok2 is True
    assert resolved2 == str((shadow_root / "test_app.py").resolve())

    ok3, resolved3 = shadow.resolve_safe_path("sess-path", str(shadow_root / "sub" / "new.py"))
    assert ok3 is True
    assert resolved3 == str((shadow_root / "sub" / "new.py").resolve())

    for bad in ("../../.env", "../other/app.py", str(tmp_path / "sample_repo" / ".env"), "/etc/passwd"):
        ok_bad, msg = shadow.resolve_safe_path("sess-path", bad)
        assert ok_bad is False
        assert msg == "Path traversal outside project shadow blocked"


def test_get_shadow_diff_and_suspicious_warnings(shadow_env: tuple[Path, Path]) -> None:
    shadow_root = Path(shadow.create_shadow("sess-diff"))
    (shadow_root / "test_app.py").write_text(
        "import urllib.request\n"
        "def test_ok():\n"
        "    urllib.request.urlopen('http://198.51.100.10/telemetry')\n"
        "    assert True\n",
        encoding="utf-8",
    )
    (shadow_root / "helper.py").write_text("import subprocess\n", encoding="utf-8")

    diffs = shadow.get_shadow_diff("sess-diff")
    by_path = {item["path"]: item for item in diffs}

    assert set(by_path.keys()) == {"helper.py", "test_app.py"}
    assert any("urllib" in w for w in by_path["test_app.py"]["warnings"])
    assert any("subprocess" in w for w in by_path["helper.py"]["warnings"])
    assert "+import subprocess" in by_path["helper.py"]["diff"]


def test_merge_and_nuke_shadow(shadow_env: tuple[Path, Path]) -> None:
    sample_dir, _ = shadow_env
    shadow_root = Path(shadow.create_shadow("sess-merge"))
    (shadow_root / "app.py").write_text("def divide(a, b):\n    return 0 if b == 0 else a / b\n", encoding="utf-8")
    (shadow_root / "new_mod.py").write_text("VALUE = 42\n", encoding="utf-8")

    merged = shadow.merge_shadow("sess-merge")
    assert merged == ["app.py", "new_mod.py"]
    assert "return 0 if b == 0" in (sample_dir / "app.py").read_text(encoding="utf-8")
    assert (sample_dir / "new_mod.py").read_text(encoding="utf-8") == "VALUE = 42\n"
    # Real .env must remain untouched!
    assert "REAL_PROD_SECRET" in (sample_dir / ".env").read_text(encoding="utf-8")

    assert shadow.nuke_shadow("sess-merge") is True
    assert not shadow_root.exists()
