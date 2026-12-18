import { apiFetch, escapeHtml, formatMoney, getCsrfToken, refreshIcons, showToast } from "../api.js";

const TIMELINE_STAGES = [
  "Request received",
  "Analysing finances",
  "Planning",
  "Agent execution",
  "Verification",
  "User approval",
  "Completed",
];

function renderTimelineHtml(timelineEvents = []) {
  const byStage = {};
  for (const ev of timelineEvents) {
    byStage[ev.stage] = ev;
  }

  return `
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:10px;margin:14px 0;">
      ${TIMELINE_STAGES.map((stage, idx) => {
        const ev = byStage[stage];
        const status = ev?.status || "pending";
        const isDone = status === "completed";
        const isSkipped = status === "skipped";
        const isFailed = status === "failed";
        const borderColor = isDone
          ? "rgba(16,185,129,0.55)"
          : isFailed
            ? "rgba(239,68,68,0.55)"
            : ev
              ? "rgba(6,182,212,0.55)"
              : "var(--border-subtle)";
        const badgeCls = isDone
          ? "badge-green"
          : isFailed
            ? "badge-red"
            : isSkipped
              ? "badge-blue"
              : ev
                ? "badge-amber"
                : "badge-purple";
        return `
          <div style="padding:11px;border-radius:12px;background:rgba(255,255,255,0.03);border:1px solid ${borderColor};">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:5px;">
              <span class="mono" style="font-size:0.7rem;color:var(--text-muted);">0${idx + 1}</span>
              <span class="badge ${badgeCls}" style="font-size:0.65rem;padding:2px 7px;">${escapeHtml(status)}</span>
            </div>
            <div style="font-weight:700;font-size:0.82rem;">${escapeHtml(stage)}</div>
            <div style="font-size:0.72rem;color:var(--text-secondary);margin-top:4px;">${escapeHtml(ev?.detail || "Waiting")}</div>
          </div>
        `;
      }).join("")}
    </div>
  `;
}

function renderProposalCardHtml(p) {
  const isPending = p.status === "pending";
  const badgeCls =
    p.status === "applied"
      ? "badge-green"
      : p.status === "rejected"
        ? "badge-amber"
        : p.status === "failed"
          ? "badge-red"
          : "badge-cyan";

  return `
    <div style="padding:14px;border-radius:12px;background:rgba(255,255,255,0.035);border:1px solid ${isPending ? "rgba(6,182,212,0.45)" : "var(--border-subtle)"};">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap;">
        <div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:5px;">
            <span class="badge badge-purple">${escapeHtml(p.agent_name)}</span>
            <span class="badge ${badgeCls}">${escapeHtml(p.status.toUpperCase())}</span>
          </div>
          <div style="font-weight:700;font-size:0.95rem;">${escapeHtml(p.title)}</div>
          <div style="font-size:0.82rem;color:var(--text-secondary);margin-top:4px;">${escapeHtml(p.rationale)}</div>
          ${p.execution_result ? `<div style="font-size:0.78rem;color:#6EE7B7;margin-top:6px;">Result: ${escapeHtml(p.execution_result)}</div>` : ""}
        </div>
        ${
          isPending
            ? `<div style="display:flex;gap:8px;flex-shrink:0;">
                <button class="btn btn-primary btn-sm prop-resolve-btn" data-id="${p.id}" data-decision="approve">
                  <i data-lucide="check"></i><span>Approve &amp; Apply</span>
                </button>
                <button class="btn btn-secondary btn-sm prop-resolve-btn" data-id="${p.id}" data-decision="reject">
                  <i data-lucide="x"></i><span>Reject</span>
                </button>
              </div>`
            : ""
        }
      </div>
    </div>
  `;
}

function bindProposalButtons(container, onResolved) {
  container.querySelectorAll(".prop-resolve-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.id;
      const decision = btn.dataset.decision;
      btn.disabled = true;
      try {
        const res = await apiFetch(`/api/agents/proposals/${id}/resolve`, {
          method: "POST",
          body: JSON.stringify({ decision }),
        });
        showToast(res.execution_result || `Proposal ${decision}d.`);
        await onResolved();
      } catch (err) {
        btn.disabled = false;
        showToast(err.message, true);
      }
    });
  });
}

export async function renderAutopilot(container, ctx) {
  const centre = await apiFetch("/api/agents/centre");
  const latestRun = (centre.runs || [])[0] || null;
  const pendingProps = centre.pending_proposals || [];

  const samplePrompts = [
    "Help me save ₹3,000 next month.",
    "I want to save ₹15,000 in five months.",
    "Audit my subscriptions and cut overspending.",
    "Analyse my last 30 days and suggest budget caps.",
  ];

  container.innerHTML = `
    <div class="glass-card glow-border" style="margin-bottom:18px;">
      <div class="card-title-row">
        <div>
          <span class="badge badge-cyan" style="margin-bottom:6px;">SIGNATURE AGENTIC FEATURE</span>
          <h2 style="font-size:1.5rem;">FINANCIAL AUTOPILOT</h2>
          <p style="color:var(--text-secondary);font-size:0.86rem;margin:4px 0 0;">
            Enter a financial goal or directive. The Central Orchestrator plans steps, dispatches specialized agents &amp; tools, verifies math, and requests your approval before changing any database record.
          </p>
        </div>
      </div>

      <div style="display:flex;gap:8px;flex-wrap:wrap;margin:14px 0;">
        ${samplePrompts.map((p) => `<button type="button" class="btn btn-secondary btn-sm ap-chip" data-q="${escapeHtml(p)}">${escapeHtml(p)}</button>`).join("")}
      </div>

      <form id="ap-form" style="display:flex;gap:10px;flex-wrap:wrap;">
        <input id="ap-input" type="text" class="form-control" style="flex:1;min-width:240px;" placeholder="e.g., Help me save ₹3,000 next month." required />
        <button id="ap-run-btn" type="submit" class="btn btn-primary">
          <i data-lucide="sparkles"></i><span>Run Autopilot</span>
        </button>
      </form>
    </div>

    <div id="ap-result-area"></div>

    <div class="glass-card" style="margin-top:18px;">
      <div class="card-title-row">
        <h3 class="card-title"><i data-lucide="check-square"></i><span>Pending Approval Queue (${pendingProps.length})</span></h3>
        <button class="btn btn-secondary btn-sm" id="ap-open-centre">Open Full AI Agent Centre</button>
      </div>
      <div id="ap-pending-list" style="display:flex;flex-direction:column;gap:12px;">
        ${
          pendingProps.length
            ? pendingProps.map(renderProposalCardHtml).join("")
            : `<div class="empty-state" style="padding:20px;">No pending proposals waiting for approval. Run Financial Autopilot above to generate an action plan.</div>`
        }
      </div>
    </div>
  `;
  refreshIcons();

  function renderRunPanel(run) {
    const area = document.getElementById("ap-result-area");
    if (!run) {
      area.innerHTML = "";
      return;
    }
    area.innerHTML = `
      <div class="glass-card">
        <div class="card-title-row">
          <div>
            <h3 class="card-title"><i data-lucide="git-branch"></i><span>Orchestrator Action Timeline (Run #${run.id})</span></h3>
            <div style="font-size:0.8rem;color:var(--text-secondary);margin-top:2px;">Directive: "${escapeHtml(run.user_request)}"</div>
          </div>
          <span class="badge ${run.status === "completed" ? "badge-green" : run.status === "awaiting_approval" ? "badge-amber" : "badge-cyan"}">${escapeHtml(run.status)}</span>
        </div>

        ${renderTimelineHtml(run.timeline)}

        <div style="padding:14px;border-radius:12px;background:rgba(139,92,246,0.09);border:1px solid rgba(139,92,246,0.3);margin-bottom:16px;white-space:pre-wrap;font-size:0.9rem;">
          <strong style="display:block;color:#C4B5FD;margin-bottom:4px;">Verified Orchestrator Briefing (${escapeHtml(run.engine_mode)})</strong>
          ${escapeHtml(run.summary)}
        </div>

        ${
          (run.proposals || []).length
            ? `<div style="margin-bottom:16px;">
                <h4 style="margin-bottom:10px;font-size:0.95rem;">Run Proposals Requiring Decision</h4>
                <div style="display:flex;flex-direction:column;gap:10px;">
                  ${run.proposals.map(renderProposalCardHtml).join("")}
                </div>
              </div>`
            : ""
        }

        <h4 style="margin-bottom:10px;font-size:0.95rem;">Agent Execution &amp; Tool Trace (${(run.steps || []).length} steps)</h4>
        <div class="table-wrap">
          <table class="nx-table">
            <thead><tr><th>#</th><th>Agent</th><th>Task</th><th>Tool Used</th><th>Status</th><th style="text-align:right;">Time</th></tr></thead>
            <tbody>
              ${(run.steps || [])
                .map(
                  (s) => `
                <tr>
                  <td class="mono">${s.step_order}</td>
                  <td><span class="badge badge-purple">${escapeHtml(s.agent_name)}</span></td>
                  <td>${escapeHtml(s.task_desc)}</td>
                  <td class="mono" style="font-size:0.78rem;color:var(--cyan);">${escapeHtml(s.tool_name)}</td>
                  <td><span class="badge badge-green">${escapeHtml(s.status)}</span></td>
                  <td class="mono" style="text-align:right;">${s.duration_ms} ms</td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
    refreshIcons();
    bindProposalButtons(area, () => ctx.reloadCurrentView());
  }

  if (latestRun) {
    renderRunPanel(latestRun);
  }
  bindProposalButtons(document.getElementById("ap-pending-list"), () => ctx.reloadCurrentView());

  document.getElementById("ap-open-centre").addEventListener("click", () => ctx.navigate("agent-centre"));

  container.querySelectorAll(".ap-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.getElementById("ap-input").value = chip.dataset.q;
    });
  });

  document.getElementById("ap-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const reqText = document.getElementById("ap-input").value.trim();
    const btn = document.getElementById("ap-run-btn");
    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader"></i><span>Orchestrating Agents...</span>`;
    refreshIcons();

    try {
      const res = await apiFetch("/api/agents/autopilot", {
        method: "POST",
        body: JSON.stringify({ request: reqText }),
      });
      showToast("Financial Autopilot completed analysis.");
      await renderAutopilot(container, ctx);
    } catch (err) {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="sparkles"></i><span>Run Autopilot</span>`;
      refreshIcons();
      showToast(err.message, true);
    }
  });
}

export async function renderAgentCentre(container, ctx) {
  const data = await apiFetch("/api/agents/centre");
  const catalog = data.catalog || [];
  const runs = data.runs || [];
  const proposals = data.all_proposals || [];

  container.innerHTML = `
    <div class="info-banner">
      <div>
        <strong>Agent Safety &amp; Control:</strong> Every agent operates under least-privilege tool allowlists, strictly isolated to your account, with a max-step loop cap and zero silent mutations.
      </div>
      <button class="btn btn-primary btn-sm" id="ac-goto-ap">Launch Financial Autopilot</button>
    </div>

    <div class="glass-card" style="margin-bottom:18px;">
      <div class="card-title-row">
        <h3 class="card-title"><i data-lucide="cpu"></i><span>Specialized AI Agent Architecture (${catalog.length} Agents)</span></h3>
      </div>
      <div class="grid-3">
        ${catalog
          .map(
            (ag) => `
          <div style="padding:14px;border-radius:12px;background:rgba(255,255,255,0.03);border:1px solid var(--border-subtle);">
            <span class="badge badge-cyan" style="margin-bottom:6px;">${escapeHtml(ag.code)}</span>
            <h4 style="font-size:0.95rem;margin-bottom:4px;">${escapeHtml(ag.name)}</h4>
            <p style="font-size:0.8rem;color:var(--text-secondary);margin:0 0 8px;">${escapeHtml(ag.focus)}</p>
            <div style="font-size:0.72rem;color:var(--text-muted);" class="mono">
              Permitted Tools: ${ag.tools.map((t) => escapeHtml(t)).join(", ")}
            </div>
          </div>`
          )
          .join("")}
      </div>
    </div>

    <div class="glass-card" style="margin-bottom:18px;">
      <div class="card-title-row">
        <h3 class="card-title"><i data-lucide="check-circle-2"></i><span>Approval Queue &amp; Decision History (${proposals.length})</span></h3>
      </div>
      <div id="ac-proposals" style="display:flex;flex-direction:column;gap:10px;">
        ${
          proposals.length
            ? proposals.map(renderProposalCardHtml).join("")
            : `<div class="empty-state" style="padding:20px;">No agent proposals logged yet.</div>`
        }
      </div>
    </div>

    <div class="glass-card">
      <div class="card-title-row">
        <h3 class="card-title"><i data-lucide="activity"></i><span>Agent Activity Log (${runs.length} recent runs)</span></h3>
      </div>
      ${
        runs.length
          ? `<div style="display:flex;flex-direction:column;gap:12px;">
              ${runs
                .map(
                  (r) => `
                <div style="padding:14px;border-radius:12px;background:rgba(255,255,255,0.025);border:1px solid var(--border-subtle);">
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
                    <div>
                      <strong>Run #${r.id}</strong> &bull; <span class="badge badge-blue">${escapeHtml(r.trigger_type)}</span>
                      <span style="margin-left:8px;color:var(--text-secondary);font-size:0.84rem;">"${escapeHtml(r.user_request)}"</span>
                    </div>
                    <span class="badge ${r.status === "completed" ? "badge-green" : r.status === "awaiting_approval" ? "badge-amber" : "badge-red"}">${escapeHtml(r.status)}</span>
                  </div>
                  <div style="font-size:0.82rem;color:var(--text-secondary);margin-bottom:8px;">${escapeHtml(r.summary)}</div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;">
                    ${(r.steps || [])
                      .map(
                        (s) => `<span class="badge badge-purple" style="font-size:0.7rem;">${escapeHtml(s.agent_name)}: ${escapeHtml(s.tool_name)} (${s.duration_ms}ms)</span>`
                      )
                      .join("")}
                  </div>
                </div>`
                )
                .join("")}
            </div>`
          : `<div class="empty-state">No agent executions recorded yet.</div>`
      }
    </div>
  `;
  refreshIcons();
  document.getElementById("ac-goto-ap").addEventListener("click", () => ctx.navigate("autopilot"));
  bindProposalButtons(document.getElementById("ac-proposals"), () => ctx.reloadCurrentView());
}

export async function renderReceiptScanner(container, ctx) {
  const bootstrap = window.NEXORA_BOOTSTRAP;
  const c = ctx.currentCurrency;

  container.innerHTML = `
    <div class="grid-sidebar-main">
      <div class="glass-card glow-border">
        <div class="card-title-row">
          <h3 class="card-title"><i data-lucide="scan-line"></i><span>Agent F: Receipt Intelligence</span></h3>
        </div>
        <p style="font-size:0.84rem;color:var(--text-secondary);margin-top:0;">
          Upload a receipt image (PNG, JPG, WEBP, BMP) for OCR extraction. Nothing is saved until you review and confirm the extracted details.
        </p>
        <form id="rc-scan-form" style="display:flex;flex-direction:column;gap:12px;">
          <div class="form-group">
            <label class="form-label" for="rc-file">Receipt Image File</label>
            <input id="rc-file" type="file" accept=".png,.jpg,.jpeg,.webp,.bmp,.txt" class="form-control" />
          </div>
          <div id="rc-preview-wrap" style="display:none;border-radius:12px;overflow:hidden;border:1px solid var(--border-subtle);max-height:220px;">
            <img id="rc-preview-img" alt="Receipt Preview" style="width:100%;max-height:220px;object-fit:contain;background:#08090D;" />
          </div>
          <div class="form-group">
            <label class="form-label" for="rc-ocr-text">Or Paste Receipt Text (Optional OCR Test Input)</label>
            <textarea id="rc-ocr-text" rows="4" class="form-control" placeholder="e.g., Swiggy Instamart\nDate: 2026-12-17\nTotal Paid via UPI: ₹485.00"></textarea>
          </div>
          <button id="rc-scan-btn" type="submit" class="btn btn-primary">
            <i data-lucide="scan"></i><span>Extract Receipt Details</span>
          </button>
        </form>
      </div>

      <div class="glass-card">
        <div class="card-title-row">
          <h3 class="card-title"><i data-lucide="file-check-2"></i><span>Verification &amp; Confirmation</span></h3>
          <span id="rc-engine-badge" class="badge badge-purple">Awaiting Scan</span>
        </div>

        <form id="rc-confirm-form" style="display:flex;flex-direction:column;gap:12px;">
          <input type="hidden" id="rc-run-id" value="" />
          <div class="grid-2" style="gap:12px;">
            <div class="form-group">
              <label class="form-label" for="rc-merchant">Merchant / Notes</label>
              <input id="rc-merchant" type="text" class="form-control" placeholder="Merchant name" required />
            </div>
            <div class="form-group">
              <label class="form-label" for="rc-date">Receipt Date</label>
              <input id="rc-date" type="date" class="form-control" value="${new Date().toISOString().slice(0, 10)}" required />
            </div>
          </div>
          <div class="grid-2" style="gap:12px;">
            <div class="form-group">
              <label class="form-label" for="rc-amount">Total Amount</label>
              <input id="rc-amount" type="number" step="0.01" min="0.01" class="form-control" placeholder="0.00" required />
            </div>
            <div class="form-group">
              <label class="form-label" for="rc-currency">Currency</label>
              <select id="rc-currency" class="form-control">
                ${Object.keys(bootstrap.currencies)
                  .map((cd) => `<option value="${cd}" ${cd === c ? "selected" : ""}>${cd}</option>`)
                  .join("")}
              </select>
            </div>
          </div>
          <div class="grid-2" style="gap:12px;">
            <div class="form-group">
              <label class="form-label" for="rc-category">Suggested Category</label>
              <select id="rc-category" class="form-control">
                ${bootstrap.expenseCategories.map((cat) => `<option value="${cat}">${cat}</option>`).join("")}
              </select>
            </div>
            <div class="form-group">
              <label class="form-label" for="rc-method">Payment Method</label>
              <select id="rc-method" class="form-control">
                ${bootstrap.paymentMethods.map((pm) => `<option value="${pm}">${pm}</option>`).join("")}
              </select>
            </div>
          </div>
          <div id="rc-cat-reason" style="font-size:0.8rem;color:var(--cyan);"></div>
          <div class="form-group">
            <label class="form-label">Raw OCR Output</label>
            <pre id="rc-raw-out" style="margin:0;padding:10px;border-radius:10px;background:rgba(0,0,0,0.35);border:1px solid var(--border-subtle);max-height:130px;overflow-y:auto;font-size:0.78rem;color:var(--text-secondary);white-space:pre-wrap;">No receipt scanned yet.</pre>
          </div>
          <button type="submit" class="btn btn-primary">
            <i data-lucide="check-circle"></i><span>Confirm &amp; Save Expense</span>
          </button>
        </form>
      </div>
    </div>
  `;
  refreshIcons();

  document.getElementById("rc-file").addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    const wrap = document.getElementById("rc-preview-wrap");
    const img = document.getElementById("rc-preview-img");
    if (file && file.type.startsWith("image/")) {
      img.src = URL.createObjectURL(file);
      wrap.style.display = "block";
    } else {
      wrap.style.display = "none";
    }
  });

  document.getElementById("rc-scan-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fileInput = document.getElementById("rc-file");
    const ocrText = document.getElementById("rc-ocr-text").value.trim();
    const formData = new FormData();
    if (fileInput.files?.[0]) {
      formData.append("file", fileInput.files[0]);
    }
    if (ocrText) {
      formData.append("ocr_text", ocrText);
    }

    const scanBtn = document.getElementById("rc-scan-btn");
    scanBtn.disabled = true;

    try {
      const resp = await fetch("/api/agents/receipt/scan", {
        method: "POST",
        headers: { "X-CSRF-Token": getCsrfToken() },
        body: formData,
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "Scan failed.");

      const ext = data.extracted;
      document.getElementById("rc-run-id").value = data.run_id || "";
      document.getElementById("rc-engine-badge").textContent = `OCR: ${data.ocr_engine}`;
      document.getElementById("rc-merchant").value = ext.merchant || "";
      document.getElementById("rc-amount").value = ext.amount || "";
      document.getElementById("rc-currency").value = ext.currency || c;
      document.getElementById("rc-date").value = ext.tx_date || new Date().toISOString().slice(0, 10);
      document.getElementById("rc-category").value = ext.suggested_category || "Other";
      document.getElementById("rc-method").value = ext.payment_method || "UPI";
      document.getElementById("rc-cat-reason").textContent = `Agent Rationale: ${ext.category_reason}`;
      document.getElementById("rc-raw-out").textContent = data.raw_text || "(No text extracted — please verify fields manually.)";
      showToast(data.message);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      scanBtn.disabled = false;
    }
  });

  document.getElementById("rc-confirm-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/agents/receipt/confirm", {
        method: "POST",
        body: JSON.stringify({
          run_id: document.getElementById("rc-run-id").value || null,
          notes: document.getElementById("rc-merchant").value.trim(),
          amount: Number(document.getElementById("rc-amount").value),
          currency: document.getElementById("rc-currency").value,
          tx_date: document.getElementById("rc-date").value,
          category: document.getElementById("rc-category").value,
          payment_method: document.getElementById("rc-method").value,
        }),
      });
      showToast("Verified receipt saved to Transactions!");
      ctx.navigate("transactions");
    } catch (err) {
      showToast(err.message, true);
    }
  });
}
