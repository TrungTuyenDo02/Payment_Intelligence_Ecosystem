"""Zip the code the Kaggle notebooks need (no dataset, no test results, no artifacts).

    python projects/fraud-risk/kaggle/build_code_bundle.py [--out artifacts/kaggle]

Upload the zip to Kaggle as a private Dataset, then add it (plus the IEEE-CIS competition data)
to the notebook. The notebooks locate the bundle by looking for `fraud_risk/__init__.py`.
"""

import argparse
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
ROOT = "fraud-risk-code"
CONFIGS = ["baseline", "gbm", "leakage", "calibration", "policy", "stability"]
RESULT_FILES = ["config.yaml", "results.json", "summary.md"]


def _tree(zf: zipfile.ZipFile, source: Path, target: str) -> int:
    n = 0
    for path in sorted(source.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            zf.write(path, f"{ROOT}/{target}/{path.relative_to(source).as_posix()}")
            n += 1
    return n


def build(out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / "fraud-risk-code.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        _tree(zf, REPO / "projects/fraud-risk/fraud_risk", "fraud_risk")
        _tree(zf, REPO / "shared/dataset-management/dataset_management", "dataset_management")
        for name in CONFIGS:
            zf.write(
                REPO / f"projects/fraud-risk/configs/{name}.yaml", f"{ROOT}/configs/{name}.yaml"
            )
        zf.write(REPO / "datasets/manifests/ieee-cis.yaml", f"{ROOT}/manifest/ieee-cis.yaml")
        zf.write(REPO / "results/published.json", f"{ROOT}/results/published.json")
        for run in ("cal-04b3ad5944ce", "pol-af5df43efe54", "stab-36887d48b356"):
            for name in RESULT_FILES:
                zf.write(REPO / f"results/{run}/{name}", f"{ROOT}/results/{run}/{name}")
    return zip_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=REPO / "artifacts" / "kaggle")
    print(build(parser.parse_args().out))
