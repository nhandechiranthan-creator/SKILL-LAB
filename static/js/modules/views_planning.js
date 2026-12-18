import { apiFetch, escapeHtml, formatMoney, refreshIcons, showToast } from "../api.js";

export async function renderMissions(container, ctx) {
  const res = await apiFetch("/api/goals");
  const c = res.reporting_currency;
  const goals = res.goals || [];
  const templates = ["Laptop", "College fees", "Travel", "Emergency fund", "Other"];

  container.innerHTML = `
    <div class="grid-sidebar-main">
      <div class="glass-card">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="target"></i><span>Launch Savings Mission</span></h3></div>
        <form id="goal-form" style="display:flex;flex-direction:column;gap:12px;">
          <div class="form-group">
            <label class="form-label" for="g-type">Mission Template</label>
            <select id="g-type" class="form-control">
              ${templates.map((t) => `<option value="${t}">${t}</option>`).join("")}
            </select>
          </div>
          <div class="form-group">
            <label class="form-label" for="g-title">Mission Title</label>
            <input id="g-title" type="text" class="form-control" placeholder="e.g., MacBook Pro / Tuition Fee" required />
          </div>
          <div class="form-group">
            <label class="form-label" for="g-target">Target Amount (${c})</label>
            <input id="g-target" type="number" step="0.01" min="1" class="form-control" placeholder="85000" required />
          </div>
          <div class="form-group">
            <label class="form-label" for="g-current">Current Savings (${c})</label>
            <input id="g-current" type="number" step="0.01" min="0" value="0" class="form-control" required />
          </div>
          <div class="form-group">
            <label class="form-label" for="g-monthly">Planned Monthly Contribution (${c})</label>
            <input id="g-monthly" type="number" step="0.01" min="0" value="5000" class="form-control" required />
          </div>
          <button type="submit" class="btn btn-primary">Create Mission</button>
        </form>
      </div>

      <div style="display:flex;flex-direction:column;gap:16px;">
        ${
          goals.length
            ? goals
                .map(
                  (g) => `
            <div class="glass-card">
              <div class="card-title-row">
                <div>
                  <span class="badge ${g.completed ? "badge-green" : "badge-purple"}" style="margin-bottom:5px;">${escapeHtml(g.goal_type)}</span>
                  <h3 class="card-title">${escapeHtml(g.title)}</h3>
                </div>
                <div style="display:flex;gap:8px;align-items:center;">
                  <button class="btn btn-secondary btn-sm goal-contrib-btn" data-id="${g.id}">+ Contribute</button>
                  <button class="btn-icon goal-del-btn" data-id="${g.id}" title="Delete Mission"><i data-lucide="trash-2" style="width:14px;height:14px;"></i></button>
                </div>
              </div>
              <div style="display:flex;justify-content:space-between;font-size:0.86rem;margin-bottom:8px;flex-wrap:wrap;gap:6px;">
                <span class="mono">${formatMoney(g.current_amount, c)} / ${formatMoney(g.target_amount, c)}</span>
                <strong style="color:#67E8F9;">${g.progress_percent}% Complete</strong>
              </div>
              <div class="progress-track" style="margin-bottom:10px;">
                <div class="progress-fill" style="width:${g.progress_percent}%;"></div>
              </div>
              <div style="display:flex;justify-content:space-between;font-size:0.78rem;color:var(--text-muted);flex-wrap:wrap;gap:8px;">
                <span>Monthly Pace: ${formatMoney(g.monthly_contribution, c)}/mo</span>
                <span>Remaining: ${formatMoney(g.remaining_amount, c)}</span>
                <span>Est. Completion: <strong style="color:var(--text-secondary);">${g.completed ? "Achieved!" : g.estimated_completion_date || "Set monthly contribution"}</strong></span>
              </div>
            </div>`
                )
                .join("")
            : `<div class="glass-card empty-state"><h3>No Savings Missions Yet</h3><p>Create a goal for a Laptop, College fees, Travel, or Emergency fund on the left.</p></div>`
        }
      </div>
    </div>
  `;
  refreshIcons();

  document.getElementById("goal-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/goals", {
        method: "POST",
        body: JSON.stringify({
          goal_type: document.getElementById("g-type").value,
          title: document.getElementById("g-title").value.trim(),
          target_amount: Number(document.getElementById("g-target").value),
          current_amount: Number(document.getElementById("g-current").value || 0),
          monthly_contribution: Number(document.getElementById("g-monthly").value || 0),
          currency: c,
        }),
      });
      showToast("Savings mission launched!");
      ctx.reloadCurrentView();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  container.querySelectorAll(".goal-contrib-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const val = prompt(`Enter contribution amount (${c}):`, "1000");
      if (!val) return;
      const amt = Number(val);
      if (!Number.isFinite(amt) || amt <= 0) {
        showToast("Enter a valid positive amount.", true);
        return;
      }
      try {
        await apiFetch(`/api/goals/${btn.dataset.id}/contribute`, {
          method: "POST",
          body: JSON.stringify({ amount: amt, currency: c }),
        });
        showToast("Contribution recorded!");
        ctx.reloadCurrentView();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });

  container.querySelectorAll(".goal-del-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Delete this savings mission?")) return;
      await apiFetch(`/api/goals/${btn.dataset.id}`, { method: "DELETE" });
      showToast("Mission deleted.");
      ctx.reloadCurrentView();
    });
  });
}

export async function renderCurrency(container, ctx) {
  const ratesBundle = await apiFetch("/api/currency/rates");
  const currencies = ratesBundle.supported_currencies;
  const codes = Object.keys(currencies);

  container.innerHTML = `
    <div class="info-banner" style="background:${ratesBundle.is_live ? "rgba(16,185,129,0.12)" : "rgba(245,158,11,0.12)"};border-color:${ratesBundle.is_live ? "rgba(16,185,129,0.35)" : "rgba(245,158,11,0.38)"};color:${ratesBundle.is_live ? "#A7F3D0" : "#FDE68A"};">
      <div>
        <strong>Exchange Rate Provenance:</strong> ${escapeHtml(ratesBundle.status_label)}
        ${ratesBundle.is_live ? "" : " &mdash; Cached/fallback rate shown transparently (not a live quote)."}
      </div>
      <button id="cc-refresh-btn" class="btn btn-secondary btn-sm"><i data-lucide="refresh-cw"></i><span>Refresh Live API</span></button>
    </div>

    <div class="grid-2" style="margin-bottom:18px;">
      <div class="glass-card glow-border">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="arrow-left-right"></i><span>Instant Currency Converter</span></h3></div>
        <div style="display:flex;flex-direction:column;gap:14px;">
          <div class="form-group">
            <label class="form-label" for="cc-amount">Amount</label>
            <input id="cc-amount" type="number" step="0.01" min="0" value="1000" class="form-control" />
          </div>
          <div class="grid-2" style="gap:12px;">
            <div class="form-group">
              <label class="form-label" for="cc-from">From</label>
              <select id="cc-from" class="form-control">
                ${codes.map((cd) => `<option value="${cd}" ${cd === "INR" ? "selected" : ""}>${cd} — ${escapeHtml(currencies[cd].name)}</option>`).join("")}
              </select>
            </div>
            <div class="form-group">
              <label class="form-label" for="cc-to">To</label>
              <select id="cc-to" class="form-control">
                ${codes.map((cd) => `<option value="${cd}" ${cd === "USD" ? "selected" : ""}>${cd} — ${escapeHtml(currencies[cd].name)}</option>`).join("")}
              </select>
            </div>
          </div>
          <div style="padding:18px;border-radius:14px;background:rgba(255,255,255,0.04);border:1px solid var(--border-glow);">
            <div style="font-size:0.78rem;color:var(--text-muted);">Converted Value</div>
            <div id="cc-result" style="font-size:1.8rem;font-weight:800;font-family:var(--font-display);color:#67E8F9;margin:4px 0;">—</div>
            <div id="cc-unit" class="mono" style="font-size:0.8rem;color:var(--text-secondary);">—</div>
          </div>
        </div>
      </div>

      <div class="glass-card">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="globe"></i><span>Supported Global Currencies (${codes.length})</span></h3></div>
        <div class="table-wrap" style="max-height:340px;overflow-y:auto;">
          <table class="nx-table">
            <thead><tr><th>Code</th><th>Currency</th><th style="text-align:right;">Per 1 USD</th></tr></thead>
            <tbody>
              ${codes
                .map(
                  (cd) => `<tr>
                    <td><strong>${cd}</strong></td>
                    <td>${escapeHtml(currencies[cd].name)}</td>
                    <td class="mono" style="text-align:right;">${Number(ratesBundle.rates[cd] || 0).toFixed(4)}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;
  refreshIcons();

  async function runConvert() {
    const res = await apiFetch("/api/currency/convert", {
      method: "POST",
      body: JSON.stringify({
        amount: Number(document.getElementById("cc-amount").value || 0),
        from_currency: document.getElementById("cc-from").value,
        to_currency: document.getElementById("cc-to").value,
      }),
    });
    document.getElementById("cc-result").textContent = formatMoney(res.converted_amount, res.to_currency);
    document.getElementById("cc-unit").textContent = `1 ${res.from_currency} = ${res.unit_rate} ${res.to_currency} (${res.is_live ? "Live" : "Cached"} @ ${res.fetched_at})`;
  }

  ["cc-amount", "cc-from", "cc-to"].forEach((id) => document.getElementById(id).addEventListener("input", runConvert));
  document.getElementById("cc-refresh-btn").addEventListener("click", async () => {
    const fresh = await apiFetch("/api/currency/rates?refresh=1");
    ctx.updateRateBadge(fresh);
    showToast(fresh.is_live ? "Live exchange rates updated!" : "Live API unreachable — using cached fallback rates.");
    ctx.reloadCurrentView();
  });

  await runConvert();
}

export async function renderAssistant(container) {
  const hist = await apiFetch("/api/ai/history");
  const status = hist.status;
  const messages = hist.messages || [];

  const quickPrompts = [
    "Where did my money go?",
    "What is my biggest expense?",
    "How much did I save?",
    "Which category increased?",
    "How can I improve my budget?",
  ];

  container.innerHTML = `
    <div class="glass-card chat-shell">
      <div class="card-title-row">
        <div>
          <h3 class="card-title"><i data-lucide="bot"></i><span>Expense Tracker AI Financial Assistant</span></h3>
          <div style="font-size:0.78rem;color:var(--text-secondary);margin-top:3px;">
            Engine: <span class="badge ${status.mode === "live_llm" ? "badge-green" : "badge-cyan"}">${escapeHtml(status.label)}</span>
          </div>
        </div>
        <button id="ai-clear-btn" class="btn btn-secondary btn-sm">Clear Chat</button>
      </div>

      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;">
        ${quickPrompts.map((p) => `<button class="btn btn-secondary btn-sm ai-chip" data-q="${escapeHtml(p)}">${escapeHtml(p)}</button>`).join("")}
      </div>

      <div id="ai-chat-box" class="chat-messages">
        ${
          messages.length
            ? messages
                .map(
                  (m) => `
              <div class="chat-bubble ${m.role}">
                ${m.role === "assistant" ? `<div style="font-size:0.7rem;color:var(--cyan);margin-bottom:4px;font-weight:600;">Expense Tracker AI (${escapeHtml(m.engine_mode)})</div>` : ""}
                <div>${escapeHtml(m.message).replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")}</div>
              </div>`
                )
                .join("")
            : `<div class="chat-bubble assistant">
                <div style="font-size:0.7rem;color:var(--cyan);margin-bottom:4px;font-weight:600;">Expense Tracker AI</div>
                <div>Ask me anything about your expenses, savings rate, category spikes, goals, or budget health. Every answer is computed from your real database records.</div>
              </div>`
        }
      </div>

      <form id="ai-form" style="display:flex;gap:10px;padding-top:12px;border-top:1px solid var(--border-subtle);">
        <input id="ai-input" type="text" class="form-control" placeholder="Ask about your finances..." required />
        <button type="submit" class="btn btn-primary"><i data-lucide="send"></i><span>Ask</span></button>
      </form>
    </div>
  `;
  refreshIcons();

  const chatBox = document.getElementById("ai-chat-box");
  chatBox.scrollTop = chatBox.scrollHeight;

  async function sendQuestion(q) {
    if (!q) return;
    const userDiv = document.createElement("div");
    userDiv.className = "chat-bubble user";
    userDiv.textContent = q;
    chatBox.appendChild(userDiv);
    chatBox.scrollTop = chatBox.scrollHeight;

    try {
      const res = await apiFetch("/api/ai/ask", {
        method: "POST",
        body: JSON.stringify({ question: q }),
      });
      const botDiv = document.createElement("div");
      botDiv.className = "chat-bubble assistant";
      botDiv.innerHTML = `<div style="font-size:0.7rem;color:var(--cyan);margin-bottom:4px;font-weight:600;">${escapeHtml(res.engine_label)}</div><div>${escapeHtml(res.answer).replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")}</div>`;
      chatBox.appendChild(botDiv);
      chatBox.scrollTop = chatBox.scrollHeight;
    } catch (err) {
      showToast(err.message, true);
    }
  }

  document.getElementById("ai-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = document.getElementById("ai-input");
    const q = input.value.trim();
    input.value = "";
    await sendQuestion(q);
  });

  container.querySelectorAll(".ai-chip").forEach((chip) => {
    chip.addEventListener("click", () => sendQuestion(chip.dataset.q));
  });

  document.getElementById("ai-clear-btn").addEventListener("click", async () => {
    await apiFetch("/api/ai/history", { method: "DELETE" });
    showToast("Chat history cleared.");
    chatBox.innerHTML = `<div class="chat-bubble assistant">Conversation cleared. Ask a new financial question anytime.</div>`;
  });
}

export async function renderReports(container) {
  const nowMonth = new Date().toISOString().slice(0, 7);
  const nowYear = nowMonth.slice(0, 4);

  container.innerHTML = `
    <div class="glass-card" style="margin-bottom:18px;">
      <div class="card-title-row">
        <h3 class="card-title"><i data-lucide="file-spreadsheet"></i><span>Financial Statements &amp; Exports</span></h3>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <a id="rep-csv-link" class="btn btn-secondary btn-sm" href="/api/reports/export/csv?period=monthly&ref=${nowMonth}">
            <i data-lucide="download"></i><span>Export CSV</span>
          </a>
          <a id="rep-pdf-link" class="btn btn-primary btn-sm" href="/api/reports/export/pdf?period=monthly&ref=${nowMonth}">
            <i data-lucide="file-text"></i><span>Export PDF</span>
          </a>
        </div>
      </div>

      <div style="display:flex;gap:12px;flex-wrap:wrap;align-items:flex-end;">
        <div class="form-group">
          <label class="form-label" for="rep-period">Report Period</label>
          <select id="rep-period" class="form-control">
            <option value="weekly">Weekly (Last 7 Days)</option>
            <option value="monthly" selected>Monthly Report</option>
            <option value="annual">Annual Report</option>
          </select>
        </div>
        <div id="rep-month-wrap" class="form-group">
          <label class="form-label" for="rep-month">Select Month</label>
          <input id="rep-month" type="month" value="${nowMonth}" class="form-control" />
        </div>
        <div id="rep-year-wrap" class="form-group" style="display:none;">
          <label class="form-label" for="rep-year">Select Year</label>
          <input id="rep-year" type="number" min="2000" max="2100" value="${nowYear}" class="form-control" />
        </div>
      </div>
    </div>

    <div id="rep-body"></div>
  `;
  refreshIcons();

  async function loadReport() {
    const period = document.getElementById("rep-period").value;
    document.getElementById("rep-month-wrap").style.display = period === "monthly" ? "flex" : "none";
    document.getElementById("rep-year-wrap").style.display = period === "annual" ? "flex" : "none";

    const ref = period === "monthly" ? document.getElementById("rep-month").value : period === "annual" ? document.getElementById("rep-year").value : "";
    const qs = `period=${encodeURIComponent(period)}&ref=${encodeURIComponent(ref)}`;
    document.getElementById("rep-csv-link").href = `/api/reports/export/csv?${qs}`;
    document.getElementById("rep-pdf-link").href = `/api/reports/export/pdf?${qs}`;

    const rep = await apiFetch(`/api/reports?${qs}`);
    const c = rep.reporting_currency;
    const s = rep.summary;

    document.getElementById("rep-body").innerHTML = `
      <div class="kpi-grid">
        <div class="glass-card kpi-card"><div class="kpi-header"><span>Period Window</span></div><div class="kpi-value" style="font-size:1.1rem;">${rep.start_date} &rarr; ${rep.end_date}</div><div class="kpi-foot">${rep.period.toUpperCase()}</div></div>
        <div class="glass-card kpi-card"><div class="kpi-header"><span>Total Income</span></div><div class="kpi-value" style="color:#6EE7B7;">${formatMoney(s.total_income, c)}</div></div>
        <div class="glass-card kpi-card"><div class="kpi-header"><span>Total Expenses</span></div><div class="kpi-value" style="color:#F9A8D4;">${formatMoney(s.total_expenses, c)}</div></div>
        <div class="glass-card kpi-card"><div class="kpi-header"><span>Net Savings</span></div><div class="kpi-value">${formatMoney(s.net_savings, c)}</div><div class="kpi-foot">Savings rate: ${s.savings_rate}%</div></div>
      </div>

      <div class="grid-2">
        <div class="glass-card">
          <div class="card-title-row"><h3 class="card-title"><span>Category Breakdown</span></h3></div>
          <div class="table-wrap">
            <table class="nx-table">
              <thead><tr><th>Category</th><th style="text-align:right;">Amount (${c})</th></tr></thead>
              <tbody>
                ${rep.category_breakdown.length ? rep.category_breakdown.map((x) => `<tr><td>${escapeHtml(x.category)}</td><td class="mono" style="text-align:right;">${formatMoney(x.amount, c)}</td></tr>`).join("") : `<tr><td colspan="2" class="empty-state">No expenses in this period.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
        <div class="glass-card">
          <div class="card-title-row"><h3 class="card-title"><span>Payment Method Summary</span></h3></div>
          <div class="table-wrap">
            <table class="nx-table">
              <thead><tr><th>Method</th><th style="text-align:right;">Amount (${c})</th></tr></thead>
              <tbody>
                ${rep.payment_breakdown.length ? rep.payment_breakdown.map((x) => `<tr><td>${escapeHtml(x.method)}</td><td class="mono" style="text-align:right;">${formatMoney(x.amount, c)}</td></tr>`).join("") : `<tr><td colspan="2" class="empty-state">No expenses in this period.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    `;
  }

  ["rep-period", "rep-month", "rep-year"].forEach((id) => document.getElementById(id).addEventListener("change", loadReport));
  await loadReport();
}

export async function renderSettings(container, ctx) {
  const s = await apiFetch("/api/settings");
  const u = s.user;

  container.innerHTML = `
    <div class="grid-2">
      <div class="glass-card">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="user"></i><span>Account Profile</span></h3></div>
        <form id="set-profile-form" style="display:flex;flex-direction:column;gap:12px;">
          <div class="form-group">
            <label class="form-label">Email Address</label>
            <input type="email" class="form-control" value="${escapeHtml(u.email)}" disabled />
          </div>
          <div class="form-group">
            <label class="form-label" for="set-name">Full Name</label>
            <input id="set-name" type="text" class="form-control" value="${escapeHtml(u.full_name)}" required />
          </div>
          <button type="submit" class="btn btn-primary">Save Profile</button>
        </form>
      </div>

      <div class="glass-card">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="lock"></i><span>Update Password</span></h3></div>
        <form id="set-pw-form" style="display:flex;flex-direction:column;gap:12px;">
          <div class="form-group">
            <label class="form-label" for="set-curr-pw">Current Password</label>
            <input id="set-curr-pw" type="password" class="form-control" required />
          </div>
          <div class="form-group">
            <label class="form-label" for="set-new-pw">New Password</label>
            <input id="set-new-pw" type="password" minlength="8" class="form-control" required />
          </div>
          <button type="submit" class="btn btn-secondary">Change Password</button>
        </form>
      </div>

      <div class="glass-card">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="cpu"></i><span>AI Engine Configuration</span></h3></div>
        <p style="font-size:0.84rem;color:var(--text-secondary);margin-top:0;">
          Current Mode: <strong style="color:#67E8F9;">${escapeHtml(s.ai_status.label)}</strong>.<br/>
          Optionally provide a session-only Gemini or OpenAI API key to upgrade from the built-in deterministic engine.
        </p>
        <form id="set-ai-form" style="display:flex;flex-direction:column;gap:10px;">
          <select id="set-ai-provider" class="form-control">
            <option value="gemini">Google Gemini API</option>
            <option value="openai">OpenAI API</option>
          </select>
          <input id="set-ai-key" type="password" class="form-control" placeholder="Paste API key (kept in server session only)" />
          <div style="display:flex;gap:8px;">
            <button type="submit" class="btn btn-primary btn-sm">Apply Session Key</button>
            <button type="button" id="set-ai-clear" class="btn btn-secondary btn-sm">Revert to Rule-Based</button>
          </div>
        </form>
      </div>

      <div class="glass-card">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="database"></i><span>Demo Dataset &amp; Session</span></h3></div>
        <p style="font-size:0.84rem;color:var(--text-secondary);margin-top:0;">
          Active Demo Records: <strong class="mono">${s.demo_transactions_count}</strong>. Load a realistic Indian fintech dataset for hackathon/faculty demos, or clear it anytime.
        </p>
        <div style="display:flex;gap:10px;flex-wrap:wrap;">
          <button id="set-load-demo" class="btn btn-primary btn-sm">Load Sample Demo Portfolio</button>
          <button id="set-clear-demo" class="btn btn-danger btn-sm">Clear Demo Records</button>
        </div>
      </div>
    </div>
  `;
  refreshIcons();

  document.getElementById("set-profile-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiFetch("/api/settings/profile", {
        method: "PUT",
        body: JSON.stringify({ full_name: document.getElementById("set-name").value.trim() }),
      });
      document.getElementById("sidebar-user-name").textContent = res.full_name;
      showToast("Profile updated.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("set-pw-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/settings/password", {
        method: "PUT",
        body: JSON.stringify({
          current_password: document.getElementById("set-curr-pw").value,
          new_password: document.getElementById("set-new-pw").value,
        }),
      });
      e.target.reset();
      showToast("Password changed successfully.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("set-ai-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/settings/ai-key", {
        method: "POST",
        body: JSON.stringify({
          provider: document.getElementById("set-ai-provider").value,
          api_key: document.getElementById("set-ai-key").value.trim(),
        }),
      });
      showToast("Session AI engine updated.");
      ctx.reloadCurrentView();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("set-ai-clear").addEventListener("click", async () => {
    await apiFetch("/api/settings/ai-key", { method: "POST", body: JSON.stringify({ api_key: "" }) });
    showToast("Reverted to built-in rule-based engine.");
    ctx.reloadCurrentView();
  });

  document.getElementById("set-load-demo").addEventListener("click", async () => {
    await apiFetch("/api/settings/demo/load", { method: "POST" });
    showToast("Demo portfolio loaded!");
    ctx.reloadCurrentView();
  });

  document.getElementById("set-clear-demo").addEventListener("click", async () => {
    const res = await apiFetch("/api/settings/demo/clear", { method: "POST" });
    showToast(res.message);
    ctx.reloadCurrentView();
  });
}
