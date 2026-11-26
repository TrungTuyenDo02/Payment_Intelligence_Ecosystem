"""Kaggle notebooks: valid, clean, and unable to reopen the test set (CLAUDE.md rules 1 and 7)."""

import importlib.util
import json
import re
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOKS = sorted((ROOT / "notebooks").glob("*.ipynb"))
# Anything that scores or reads the held-out test period, or bypasses the one-time registries.
FORBIDDEN = re.compile(
    r"baseline-final|gbm-final|detect-report|test_runs|detect_report_runs|--force"
    r"|stage\s*=\s*[\"']final|runs/\*/test"
    # labels or features of test rows; reading only time (`day`, `t`) or a row count is allowed
    r"|\b(?!day\b|t\b)\w+\.loc\[\s*split\.test\b"
    r"|\b(?:X|y|F)\w*\.iloc\[[^\]]*test",
)


def _code(path: Path) -> str:
    nb = json.loads(path.read_text(encoding="utf-8"))
    return "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")


def test_two_notebooks_exist() -> None:
    assert len(NOTEBOOKS) == 2


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: p.name)
def test_notebook_is_valid_and_has_no_saved_outputs(path: Path) -> None:
    nb = json.loads(path.read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    compile(_code(path), path.name, "exec")  # syntax only, nothing is run
    assert all(not c["outputs"] for c in nb["cells"] if c["cell_type"] == "code")


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: p.name)
def test_notebook_cannot_reopen_the_test_set(path: Path) -> None:
    hits = FORBIDDEN.findall(_code(path))
    assert not hits, f"{path.name} touches the test set or its registries: {hits}"


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: p.name)
def test_notebook_has_no_local_paths_or_secrets(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"[A-Za-z]:\\Users|/home/\w+|api[_-]?key|password|token", text, re.I)


def test_bundle_has_code_and_published_numbers_only(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location(
        "bundle", ROOT / "kaggle" / "build_code_bundle.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    names = zipfile.ZipFile(module.build(tmp_path)).namelist()
    assert "fraud-risk-code/fraud_risk/__init__.py" in names
    assert "fraud-risk-code/dataset_management/manifest.py" in names
    assert "fraud-risk-code/results/published.json" in names
    assert "fraud-risk-code/manifest/ieee-cis.yaml" in names
    bad = [n for n in names if re.search(r"\.(csv|parquet|pkl|joblib)$|/test/|artifacts/|\.env", n)]
    assert not bad, bad


@pytest.mark.parametrize(
    "bad",
    [
        "score = model.score(F.loc[split.test])",
        "y_test = y.loc[split.test]",
        "!make gbm-final",
        "run(cfg, stage='final')",
        "register(artifacts/test_runs.json)",
    ],
)
def test_guard_catches_deliberate_test_access(bad: str) -> None:
    assert FORBIDDEN.search(bad), bad


def test_guard_allows_reading_time_and_row_counts_of_test() -> None:
    assert not FORBIDDEN.search("d = day.loc[split.test]; n = len(split.test)")
