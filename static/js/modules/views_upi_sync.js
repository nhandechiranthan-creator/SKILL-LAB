import { apiFetch, escapeHtml, formatMoney, getCsrfToken, refreshIcons, showToast } from "../api.js";
import { PALETTE, renderChart } from "../charts.js";

const APP_CARDS = [
  { id: "Google Pay", short: "GPay", color: "#3B82F6", subtitle: "CSV / XLSX / PDF export" },
  { id: "PhonePe", short: "Pe", color: "#8B5CF6", subtitle: "Statement upload" },
  { id: "Paytm", short: "Paytm", color: "#06B6D4", subtitle: "Passbook / statement" },
  { id: "Other UPI", short: "UPI", color: "#EC4899", subtitle: "BHIM / Cred / Amazon Pay" },
  { id: "Bank Statement", short: "Bank", color: "#10B981", subtitle: "Savings / Current export" },
];

export async function renderUpiSync(container, ctx) {
  const bootstrap = window.NEXORA_BOOTSTRAP;
  const overview = await apiFetch("/api/upi-sync/overview");
  let activeBatch = overview.latest_batch || null;
  let selectedApp = activeBatch?.source_app || "Google Pay";
  let selectedFile = null;

  container.innerHTML = `
    <div class="info-banner" style="background:rgba(139,92,246,0.11);border-color:rgba(139,92,246,0.35);">
      <div>
        <strong>Privacy-First Statement Import:</strong> Smart UPI Sync imports exported <strong>CSV, XLSX, or text PDF</strong> statements only.
        We never request UPI PINs, OTPs, CVVs, or banking passwords, never scrape apps, and automatically mask full bank account numbers.
      </div>
      <a href="/api/upi-sync/sample-csv" class="btn btn-secondary btn-sm">
        <i data-lucide="download"></i><span>Sample UPI CSV</span>
      </a>
    </div>

    <div class="glass-card glow-border" style="margin-bottom:18px;">
      <div class="card-title-row">
        <h3 class="card-title"><i data-lucide="smartphone"></i><span>1. Select Payment App or Bank Source</span></h3>
        <span class="badge badge-cyan">Authorized Statement Import</span>
      </div>

      <div id="upi-app-grid" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-bottom:18px;">
        ${APP_CARDS.map(
          (a) => `
          <button type="button" class="upi-app-card" data-app="${a.id}" style="text-align:left;padding:12px;border-radius:12px;background:${a.id === selectedApp ? "rgba(139,92,246,0.22)" : "rgba(255,255,255,0.03)"};border:1px solid ${a.id === selectedApp ? "var(--cyan)" : "var(--border-subtle)"};color:var(--text-primary);cursor:pointer;display:flex;align-items:center;gap:10px;transition:all 0.2s ease;">
            <span style="width:34px;height:34px;border-radius:10px;background:${a.color};display:flex;align-items:center;justify-content:center;font-weight:800;font-size:0.78rem;color:#fff;flex-shrink:0;">${a.short}</span>
            <span style="min-width:0;">
              <span style="display:block;font-weight:700;font-size:0.86rem;">${a.id}</span>
              <span style="display:block;font-size:0.72rem;color:var(--text-secondary);">${a.subtitle}</span>
            </span>
          </button>`
        ).join("")}
      </div>

      <div id="upi-dropzone" style="border:2px dashed rgba(6,182,212,0.45);border-radius:16px;padding:28px 18px;text-align:center;background:rgba(8,9,13,0.55);cursor:pointer;transition:all 0.2s ease;">
        <input id="upi-file-input" type="file" accept=".csv,.xlsx,.pdf" style="display:none;" />
        <i data-lucide="upload-cloud" style="width:34px;height:34px;color:var(--cyan);margin-bottom:8px;"></i>
        <div style="font-weight:700;font-size:1rem;margin-bottom:4px;">Drag &amp; drop your statement here, or click to browse</div>
        <div id="upi-file-label" style="font-size:0.83rem;color:var(--text-secondary);">Supported formats: CSV, XLSX, PDF (text-based) &bull; Max 5 MB</div>
      </div>

      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-top:14px;">
        <label style="display:flex;align-items:center;gap:8px;font-size:0.82rem;color:var(--text-secondary);cursor:pointer;">
          <input id="upi-ai-consent" type="checkbox" />
          <span>Optional AI Consent: Allow anonymized merchant descriptions to be analyzed by configured AI API (otherwise uses Rule-Based Intelligence).</span>
        </label>
        <button id="upi-parse-btn" type="button" class="btn btn-primary">
          <i data-lucide="sparkles"></i><span>Analyze &amp; Preview Statement</span>
        </button>
      </div>

      <div id="upi-progress-wrap" style="display:none;margin-top:14px;">
        <div style="display:flex;justify-content:space-between;font-size:0.78rem;color:var(--cyan);margin-bottom:6px;">
          <span id="upi-progress-text">Validating file &amp; running Expense Intelligence Agent...</span>
          <span id="upi-progress-pct" class="mono">45%</span>
        </div>
        <div class="progress-track"><div id="upi-progress-bar" class="progress-fill" style="width:45%;"></div></div>
      </div>
    </div>

    <div id="upi-batch-workspace"></div>

    <div class="glass-card" style="margin-top:18px;">
      <div class="card-title-row">
        <h3 class="card-title"><i data-lucide="history"></i><span>Import Audit History Timeline</span></h3>
        <span class="badge badge-purple">${(overview.history || []).length} Batches</span>
      </div>
      <div id="upi-history-area"></div>
    </div>
  `;
  refreshIcons();

  function renderHistory(historyList) {
    const el = document.getElementById("upi-history-area");
    if (!historyList || !historyList.length) {
      el.innerHTML = `<div class="empty-state" style="padding:20px;">No statement imports recorded yet. Upload a CSV, XLSX, or PDF statement above to begin.</div>`;
      return;
    }
    el.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:10px;">
        ${historyList
          .map(
            (b) => `
          <div style="padding:12px 14px;border-radius:12px;background:rgba(255,255,255,0.03);border:1px solid var(--border-subtle);display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
            <div>
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                <strong>${escapeHtml(b.source_app)}</strong>
                <span class="badge badge-blue">${escapeHtml(b.file_format)}</span>
                <span class="badge ${b.status === "confirmed" ? "badge-green" : b.status === "preview" ? "badge-amber" : "badge-red"}">${escapeHtml(b.status.toUpperCase())}</span>
                <span style="font-size:0.8rem;color:var(--text-secondary);">${escapeHtml(b.filename)}</span>
              </div>
              <div style="font-size:0.78rem;color:var(--text-muted);margin-top:4px;">
                Detected: ${b.total_detected} &bull; Imported: ${b.imported_count} &bull; Duplicates flagged: ${b.duplicate_count} &bull; ${escapeHtml(b.created_at)}
              </div>
            </div>
            <button type="button" class="btn btn-secondary btn-sm upi-inspect-btn" data-id="${b.id}">Inspect Batch</button>
          </div>`
          )
          .join("")}
      </div>
    `;
    el.querySelectorAll(".upi-inspect-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const res = await apiFetch(`/api/upi-sync/batches/${btn.dataset.id}`);
        activeBatch = res.batch;
        renderBatchWorkspace(activeBatch);
      });
    });
  }

  function renderBatchWorkspace(batch) {
    const ws = document.getElementById("upi-batch-workspace");
    if (!batch) {
      ws.innerHTML = "";
      return;
    }

    const an = batch.analytics || {};
    const items = batch.items || [];
    const isPreview = batch.status === "preview";
    const catDist = an.category_distribution || [];
    const extWarnings = an.extraction_warnings || [];

    const warningsBanner = extWarnings.length
      ? `<div class="info-banner" style="background:rgba(245,158,11,0.12);border-color:rgba(245,158,11,0.4);color:#FDE68A;margin-bottom:16px;">
          <div>
            <strong>PDF Extraction Notices (${extWarnings.length}):</strong>
            <ul style="margin:6px 0 0 18px;padding:0;font-size:0.8rem;">
              ${extWarnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("")}
            </ul>
          </div>
        </div>`
      : "";

    ws.innerHTML = `
      ${warningsBanner}
      <div class="kpi-grid">
        <div class="glass-card kpi-card"><div class="kpi-header"><span>Detected</span></div><div class="kpi-value">${batch.total_detected}</div><div class="kpi-foot">${escapeHtml(batch.source_app)} (${escapeHtml(batch.file_format)})</div></div>
        <div class="glass-card kpi-card"><div class="kpi-header"><span>Debit / Expense</span></div><div class="kpi-value" style="color:#F9A8D4;">${batch.debit_count}</div></div>
        <div class="glass-card kpi-card"><div class="kpi-header"><span>Credit / Income</span></div><div class="kpi-value" style="color:#6EE7B7;">${batch.credit_count}</div></div>
        <div class="glass-card kpi-card"><div class="kpi-header"><span>Imported</span></div><div class="kpi-value" style="color:#67E8F9;">${batch.imported_count}</div><div class="kpi-foot">Status: ${escapeHtml(batch.status.toUpperCase())}</div></div>
        <div class="glass-card kpi-card"><div class="kpi-header"><span>Potential Duplicates</span></div><div class="kpi-value" style="color:#FCD34D;">${batch.duplicate_count}</div></div>
        <div class="glass-card kpi-card"><div class="kpi-header"><span>Manual Review</span></div><div class="kpi-value">${batch.manual_review_count}</div></div>
      </div>

      <div class="grid-2" style="margin-bottom:18px;">
        <div class="glass-card">
          <div class="card-title-row">
            <h3 class="card-title"><i data-lucide="pie-chart"></i><span>Statement Category Distribution</span></h3>
            <span class="badge badge-purple">${escapeHtml(an.ai_mode_label || batch.ai_mode)}</span>
          </div>
          <div class="chart-box"><canvas id="upi-cat-chart"></canvas></div>
        </div>

        <div class="glass-card">
          <div class="card-title-row">
            <h3 class="card-title"><i data-lucide="brain"></i><span>Expense Intelligence Findings</span></h3>
          </div>
          <div style="display:flex;flex-direction:column;gap:10px;font-size:0.84rem;">
            <div>
              <strong style="color:var(--cyan);">Frequent Merchants:</strong>
              ${(an.frequent_merchants || []).length ? an.frequent_merchants.map((m) => `<span class="badge badge-blue" style="margin:3px 4px 0 0;">${escapeHtml(m.merchant)} (${m.count}x &bull; ${formatMoney(m.total_amount, "INR")})</span>`).join("") : "<span style='color:var(--text-muted);'>None repeated</span>"}
            </div>
            <div>
              <strong style="color:#C4B5FD;">Recurring Payments:</strong>
              ${(an.recurring_payments || []).length ? an.recurring_payments.map((r) => `<span class="badge badge-purple" style="margin:3px 4px 0 0;">${escapeHtml(r.merchant)} (${r.occurrences}x)</span>`).join("") : "<span style='color:var(--text-muted);'>No recurring pairs detected in this statement</span>"}
            </div>
            <div>
              <strong style="color:#F9A8D4;">Unusual Spending Spikes:</strong>
              ${(an.unusual_spending || []).length ? an.unusual_spending.map((u) => `<div style="color:#FECACA;margin-top:3px;">&bull; ${escapeHtml(u.merchant)} on ${u.date}: ${formatMoney(u.amount, "INR")} (above baseline ${formatMoney(u.cutoff, "INR")})</div>`).join("") : "<span style='color:var(--text-muted);'>No statistical outliers</span>"}
            </div>
            <div>
              <strong style="color:#6EE7B7;">Savings Opportunities:</strong>
              ${(an.savings_opportunities || []).length ? an.savings_opportunities.map((s) => `<div style="color:var(--text-secondary);margin-top:3px;">&bull; ${escapeHtml(s)}</div>`).join("") : "<span style='color:var(--text-muted);'>Add more debit rows to compute savings tips</span>"}
            </div>
          </div>
        </div>
      </div>

      <div class="glass-card">
        <div class="card-title-row">
          <div>
            <h3 class="card-title"><i data-lucide="table"></i><span>Transaction Preview &amp; Duplicate Review (${items.length} rows)</span></h3>
            <div style="font-size:0.78rem;color:var(--text-secondary);margin-top:2px;">
              ${isPreview ? "Review categories and suspected duplicates below, then confirm to save selected transactions to your ledger." : escapeHtml(batch.audit_notes)}
            </div>
          </div>
          ${
            isPreview
              ? `<div style="display:flex;gap:8px;flex-wrap:wrap;">
                  <button type="button" id="upi-cancel-btn" class="btn btn-secondary btn-sm">Reject Batch</button>
                  <button type="button" id="upi-confirm-btn" class="btn btn-primary btn-sm"><i data-lucide="check"></i><span>Confirm &amp; Import Selected</span></button>
                </div>`
              : `<span class="badge ${batch.status === "confirmed" ? "badge-green" : "badge-red"}">${escapeHtml(batch.status.toUpperCase())}</span>`
          }
        </div>

        <div class="table-wrap">
          <table class="nx-table">
            <thead>
              <tr>
                <th>Import</th>
                <th>Date</th>
                <th>Type</th>
                <th>Merchant &amp; Description</th>
                <th>Category</th>
                <th>Intelligence &amp; Duplicate Check</th>
                <th style="text-align:right;">Amount</th>
              </tr>
            </thead>
            <tbody>
              ${items
                .map((it) => {
                  const cats = it.tx_type === "income" ? bootstrap.incomeCategories : bootstrap.expenseCategories;
                  const checked = it.decision === "import" || it.decision === "imported";
                  return `
                    <tr data-item-id="${it.id}" style="${it.is_duplicate ? "background:rgba(245,158,11,0.06);" : ""}">
                      <td>
                        ${
                          isPreview
                            ? `<input type="checkbox" class="upi-row-chk" data-id="${it.id}" ${checked ? "checked" : ""} />`
                            : `<span class="badge ${it.decision === "imported" ? "badge-green" : "badge-amber"}">${escapeHtml(it.decision)}</span>`
                        }
                      </td>
                      <td class="mono" style="font-size:0.78rem;">${escapeHtml(it.tx_date)}</td>
                      <td>
                        ${
                          isPreview
                            ? `<select class="form-control upi-row-type" data-id="${it.id}" style="min-width:96px;padding:5px 6px;font-size:0.78rem;">
                                <option value="expense" ${it.tx_type === "expense" ? "selected" : ""}>DEBIT</option>
                                <option value="income" ${it.tx_type === "income" ? "selected" : ""}>CREDIT</option>
                              </select>`
                            : `<span class="badge ${it.tx_type === "income" ? "badge-green" : "badge-pink"}">
                                ${it.tx_type === "income" ? "CREDIT" : "DEBIT"}
                              </span>`
                        }
                      </td>
                      <td>
                        <div style="font-weight:600;">${escapeHtml(it.merchant)}</div>
                        <div style="font-size:0.75rem;color:var(--text-muted);">${escapeHtml(it.description)}</div>
                        ${it.tx_reference ? `<div class="mono" style="font-size:0.7rem;color:var(--cyan);">Ref: ${escapeHtml(it.tx_reference)}</div>` : ""}
                      </td>
                      <td>
                        ${
                          isPreview
                            ? `<select class="form-control upi-row-cat" data-id="${it.id}" style="min-width:135px;padding:6px 8px;font-size:0.82rem;">
                                ${cats.map((c) => `<option value="${c}" ${c === it.chosen_category ? "selected" : ""}>${c}</option>`).join("")}
                              </select>`
                            : `<span class="badge badge-purple">${escapeHtml(it.chosen_category)}</span>`
                        }
                      </td>
                      <td style="font-size:0.76rem;max-width:260px;">
                        <span class="badge ${it.ai_engine_mode === "rule_based" ? "badge-cyan" : "badge-green"}" style="font-size:0.66rem;margin-bottom:3px;">
                          ${it.ai_engine_mode === "rule_based" ? "Rule-Based" : "AI Enhanced"}
                        </span>
                        ${it.needs_review && !it.is_duplicate ? `<span class="badge badge-amber" style="font-size:0.66rem;margin-left:4px;">Manual Review</span>` : ""}
                        <div style="color:var(--text-secondary);">${escapeHtml(it.ai_explanation)}</div>
                        ${
                          it.needs_review && it.review_reason && !it.is_duplicate
                            ? `<div style="color:#FDE68A;margin-top:3px;font-size:0.72rem;">&#9432; ${escapeHtml(it.review_reason)}</div>`
                            : ""
                        }
                        ${
                          it.is_duplicate
                            ? `<div style="color:#FCD34D;margin-top:4px;font-weight:600;">&#9888; ${escapeHtml(it.duplicate_reason)}</div>`
                            : ""
                        }
                      </td>
                      <td class="mono" style="text-align:right;font-weight:700;color:${it.tx_type === "income" ? "#6EE7B7" : "#F9A8D4"};">
                        ${it.tx_type === "income" ? "+" : "-"}${formatMoney(it.amount, it.currency)}
                      </td>
                    </tr>
                  `;
                })
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
    refreshIcons();

    renderChart("upi-cat-chart", {
      type: "doughnut",
      data: {
        labels: catDist.length ? catDist.map((x) => x.category) : ["No Expenses"],
        datasets: [
          {
            data: catDist.length ? catDist.map((x) => x.amount) : [1],
            backgroundColor: catDist.length ? catDist.map((_, i) => PALETTE[i % PALETTE.length]) : ["rgba(255,255,255,0.08)"],
            borderWidth: 0,
          },
        ],
      },
      options: { cutout: "64%" },
    });

    if (isPreview) {
      ws.querySelectorAll(".upi-row-type").forEach((sel) => {
        sel.addEventListener("change", () => {
          const catSel = ws.querySelector(`.upi-row-cat[data-id="${sel.dataset.id}"]`);
          if (!catSel) return;
          const list = sel.value === "income" ? bootstrap.incomeCategories : bootstrap.expenseCategories;
          catSel.innerHTML = list.map((c) => `<option value="${c}">${c}</option>`).join("");
        });
      });

      document.getElementById("upi-confirm-btn").addEventListener("click", async () => {
        const decisions = items.map((it) => {
          const chk = ws.querySelector(`.upi-row-chk[data-id="${it.id}"]`);
          const typeSel = ws.querySelector(`.upi-row-type[data-id="${it.id}"]`);
          const catSel = ws.querySelector(`.upi-row-cat[data-id="${it.id}"]`);
          return {
            id: it.id,
            decision: chk?.checked ? "import" : "skip",
            tx_type: typeSel?.value || it.tx_type,
            chosen_category: catSel?.value || it.chosen_category,
          };
        });

        try {
          const res = await apiFetch(`/api/upi-sync/batches/${batch.id}/confirm`, {
            method: "POST",
            body: JSON.stringify({ decisions }),
          });
          showToast(res.message);
          activeBatch = res.batch;
          const freshOv = await apiFetch("/api/upi-sync/overview");
          renderBatchWorkspace(activeBatch);
          renderHistory(freshOv.history);
        } catch (err) {
          showToast(err.message, true);
        }
      });

      document.getElementById("upi-cancel-btn").addEventListener("click", async () => {
        const res = await apiFetch(`/api/upi-sync/batches/${batch.id}/cancel`, { method: "POST" });
        showToast(res.message);
        activeBatch = res.batch;
        const freshOv = await apiFetch("/api/upi-sync/overview");
        renderBatchWorkspace(activeBatch);
        renderHistory(freshOv.history);
      });
    }
  }

  // App selector binding
  container.querySelectorAll(".upi-app-card").forEach((card) => {
    card.addEventListener("click", () => {
      selectedApp = card.dataset.app;
      container.querySelectorAll(".upi-app-card").forEach((c) => {
        const active = c.dataset.app === selectedApp;
        c.style.background = active ? "rgba(139,92,246,0.22)" : "rgba(255,255,255,0.03)";
        c.style.borderColor = active ? "var(--cyan)" : "var(--border-subtle)";
      });
    });
  });

  // Drag & Drop + File Input
  const dropzone = document.getElementById("upi-dropzone");
  const fileInput = document.getElementById("upi-file-input");
  const fileLabel = document.getElementById("upi-file-label");

  function setSelectedFile(file) {
    if (!file) return;
    selectedFile = file;
    fileLabel.innerHTML = `<strong style="color:var(--cyan);">${escapeHtml(file.name)}</strong> (${(file.size / 1024).toFixed(1)} KB ready)`;
  }

  dropzone.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => setSelectedFile(fileInput.files?.[0]));
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.style.background = "rgba(6,182,212,0.12)";
  });
  dropzone.addEventListener("dragleave", () => {
    dropzone.style.background = "rgba(8,9,13,0.55)";
  });
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.style.background = "rgba(8,9,13,0.55)";
    if (e.dataTransfer?.files?.[0]) {
      setSelectedFile(e.dataTransfer.files[0]);
    }
  });

  document.getElementById("upi-parse-btn").addEventListener("click", async () => {
    if (!selectedFile) {
      showToast("Please select or drop a CSV, XLSX, or PDF statement first.", true);
      return;
    }
    const progWrap = document.getElementById("upi-progress-wrap");
    const progBar = document.getElementById("upi-progress-bar");
    const progPct = document.getElementById("upi-progress-pct");
    progWrap.style.display = "block";
    progBar.style.width = "60%";
    progPct.textContent = "60%";

    const formData = new FormData();
    formData.append("file", selectedFile);
    formData.append("source_app", selectedApp);
    formData.append("ai_consent", document.getElementById("upi-ai-consent").checked ? "1" : "0");

    try {
      const resp = await fetch("/api/upi-sync/upload", {
        method: "POST",
        headers: { "X-CSRF-Token": getCsrfToken() },
        body: formData,
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "Upload failed.");

      progBar.style.width = "100%";
      progPct.textContent = "100%";
      showToast(data.message);
      activeBatch = data.batch;
      const freshOv = await apiFetch("/api/upi-sync/overview");
      renderBatchWorkspace(activeBatch);
      renderHistory(freshOv.history);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      setTimeout(() => {
        progWrap.style.display = "none";
      }, 700);
    }
  });

  renderBatchWorkspace(activeBatch);
  renderHistory(overview.history || []);
}
