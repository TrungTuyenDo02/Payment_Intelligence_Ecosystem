"""`make app`: local web interface for both products, end to end (ADR 0012).

A small server on 127.0.0.1 (Python standard library only, no new dependency) that lets a reader
run each product from the browser and see its results on the same page:

- Product 01: simulate -> load PostgreSQL -> KPI -> detectors -> dashboard (the TUNING simulation,
  the same steps as `make demo`). The report simulation is never run here (evaluated once).
- Product 02: train the batch scorer if none exists, score the label-free V3 sample or an
  uploaded CSV, and choose a daily review budget. A second card measures, on V3 of the
  validation period (exploratory, "thăm dò"), what share of fraud cases and fraud amount each
  budget catches, overall and per ProductCD.

Guards kept from the rest of the repo: the scorer refuses inputs with the label or with rows of
the held-out test period; the V3 evaluation drops every row after the last validation time
before it keeps anything, so test labels are never held in memory; test numbers are only
quoted from `results/published.json` by the dashboard sections reused here.

Pure functions (`budget_metrics`, `v3_frame`, `scored_rows`, page builders) carry the logic;
`Handler` only routes requests. Bind address is fixed to 127.0.0.1.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from dataclasses import asdict, dataclass, field
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import numpy as np
import pandas as pd
import yaml

from dashboard import build as B  # noqa: N812 - short alias for the page helpers

REPO_ROOT = B.REPO_ROOT
HOST = "127.0.0.1"
MAX_UPLOAD = 20 * 1024 * 1024  # bytes; larger CSVs: use `make score INPUT=...`
BUDGETS = (0.5, 1.0, 2.0, 5.0)  # % of each day's transactions sent to review (as in G04)
ID, TIME, LABEL = "TransactionID", "TransactionDT", "isFraud"
DEMO_CONFIG = "shared/synthetic-generator/configs/demo.yaml"
SIMULATION = "sim-485cacc9c858"  # demo.yaml (scripts/check_demo.py)
DATASET = Path("datasets") / "raw" / "ieee-cis" / "train_transaction.csv"
EXPLORATORY = (
    "Thăm dò: đo trên V3 (ngày 127–141) của tập validation, vốn đã được dùng nhiều lần, nên có "
    "thể lạc quan. Không phải kết quả trên tập test và không phải cam kết vận hành."
)


# --- jobs: run the steps of one product in a background thread ---------------------------------


@dataclass(frozen=True)
class Step:
    title: str
    args: tuple[str, ...]


STEPS_01 = (
    Step("Sinh dữ liệu giả lập (7 ngày, 3 provider, 4 sự cố cài sẵn)",
         ("-m", "synthetic_generator.cli", "--config", DEMO_CONFIG)),
    Step("Tạo bảng và view KPI trong PostgreSQL",
         ("-m", "synthetic_generator.ingest", "--init-db")),
    Step("Nạp sự kiện, kiểm tra contract payment-event",
         ("-m", "synthetic_generator.ingest", "--sim", SIMULATION)),
    Step("Tính KPI 15 phút (SQL view → Parquet)",
         ("-m", "payment_reliability.cli", "kpi", "--sim", SIMULATION)),
    Step("Chạy detector D-A, D-B và gộp thành sự cố", ("-m", "payment_reliability.cli", "detect")),
    Step("Dựng dashboard HTML", ("-m", "dashboard.build")),
)  # fmt: skip
STEP_TRAIN = Step("Huấn luyện bộ chấm điểm (GBM trên train, Platt trên V1)",
                  ("-m", "fraud_risk.scoring.batch", "train"))  # fmt: skip
STEP_SCORE = Step(
    "Chấm mẫu V3 không nhãn (2.000 giao dịch)", ("-m", "fraud_risk.scoring.batch", "score")
)
STEP_DASH = Step("Dựng dashboard HTML", ("-m", "dashboard.build"))


@dataclass
class Job:
    product: str
    steps: list[dict[str, Any]]
    log: str = ""
    finished: bool = False
    ok: bool | None = None
    started: float = field(default_factory=time.time)


class Runner:
    """At most one job at a time; each step is a child process run from the repo root."""

    def __init__(self, root: Path, python: str = sys.executable) -> None:
        self.root, self.python = root, python
        self.lock = threading.Lock()
        self.job: Job | None = None

    def busy(self) -> bool:
        with self.lock:
            return self.job is not None and not self.job.finished

    def start(self, product: str, steps: list[Step]) -> bool:
        """False if a job is still running."""
        with self.lock:
            if self.job is not None and not self.job.finished:
                return False
            self.job = Job(product, [{"title": s.title, "state": "waiting", "seconds": None}
                                     for s in steps])  # fmt: skip
        threading.Thread(target=self._run, args=(self.job, steps), daemon=True).start()
        return True

    def _run(self, job: Job, steps: list[Step]) -> None:
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        for info, step in zip(job.steps, steps, strict=True):
            info["state"] = "running"
            t0 = time.monotonic()
            try:
                proc = subprocess.run(
                    [self.python, *step.args], cwd=self.root, env=env, capture_output=True,
                    text=True, encoding="utf-8", errors="replace",
                )  # fmt: skip
                ok, out = proc.returncode == 0, proc.stdout + proc.stderr
            except OSError as err:
                ok, out = False, str(err)
            info["seconds"] = round(time.monotonic() - t0, 1)
            info["state"] = "ok" if ok else "failed"
            job.log = "\n".join(out.strip().splitlines()[-15:])
            if not ok:
                job.ok, job.finished = False, True
                return
        job.ok, job.finished = True, True

    def snapshot(self) -> dict[str, Any] | None:
        with self.lock:
            return None if self.job is None else asdict(self.job)


# --- product 02 logic --------------------------------------------------------------------------


def latest_model(artifacts: Path) -> Path | None:
    pointer = artifacts / "models" / "LATEST"
    if not pointer.is_file():
        return None
    folder = artifacts / "models" / pointer.read_text("utf-8").strip()
    return folder if (folder / "scorer.pkl").is_file() else None


def v3_frame(model_dir: Path, data_file: Path, cache_dir: Path) -> pd.DataFrame:
    """V3 rows with label, amount, ProductCD, day and the training-time GBM score.

    Every chunk is cut at the model's last validation time first, so rows of the held-out test
    period (and their labels) are dropped before anything is kept. Cached per model version.
    """
    card = json.loads((model_dir / "model_card.json").read_text("utf-8"))
    last = int(card["last_dev_time"])
    lo, hi = yaml.safe_load((model_dir / "config.yaml").read_text("utf-8"))["blocks"]["V3"]
    cache = cache_dir / f"v3-{card['model_version']}.parquet"
    if cache.is_file():
        return pd.read_parquet(cache)
    cols = [ID, TIME, LABEL, "TransactionAmt", "ProductCD"]
    kept = []
    for chunk in pd.read_csv(data_file, usecols=cols, chunksize=200_000):
        chunk = chunk[chunk[TIME] <= last]  # test period: dropped before anything else
        day = chunk[TIME] // 86400
        kept.append(chunk[(day >= lo) & (day <= hi)])
    frame = pd.concat(kept).set_index(ID)
    scores = pd.read_csv(model_dir / "dev_scores.csv", index_col=ID)["score"]
    frame = frame.join(scores, how="inner").sort_values(TIME, kind="stable")
    frame["day"] = frame[TIME] // 86400
    frame["ProductCD"] = frame["ProductCD"].fillna("?").astype(str)
    cache_dir.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(cache)
    return frame


def top_n_per_day(day: np.ndarray, scores: np.ndarray, pct: float) -> np.ndarray:
    """Alert the ceil(pct% x n_day) highest scores of each day (same rule as G04 `policy.py`)."""
    frame = pd.DataFrame({"day": day, "s": scores})
    rank = frame.groupby("day")["s"].rank(method="first", ascending=False)
    budget = np.ceil(frame.groupby("day")["s"].transform("size") * pct / 100)
    return (rank <= budget).to_numpy()


def budget_metrics(frame: pd.DataFrame, pct: float) -> dict[str, Any]:
    """Review-budget outcome on labelled rows: overall and per ProductCD."""
    alert = top_n_per_day(frame["day"].to_numpy(), frame["score"].to_numpy(), pct)
    y = frame[LABEL].to_numpy().astype(bool)
    amt = frame["TransactionAmt"].to_numpy(dtype=float)

    def summary(m: np.ndarray) -> dict[str, Any]:
        fraud, caught = int(y[m].sum()), int((y & alert)[m].sum())
        fraud_amt = float(amt[m & y].sum())
        return {
            "rows": int(m.sum()),
            "alerts": int(alert[m].sum()),
            "fraud": fraud,
            "caught": caught,
            "recall": caught / fraud if fraud else None,
            "precision": caught / int(alert[m].sum()) if alert[m].any() else None,
            "fraud_amount": round(fraud_amt, 2),
            "amount_recall": float(amt[m & y & alert].sum()) / fraud_amt if fraud_amt else None,
            "false_alerts": int((alert & ~y)[m].sum()),
        }

    every = np.ones(len(frame), dtype=bool)
    products = frame["ProductCD"].to_numpy()
    per = {p: summary(products == p) for p in sorted(set(products))}
    return {"pct": pct, "days": int(frame["day"].nunique()), "all": summary(every),
            "by_product": per}  # fmt: skip


def scored_rows(scored: pd.DataFrame, inputs: pd.DataFrame, pct: float) -> list[dict[str, Any]]:
    """Scored input rows (highest first) with amount, ProductCD and the budget decision."""
    info = inputs.set_index(ID)
    out = scored.set_index(ID).join(info[[c for c in ("TransactionAmt", "ProductCD", TIME)
                                          if c in info.columns]])  # fmt: skip
    day = (out[TIME] // 86400).to_numpy() if TIME in out else np.zeros(len(out))
    out["review"] = top_n_per_day(day, out["score"].to_numpy(), pct)
    out = out.sort_values("score_calibrated", ascending=False, kind="stable")
    rows = []
    for tid, r in out.iterrows():
        amount = r.get("TransactionAmt")
        rows.append({
            "id": int(tid), "amount": None if pd.isna(amount) else float(amount),
            "product": None if pd.isna(r.get("ProductCD")) else str(r.get("ProductCD")),
            "score": float(r["score"]), "prob": float(r["score_calibrated"]),
            "review": bool(r["review"]),
        })  # fmt: skip
    return rows


def score_upload(
    body: bytes, artifacts: Path, pct: float, repo: Path = REPO_ROOT
) -> dict[str, Any]:
    """Save an uploaded CSV under artifacts/app/uploads/ and score it with the latest model.

    Scoring runs `python -m fraud_risk.scoring.batch score` in a child process, exactly like
    `make score`: the saved scorer is a pickle written by that module run as a script, and its
    guards (no label column, no test-period rows) answer with exit code 2 and one ERROR line.
    """
    from fraud_risk.adapters.ieee_cis import read_transactions

    if latest_model(artifacts) is None:
        raise ValueError("chưa có bộ chấm điểm: bấm 'Chạy Product 02' trước")
    folder = artifacts / "app" / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"upload-{hashlib.sha256(body).hexdigest()[:12]}.csv"
    path.write_bytes(body)
    proc = subprocess.run(
        [sys.executable, "-m", "fraud_risk.scoring.batch", "score", "--input", str(path),
         "--artifacts-dir", str(artifacts)],
        cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )  # fmt: skip
    if proc.returncode != 0:
        lines = [ln for ln in proc.stderr.strip().splitlines() if ln.strip()]
        message = next((ln for ln in reversed(lines) if ln.startswith("ERROR:")), None)
        raise ValueError(
            (message or (lines[-1] if lines else "chấm điểm thất bại")).removeprefix("ERROR: ")
        )
    out = Path(json.loads(proc.stdout.strip().splitlines()[-1])["scores"])
    out = out if out.is_absolute() else repo / out
    summary = json.loads(out.with_suffix(".json").read_text("utf-8"))
    rows = scored_rows(pd.read_csv(out), read_transactions(path), pct)
    return {"summary": summary, "rows": rows}


def sample_scores(artifacts: Path, pct: float) -> dict[str, Any] | None:
    """The latest scoring run of the V3 sample, if any (`make score` or the app)."""
    from fraud_risk.adapters.ieee_cis import read_transactions

    model = latest_model(artifacts)
    folder = artifacts / "scores"
    if model is None or not folder.is_dir():
        return None
    sample = model / "sample_v3.csv"
    runs = sorted(folder.glob("exec-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for run in runs:
        summary = json.loads(run.read_text("utf-8"))
        if Path(summary.get("input", "")).name == sample.name and run.with_suffix(".csv").is_file():
            rows = scored_rows(pd.read_csv(run.with_suffix(".csv")), read_transactions(sample), pct)
            return {"summary": summary, "rows": rows}
    return None


# --- pages -------------------------------------------------------------------------------------

APP_CSS_PATH = Path(__file__).with_name("app.css")

APP_JS_PATH = Path(__file__).with_name("app.js")

NAV = [
    ("/#overview", "grid", "Tổng quan"),
    ("/p01#p01", "activity", "Product 01 · Ổn định"),
    ("/p02#p02", "shield", "Product 02 · Gian lận"),
    ("/dashboard", "layers", "Dashboard tĩnh"),
]


def page(title: str, body: str, badges: str = "") -> str:
    """Same shell, CSS and theme as the static dashboard, plus the app's controls."""
    nav = "".join(f'<a href="{h}">{B.icon(i)}<span>{escape(v)}</span></a>' for h, i, v in NAV)
    css, js = B.CSS_PATH.read_text("utf-8"), B.JS_PATH.read_text("utf-8")
    app_css, app_js = APP_CSS_PATH.read_text("utf-8"), APP_JS_PATH.read_text("utf-8")
    return f"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} · Payment Intelligence</title><style>{css}{app_css}</style></head>
<body><div class="app">
<aside class="side">
<div class="logo"><span class="logo-mark">PI</span>
<div><b>Payment Intelligence</b><small>Ecosystem · ứng dụng cục bộ</small></div></div>
<nav class="side-nav" aria-label="Trang">{nav}</nav>
<div class="side-foot">
<button class="theme" type="button">{B.icon("moon")}<span>Sáng / tối</span></button>
<p>Chạy trên {HOST}, chỉ máy này truy cập được</p><p>Không dùng dữ liệu thật</p></div>
</aside>
<main class="main">
<header class="topbar"><div><h1>{escape(title)}</h1>
<p>Chạy từng sản phẩm từ đầu đến cuối và xem kết quả ngay trên trang</p></div>
<div class="badges">{badges}</div></header>
{body}
</main></div>
<div class="tooltip" role="status" hidden></div>
<script>{js}</script><script>{app_js}</script>
</body></html>
"""


def control(product: str, label: str, ready: bool, why: str, steps: list[Step]) -> str:
    """Run button, step list and live log for one product."""
    items = "".join(
        f"<li><span>○</span><span class='t'>{escape(s.title)}</span></li>" for s in steps
    )
    button = (f'<button class="btn" data-run="{product}">▶ {escape(label)}</button>' if ready
              else B.status(False, why))  # fmt: skip
    return B.card(
        "Chạy từ đầu đến cuối",
        f'<div class="actions">{button}<span id="job-state" class="note"></span></div>'
        f'<div id="job" data-product="{product}" hidden><ul class="steps" id="job-steps"></ul>'
        f'<pre class="log" id="job-log"></pre></div>'
        f'<h4>Các bước</h4><ul class="steps">{items}</ul>',
        "Mỗi bước là một lệnh Makefile chạy trong tiến trình riêng; trang tự tải lại khi xong.",
    )


def database_problem() -> str | None:
    """None if PostgreSQL answers, else the first line of the error."""
    try:
        import psycopg
        from synthetic_generator.ingest import connect
    except ImportError as err:
        return str(err)
    try:
        with connect() as conn:
            conn.execute("SELECT 1")
    except psycopg.Error as err:
        return (str(err).strip().splitlines() or [type(err).__name__])[0]
    return None


def steps_02(artifacts: Path) -> list[Step]:
    """Train only when no scorer exists yet (training takes a few minutes)."""
    return ([] if latest_model(artifacts) else [STEP_TRAIN]) + [STEP_SCORE, STEP_DASH]


def home_page(artifacts: Path, repo: Path, db: str | None) -> str:
    ctx = B.load(artifacts, repo)
    dataset = (repo / DATASET).is_file()
    cards = B.card(
        "Product 01 · Payment Reliability",
        "<p>Dữ liệu thanh toán <b>giả lập</b> theo contract <code>payment-event</code>, KPI 15 "
        "phút bằng SQL view trong PostgreSQL, hai detector bất thường D-A và D-B.</p>"
        + B.stats([("PostgreSQL", "sẵn sàng" if not db else "chưa kết nối", escape(db or "")),
                   ("Kết quả", "đã có" if ctx.p01 else "chưa chạy", "")])  # fmt: skip
        + '<div class="actions"><a class="btn" href="/p01#p01">Mở Product 01 →</a></div>',
    ) + B.card(
        "Product 02 · Fraud & Risk",
        "<p>IEEE-CIS (Kaggle), chia theo thời gian 60/20/20. Bộ chấm điểm Gradient Boosting, "
        "hiệu chỉnh Platt trên V1, chấm theo lô và chọn ngân sách duyệt mỗi ngày.</p>"
        + B.stats([("Dataset IEEE-CIS", "có" if dataset else "chưa có", "không nằm trong git"),
                   ("Bộ chấm điểm", "đã huấn luyện" if latest_model(artifacts) else "chưa có", "")])
        + '<div class="actions"><a class="btn" href="/p02#p02">Mở Product 02 →</a></div>',
    )  # fmt: skip
    body = (
        '<section class="section" id="overview">'
        + f'<div class="hero">{cards}</div>'
        + B.overview_tiles(ctx)
        + "</section>"
        + B.pipeline_card(ctx)
    )
    return page("Payment Intelligence Ecosystem", body)


def p01_page(artifacts: Path, repo: Path, db: str | None) -> str:
    ctx = B.load(artifacts, repo)
    why = f"Thiếu PostgreSQL ({db}). Mở Docker Desktop rồi chạy make up." if db else ""
    top = control("01", "Chạy Product 01", db is None, why, list(STEPS_01))
    return page("Product 01 · Payment Reliability", top + B.section_p01(ctx))


def p02_page(artifacts: Path, repo: Path) -> str:
    ctx = B.load(artifacts, repo)
    ready = (repo / DATASET).is_file()
    top = control("02", "Chạy Product 02", ready, "Thiếu dataset IEEE-CIS ở datasets/raw/ieee-cis/",
                  steps_02(artifacts))  # fmt: skip
    seg = '<div class="seg" role="group" aria-label="Ngân sách duyệt">' + "".join(
        f'<button type="button" data-pct="{p:g}" class="{"on" if p == 2.0 else ""}">'
        f"{B.vn(p, 1)}%</button>" for p in BUDGETS
    ) + "</div>"  # fmt: skip
    budget_bar = B.card(
        "Ngân sách duyệt mỗi ngày",
        f'<div class="actions">{seg}<span class="note">% giao dịch của mỗi ngày được chuyển '
        "cho đội duyệt, chọn theo điểm cao nhất (top-N mỗi ngày, như chính sách G04).</span></div>",
    )
    scored = B.card(
        "Chấm điểm theo lô",
        '<div class="actions"><label class="btn ghost">Tải CSV giao dịch lên…'
        '<input type="file" id="upload" accept=".csv" hidden></label>'
        '<span id="scored-state" class="note"></span></div>'
        '<p class="note" id="scored-head"></p>'
        + B.table(
            ["TransactionID", "Số tiền", "ProductCD", "Điểm gốc", "Xác suất", "Quyết định"], []
        ).replace("<tbody></tbody>", '<tbody id="scored-body"></tbody>')
        + "",
        "Mặc định là mẫu V3 không nhãn. CSV tải lên phải có TransactionID, TransactionDT và các "
        "cột đặc trưng như train_transaction.csv; không được có cột isFraud và không được có dòng "
        "thuộc giai đoạn test. Danh sách chỉ để minh hoạ, không phải quyết định chặn.",
    ).replace('<section class="card">', '<section class="card" id="scored">', 1)
    evaluation = B.card(
        "Ngân sách duyệt trên V3: bắt được bao nhiêu, nhóm nào bị bỏ sót",
        '<p id="eval-state" class="note"></p><div class="tiles" id="eval-tiles"></div>'
        + B.table(["ProductCD", "Giao dịch", "Gian lận", "Tỷ trọng gian lận", "Cảnh báo",
                   "Recall", "Precision", "Recall theo tiền"], [])
        .replace("<tbody></tbody>", '<tbody id="eval-body"></tbody>'),
        EXPLORATORY,
        meta="thăm dò · V3",
    ).replace('<section class="card">', '<section class="card" id="eval">', 1)  # fmt: skip
    body = top + budget_bar + B.grid("g11", scored, evaluation) if ready else top
    return page("Product 02 · Fraud & Risk", body + B.section_p02(ctx))


# --- server ------------------------------------------------------------------------------------


@dataclass
class App:
    artifacts: Path
    repo: Path
    runner: Runner


def make_handler(app: App) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:  # quiet console
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _html(self, text: str) -> None:
            self._send(200, text.encode("utf-8"), "text/html; charset=utf-8")

        def _json(self, obj: Any, code: int = 200) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")  # fmt: skip

        def _pct(self, query: dict[str, list[str]]) -> float:
            pct = float(query.get("pct", ["2"])[0])
            if pct not in BUDGETS:
                raise ValueError(f"ngân sách phải là một trong {BUDGETS}")
            return pct

        def do_GET(self) -> None:  # noqa: N802 - http.server API
            url = urlparse(self.path)
            query = parse_qs(url.query)
            try:
                if url.path == "/":
                    self._html(home_page(app.artifacts, app.repo, database_problem()))
                elif url.path == "/p01":
                    self._html(p01_page(app.artifacts, app.repo, database_problem()))
                elif url.path == "/p02":
                    self._html(p02_page(app.artifacts, app.repo))
                elif url.path == "/dashboard":
                    static = app.artifacts / "dashboard" / "index.html"
                    if static.is_file():
                        self._html(static.read_text("utf-8"))
                    else:
                        self._html(page("Dashboard tĩnh", B.empty("Chưa dựng: chạy một sản phẩm.")))
                elif url.path == "/api/job":
                    self._json(app.runner.snapshot())
                elif url.path == "/api/budget":
                    model = latest_model(app.artifacts)
                    if model is None:
                        raise ValueError("chưa có bộ chấm điểm: bấm 'Chạy Product 02' trước")
                    frame = v3_frame(model, app.repo / DATASET, app.artifacts / "app")
                    self._json(budget_metrics(frame, self._pct(query)))
                elif url.path == "/api/sample":
                    self._json(sample_scores(app.artifacts, self._pct(query)))
                else:
                    self._send(404, b"not found", "text/plain; charset=utf-8")
            except (ValueError, FileNotFoundError, KeyError) as err:
                self._json({"error": str(err)}, 400)
            except Exception as err:  # noqa: BLE001 - answer instead of dropping the connection
                self._json({"error": f"lỗi không mong đợi: {type(err).__name__}: {err}"}, 500)

        def do_POST(self) -> None:  # noqa: N802 - http.server API
            url = urlparse(self.path)
            query = parse_qs(url.query)
            try:
                if url.path == "/api/run":
                    product = query.get("product", [""])[0]
                    if product == "01":
                        if (db := database_problem()) is not None:
                            raise ValueError(f"Thiếu PostgreSQL: {db}")
                        steps = list(STEPS_01)
                    elif product == "02":
                        steps = steps_02(app.artifacts)
                    else:
                        raise ValueError("product phải là 01 hoặc 02")
                    if not app.runner.start(product, steps):
                        self._json({"error": "đang có một lần chạy khác"}, 409)
                        return
                    self._json({"started": product})
                elif url.path == "/api/score":
                    size = int(self.headers.get("Content-Length") or 0)
                    if not 0 < size <= MAX_UPLOAD:
                        raise ValueError(f"CSV phải có dữ liệu và nhỏ hơn {MAX_UPLOAD // 2**20} MB")
                    body = self.rfile.read(size)
                    self._json(score_upload(body, app.artifacts, self._pct(query), app.repo))
                else:
                    self._send(404, b"not found", "text/plain; charset=utf-8")
            except (ValueError, FileNotFoundError, KeyError) as err:
                self._json({"error": str(err)}, 400)
            except Exception as err:  # noqa: BLE001 - answer instead of dropping the connection
                self._json({"error": f"lỗi không mong đợi: {type(err).__name__}: {err}"}, 500)

    return Handler


def serve(app: App, port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((HOST, port), make_handler(app))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--artifacts-dir", type=Path, default=REPO_ROOT / "artifacts")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    server = serve(App(args.artifacts_dir, REPO_ROOT, Runner(REPO_ROOT)), args.port)
    url = f"http://{HOST}:{server.server_address[1]}/"
    print(f"Payment Intelligence app: {url}  (Ctrl+C để dừng)", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
