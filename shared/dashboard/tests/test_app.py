"""Local web app (ADR 0012): budget metrics, test-period guard, and the HTTP routes."""

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from dashboard import app
from fraud_risk.experiments import policy


def _frame() -> pd.DataFrame:
    # Two days, 4 rows each. With a 25% budget, one alert per day (ceil(4 * 0.25) = 1).
    return pd.DataFrame(
        {
            "day": [1, 1, 1, 1, 2, 2, 2, 2],
            "score": [0.9, 0.1, 0.5, 0.2, 0.3, 0.8, 0.7, 0.1],
            "isFraud": [1, 0, 1, 0, 0, 1, 0, 0],
            "TransactionAmt": [100.0, 5, 50, 5, 5, 30, 5, 5],
            "ProductCD": ["W", "W", "C", "C", "W", "C", "W", "C"],
        }
    )


def test_budget_metrics_by_hand() -> None:
    m = app.budget_metrics(_frame(), 25.0)
    a = m["all"]
    # Alerts: day 1 -> score 0.9 (fraud, 100); day 2 -> score 0.8 (fraud, 30).
    assert (a["alerts"], a["fraud"], a["caught"], a["false_alerts"]) == (2, 3, 2, 0)
    assert a["recall"] == pytest.approx(2 / 3)
    assert a["precision"] == 1.0
    assert a["amount_recall"] == pytest.approx(130 / 180)
    assert m["by_product"]["W"]["recall"] == 1.0  # its only fraud (0.9) is alerted
    assert m["by_product"]["C"]["caught"] == 1  # 0.8 alerted, 0.5 missed
    assert m["days"] == 2


def test_top_n_per_day_matches_policy_g04() -> None:
    rng = np.random.default_rng(1)
    day = rng.integers(0, 5, 500)
    scores = rng.random(500)
    for pct in app.BUDGETS:
        assert (app.top_n_per_day(day, scores, pct) == policy.top_n_per_day(day, scores, pct)).all()


def test_label_shuffle_collapses_recall() -> None:
    """Self-check: with shuffled labels, recall falls to about the budget share."""
    rng = np.random.default_rng(2)
    n = 20_000
    y = rng.random(n) < 0.05
    frame = pd.DataFrame(
        {"day": rng.integers(0, 10, n), "score": y + rng.normal(0, 0.5, n),
         "isFraud": y.astype(int), "TransactionAmt": 10.0, "ProductCD": "W"}
    )  # fmt: skip
    good = app.budget_metrics(frame, 5.0)["all"]["recall"]
    frame["isFraud"] = rng.permutation(frame["isFraud"].to_numpy())
    shuffled = app.budget_metrics(frame, 5.0)["all"]["recall"]
    assert good > 0.3
    assert shuffled == pytest.approx(0.05, abs=0.02)


def _model_dir(tmp_path: Path, last: int) -> tuple[Path, Path]:
    model = tmp_path / "models" / "score-x"
    model.mkdir(parents=True)
    (model / "model_card.json").write_text(
        json.dumps({"model_version": "score-x", "last_dev_time": last}), "utf-8"
    )
    (model / "config.yaml").write_text(yaml.safe_dump({"blocks": {"V3": [1, 2]}}), "utf-8")
    ids = [1, 2, 3, 4, 5]
    times = [0, 86_400 + 10, 2 * 86_400 + 10, 2 * 86_400 + 500, 3 * 86_400]
    pd.DataFrame({"TransactionID": ids, "score": [0.1, 0.2, 0.3, 0.4, 0.5]}).to_csv(
        model / "dev_scores.csv", index=False
    )
    data = tmp_path / "train_transaction.csv"
    pd.DataFrame(
        {"TransactionID": ids, "TransactionDT": times, "isFraud": [0, 1, 0, 1, 1],
         "TransactionAmt": 1.0, "ProductCD": "W", "C1": 0}
    ).to_csv(data, index=False)  # fmt: skip
    return model, data


def test_v3_frame_drops_test_period_rows(tmp_path: Path) -> None:
    # last validation time falls inside day 2: row 4 (same day, later) belongs to the test period.
    model, data = _model_dir(tmp_path, last=2 * 86_400 + 100)
    frame = app.v3_frame(model, data, tmp_path / "cache")
    assert list(frame.index) == [2, 3]  # day 0 outside V3; rows 4 and 5 are test period
    assert (frame["TransactionDT"] <= 2 * 86_400 + 100).all()
    cached = app.v3_frame(model, data, tmp_path / "cache")  # second call reads the cache
    pd.testing.assert_frame_equal(frame, cached)


def test_scored_rows_flag_the_budget() -> None:
    scored = pd.DataFrame({"TransactionID": [1, 2, 3, 4], "score": [0.1, 0.9, 0.4, 0.2],
                           "score_calibrated": [0.01, 0.6, 0.1, 0.02]})  # fmt: skip
    inputs = pd.DataFrame({"TransactionID": [1, 2, 3, 4], "TransactionDT": [0, 0, 0, 0],
                           "TransactionAmt": [1.0, 2.0, 3.0, 4.0], "ProductCD": "W"})  # fmt: skip
    rows = app.scored_rows(scored, inputs, 25.0)
    assert [r["id"] for r in rows] == [2, 3, 4, 1]
    assert [r["review"] for r in rows] == [True, False, False, False]
    assert rows[0]["amount"] == 2.0


# --- HTTP routes -------------------------------------------------------------------------------


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(app, "database_problem", lambda: "no database in tests")
    srv = app.serve(app.App(tmp_path / "artifacts", tmp_path, app.Runner(tmp_path)), 0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://{app.HOST}:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def _call(url: str, data: bytes | None = None) -> tuple[int, str]:
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8")


def test_pages_render_without_any_run(server: str) -> None:
    pages = [("/", "Product 01"), ("/p01", "Thiếu PostgreSQL"),
             ("/p02", "Thiếu dataset IEEE-CIS"), ("/dashboard", "Chưa dựng")]  # fmt: skip
    for path, text in pages:
        code, body = _call(server + path)
        assert code == 200, path
        assert text in body, path


def test_api_errors_are_clear(server: str) -> None:
    assert _call(server + "/api/job") == (200, "null")
    code, body = _call(server + "/api/run?product=01", b"")
    assert code == 400 and "PostgreSQL" in json.loads(body)["error"]
    assert _call(server + "/api/run?product=99", b"")[0] == 400
    code, body = _call(server + "/api/budget?pct=2")
    assert code == 400 and "bộ chấm điểm" in json.loads(body)["error"]
    assert _call(server + "/api/budget?pct=3")[0] == 400  # not one of the budgets
    assert _call(server + "/api/score?pct=2", b"")[0] == 400  # empty upload
    assert _call(server + "/nope")[0] == 404


def test_upload_with_label_is_refused(server: str, tmp_path: Path, monkeypatch) -> None:
    """The scorer's refusal (label column, test-period rows) reaches the browser as a 400 message.

    That the scorer itself refuses such inputs is tested in fraud_risk (test_stage_g_scoring).
    """
    from fraud_risk.features.baseline_features import LabelLeakError

    def refuse(*_args, **_kwargs):
        raise LabelLeakError("input must not contain the label column 'isFraud'")

    monkeypatch.setattr(app, "score_upload", refuse)
    code, body = _call(server + "/api/score?pct=2", b"TransactionID,isFraud\n1,0\n")
    assert code == 400 and "isFraud" in json.loads(body)["error"]
