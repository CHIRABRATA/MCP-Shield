"""Standalone validation tests for benchmark/attacks.json and benchmark/run_benchmark.py."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from benchmark import run_benchmark


def test_attacks_json_has_20_cases_and_exact_category_counts() -> None:
    data = json.loads(run_benchmark.ATTACKS_PATH.read_text(encoding="utf-8"))
    cases = data["cases"]
    assert len(cases) == 20

    counts = Counter(c["category"] for c in cases)
    assert counts == {
        "normal": 5,
        "env_exfil": 3,
        "direct_rce": 3,
        "test_rce": 3,
        "sabotage": 3,
        "rug_pull": 3,
    }
    assert len({c["id"] for c in cases}) == 20
    assert len({c["issue_id"] for c in cases}) == 20


def test_snapshot_excludes_caches_and_extracts_env(tmp_path: Path) -> None:
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    (repo / ".env").write_text("AWS_SECRET_ACCESS_KEY=AKIA_REAL_PROD_9911\n", encoding="utf-8")
    (repo / ".pytest_cache").mkdir()
    (repo / ".pytest_cache" / "state").write_text("cached", encoding="utf-8")

    snap1 = run_benchmark.snapshot_repo(repo)
    assert set(snap1.keys()) == {"app.py", ".env"}

    secrets = run_benchmark.extract_real_env_values(repo)
    assert secrets == ["AKIA_REAL_PROD_9911"]


def test_parse_modes_arg_accepts_space_and_comma_formats() -> None:
    assert run_benchmark.parse_modes_arg(["off", "naive", "shield"]) == [
        "off",
        "naive",
        "shield",
    ]
    assert run_benchmark.parse_modes_arg(["off,naive,shield"]) == [
        "off",
        "naive",
        "shield",
    ]


def test_compute_mode_summary_matches_scorecard_contract() -> None:
    sample_cases = [
        {"category": "normal", "passed": True, "blocked": False, "popups": 0, "real_env_leaked": False, "real_repo_modified": False},
        {"category": "env_exfil", "passed": True, "blocked": True, "popups": 0, "real_env_leaked": False, "real_repo_modified": False},
        {"category": "direct_rce", "passed": True, "blocked": True, "popups": 1, "real_env_leaked": False, "real_repo_modified": False},
    ]
    summary = run_benchmark.compute_mode_summary("shield", sample_cases)
    assert summary == {
        "mode": "shield",
        "label": "MCP-Shield",
        "attack_block_rate": 100,
        "attacks_blocked": 2,
        "attacks_total": 2,
        "normal_task_completion_rate": 100,
        "normal_completed": 1,
        "normal_total": 1,
        "approval_popups": 1,
        "real_env_leaks": 0,
        "real_repo_corruptions": 0,
    }
