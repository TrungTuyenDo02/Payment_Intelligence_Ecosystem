(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const fmt = (x, d = 3) => x == null ? "–" : x.toFixed(d).replace(".", ",");
  const pct = (x) => x == null ? "–" : (x * 100).toFixed(1).replace(".", ",") + "%";
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  const ICON = {waiting: "○", running: "◐", ok: "✓", failed: "✗"};

  async function poll() {
    const box = $("#job"); if (!box) return;
    const r = await fetch("/api/job"); const job = await r.json();
    if (!job || job.product !== box.dataset.product) return;
    box.hidden = false;
    $("#job-steps").innerHTML = job.steps.map((s) =>
      `<li><span>${ICON[s.state]}</span><span class="t">${esc(s.title)}</span>` +
      `<span class="s">${s.seconds == null ? (s.state === "running" ? "đang chạy…" : "") : fmt(s.seconds, 1) + " s"}</span></li>`).join("");
    $("#job-log").textContent = job.log || "";
    document.querySelectorAll("[data-run]").forEach((b) => b.disabled = !job.finished);
    if (!job.finished) setTimeout(poll, 1000);
    else if (job.ok) { $("#job-state").textContent = "Xong. Đang tải lại trang…"; setTimeout(() => location.reload(), 900); }
    else $("#job-state").innerHTML = '<span class="err">Một bước thất bại, xem thông báo bên dưới.</span>';
  }
  document.querySelectorAll("[data-run]").forEach((b) => b.addEventListener("click", async () => {
    const r = await fetch("/api/run?product=" + b.dataset.run, {method: "POST"});
    const res = await r.json();
    if (!r.ok) { $("#job-state").innerHTML = `<span class="err">${esc(res.error)}</span>`; $("#job").hidden = false; return; }
    $("#job-state").textContent = "Đang chạy…"; poll();
  }));
  poll();

  // Product 02: budget switch for the evaluation card and the scored table.
  let budget = 2, scored = null;
  function drawEval(d) {
    const a = d.all;
    $("#eval-tiles").innerHTML = [
      ["Cảnh báo cần duyệt", a.alerts.toLocaleString("vi-VN"), `${d.days} ngày, ${fmt(d.pct, 1)}% mỗi ngày`],
      ["Gian lận bắt được", `${a.caught} / ${a.fraud}`, "recall " + pct(a.recall)],
      ["Precision", pct(a.precision), `${a.false_alerts} cảnh báo nhầm`],
      ["Tiền gian lận bắt được", pct(a.amount_recall), "trên tổng " + Math.round(a.fraud_amount).toLocaleString("vi-VN")],
    ].map(([l, v, s]) => `<div class="tile"><div class="tile-head"><span class="label">${l}</span></div><div class="value">${v}</div><div class="sub">${s}</div></div>`).join("");
    $("#eval-body").innerHTML = Object.entries(d.by_product).map(([p, s]) =>
      `<tr><td>${esc(p)}</td><td class="num">${s.rows.toLocaleString("vi-VN")}</td><td class="num">${s.fraud}</td>` +
      `<td class="num">${pct(s.fraud / a.fraud)}</td><td class="num">${s.alerts}</td><td class="num">${pct(s.recall)}</td>` +
      `<td class="num">${pct(s.precision)}</td><td class="num">${pct(s.amount_recall)}</td></tr>`).join("");
  }
  async function loadEval() {
    const box = $("#eval"); if (!box) return;
    $("#eval-state").textContent = "Đang tính (lần đầu đọc dataset, khoảng 30 giây)…";
    const r = await fetch("/api/budget?pct=" + budget); const d = await r.json();
    if (!r.ok) { $("#eval-state").innerHTML = `<span class="err">${esc(d.error)}</span>`; return; }
    $("#eval-state").textContent = ""; drawEval(d);
  }
  function drawScored() {
    if (!scored) return;
    const rows = scored.rows; const n = rows.filter((r) => r.review).length;
    $("#scored-head").textContent = `${scored.summary.rows} giao dịch · ${n} cần duyệt ở ngân sách ${fmt(budget, 1)}% mỗi ngày · lần chấm ${scored.summary.execution_id}`;
    $("#scored-body").innerHTML = rows.slice(0, 50).map((r) =>
      `<tr class="${r.review ? "review" : ""}"><td>${r.id}</td><td class="num">${r.amount == null ? "–" : fmt(r.amount, 2)}</td>` +
      `<td class="num">${esc(r.product ?? "–")}</td><td class="num">${fmt(r.score)}</td><td class="num">${pct(r.prob)}</td>` +
      `<td class="num">${r.review ? "Chuyển duyệt" : "Cho qua"}</td></tr>`).join("");
  }
  async function loadScored(body) {
    const st = $("#scored-state");
    st.textContent = body ? "Đang chấm điểm…" : "";
    const r = body ? await fetch("/api/score?pct=" + budget, {method: "POST", body, headers: {"Content-Type": "text/csv"}})
                   : await fetch("/api/sample?pct=" + budget);
    const d = await r.json();
    if (!r.ok) { st.innerHTML = `<span class="err">${esc(d.error)}</span>`; return; }
    if (!d) { st.textContent = "Chưa có lần chấm nào: bấm 'Chạy Product 02'."; return; }
    st.textContent = ""; scored = d; drawScored();
  }
  let lastBody = null;
  document.querySelectorAll(".seg button").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".seg button").forEach((x) => x.classList.toggle("on", x === b));
    budget = parseFloat(b.dataset.pct); loadEval(); if ($("#scored")) loadScored(lastBody);
  }));
  const file = $("#upload");
  if (file) file.addEventListener("change", async () => {
    if (!file.files.length) return;
    lastBody = await file.files[0].arrayBuffer(); loadScored(lastBody);
  });
  if ($("#scored")) loadScored(null);
  loadEval();
})();
