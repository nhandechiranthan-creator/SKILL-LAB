import { apiFetch, escapeHtml, formatMoney, refreshIcons, showToast } from "../api.js";
import { PALETTE, renderChart } from "../charts.js";

function renderTxRows(transactions, onEdit, onDelete) {
  if (!transactions.length) {
    return `<tr><td colspan="7" class="empty-state">No matching transactions found.</td></tr>`;
  }
  return transactions
    .map((tx) => {
      const isIncome = tx.tx_type === "income";
      const sign = isIncome ? "+" : "-";
      const amtColor = isIncome ? "#6EE7B7" : "#F9A8D4";
      const origDiff = tx.original_currency !== tx.reporting_currency;
      return `
        <tr>
          <td class="mono" style="font-size:0.8rem;color:var(--text-secondary);">${escapeHtml(tx.tx_date)}</td>
          <td>
            <span class="badge ${isIncome ? "badge-green" : "badge-purple"}">${escapeHtml(tx.category)}</span>
            ${tx.source_app && tx.source_app !== "Manual" ? `<span class="badge badge-cyan" style="margin-left:4px;">${escapeHtml(tx.source_app)}</span>` : ""}
            ${tx.is_demo ? `<span class="badge badge-amber" style="margin-left:4px;">Demo</span>` : ""}
          </td>
          <td>${escapeHtml(tx.notes || "—")}</td>
          <td><span class="badge badge-blue">${escapeHtml(tx.payment_method)}</span></td>
          <td style="text-align:right;font-weight:700;color:${amtColor};" class="mono">
            ${sign}${formatMoney(tx.converted_amount, tx.reporting_currency)}
            ${origDiff ? `<div style="font-size:0.72rem;color:var(--text-muted);font-weight:400;">Orig: ${formatMoney(tx.original_amount, tx.original_currency)}</div>` : ""}
          </td>
          <td style="text-align:right;">
            <button class="btn-icon tx-edit-btn" data-id="${tx.id}" title="Edit"><i data-lucide="pencil" style="width:14px;height:14px;"></i></button>
            <button class="btn-icon tx-del-btn" data-id="${tx.id}" title="Delete" style="margin-left:4px;"><i data-lucide="trash-2" style="width:14px;height:14px;"></i></button>
          </td>
        </tr>
      `;
    })
    .join("");
}

function bindTxRowActions(container, txList, ctx) {
  container.querySelectorAll(".tx-edit-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tx = txList.find((t) => String(t.id) === btn.dataset.id);
      if (tx) ctx.openTxModal(tx);
    });
  });
  container.querySelectorAll(".tx-del-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Delete this transaction permanently?")) return;
      try {
        await apiFetch(`/api/transactions/${btn.dataset.id}`, { method: "DELETE" });
        showToast("Transaction deleted.");
        ctx.reloadCurrentView();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });
}

export async function renderOverview(container, ctx) {
  const data = await apiFetch("/api/dashboard");
  const c = data.reporting_currency;
  const k = data.kpis;
  ctx.updateRateBadge(data.rate_info);

  const alertsHtml = (data.budgets.alerts || [])
    .map(
      (a) => `
      <div class="info-banner" style="background:${a.status === "exceeded" ? "rgba(239,68,68,0.14)" : "rgba(245,158,11,0.14)"};border-color:${a.status === "exceeded" ? "rgba(239,68,68,0.4)" : "rgba(245,158,11,0.4)"};color:#FDE68A;">
        <span><strong>Budget Alert:</strong> ${escapeHtml(a.message)} (${formatMoney(a.spent_amount, c)} / ${formatMoney(a.limit_amount, c)})</span>
        <button class="btn btn-secondary btn-sm" data-goto="budgets">Manage Budgets</button>
      </div>`
    )
    .join("");

  const emptyBanner =
    k.transaction_count === 0
      ? `<div class="info-banner">
          <div>
            <strong>Welcome to EXPENSE TRACKER!</strong> Your ledger is currently empty (no fake data shown). Add your own transaction, scan a receipt, or load the optional Demo Portfolio to test all 6 AI agents.
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button class="btn btn-primary btn-sm" id="ov-add-first">Add Transaction</button>
            <button class="btn btn-secondary btn-sm" id="ov-load-demo">Load Demo Portfolio</button>
          </div>
        </div>`
      : `<div class="info-banner" style="background:rgba(139,92,246,0.1);border-color:rgba(139,92,246,0.3);">
          <div>
            <strong>Agentic Financial Autopilot &amp; Assistant:</strong> Let specialized AI agents analyse your ledger, draft savings plans, or scan receipts.
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button class="btn btn-primary btn-sm" data-goto="autopilot">Open Financial Autopilot</button>
            <button class="btn btn-secondary btn-sm" id="ov-ask-ai">Ask AI Assistant</button>
          </div>
        </div>`;

  container.innerHTML = `
    ${emptyBanner}
    ${alertsHtml}

    <div class="kpi-grid">
      <div class="glass-card kpi-card">
        <div class="kpi-header"><span>Total Income</span><i data-lucide="arrow-down-left" style="width:16px;height:16px;color:var(--green);"></i></div>
        <div class="kpi-value" style="color:#6EE7B7;">${formatMoney(k.total_income, c)}</div>
        <div class="kpi-foot">This month: ${formatMoney(k.month_income, c)}</div>
      </div>
      <div class="glass-card kpi-card">
        <div class="kpi-header"><span>Total Expenses</span><i data-lucide="arrow-up-right" style="width:16px;height:16px;color:var(--pink);"></i></div>
        <div class="kpi-value" style="color:#F9A8D4;">${formatMoney(k.total_expenses, c)}</div>
        <div class="kpi-foot">This month: ${formatMoney(k.month_expenses, c)}</div>
      </div>
      <div class="glass-card kpi-card">
        <div class="kpi-header"><span>Current Balance</span><i data-lucide="wallet" style="width:16px;height:16px;color:var(--cyan);"></i></div>
        <div class="kpi-value">${formatMoney(k.current_balance, c)}</div>
        <div class="kpi-foot">${k.transaction_count} recorded transactions</div>
      </div>
      <div class="glass-card kpi-card">
        <div class="kpi-header"><span>Monthly Savings</span><i data-lucide="piggy-bank" style="width:16px;height:16px;color:var(--purple);"></i></div>
        <div class="kpi-value">${formatMoney(k.monthly_savings, c)}</div>
        <div class="kpi-foot">Savings rate: ${k.savings_rate}% (${data.active_month})</div>
      </div>
      <div class="glass-card kpi-card">
        <div class="kpi-header"><span>Budget Usage</span><i data-lucide="gauge" style="width:16px;height:16px;color:var(--blue);"></i></div>
        <div class="kpi-value">${k.budget_usage_percent}%</div>
        <div class="kpi-foot">${formatMoney(k.budget_spent, c)} / ${formatMoney(k.budget_total, c)}</div>
      </div>
    </div>

    <div class="grid-2" style="margin-bottom:18px;">
      <div class="glass-card">
        <div class="card-title-row">
          <h3 class="card-title"><i data-lucide="trending-up"></i><span>Monthly Financial Trends</span></h3>
          <span class="badge badge-cyan">${c}</span>
        </div>
        <div class="chart-box"><canvas id="ov-trends-chart"></canvas></div>
      </div>

      <div class="glass-card">
        <div class="card-title-row">
          <h3 class="card-title"><i data-lucide="pie-chart"></i><span>Expense Breakdown</span></h3>
          <span class="badge badge-purple">${data.expense_breakdown.length} Categories</span>
        </div>
        <div class="chart-box"><canvas id="ov-breakdown-chart"></canvas></div>
      </div>
    </div>

    <div class="grid-2" style="margin-bottom:18px;">
      <div class="glass-card">
        <div class="card-title-row">
          <h3 class="card-title"><i data-lucide="bar-chart-2"></i><span>Income vs Expenses</span></h3>
        </div>
        <div class="chart-box"><canvas id="ov-in-out-chart"></canvas></div>
      </div>

      <div class="glass-card">
        <div class="card-title-row">
          <h3 class="card-title"><i data-lucide="target"></i><span>Savings Progress (${k.goals_progress_percent}%)</span></h3>
          <button class="btn btn-secondary btn-sm" data-goto="missions">All Missions</button>
        </div>
        <div style="display:flex;flex-direction:column;gap:14px;">
          ${
            data.goals.length
              ? data.goals
                  .slice(0, 4)
                  .map(
                    (g) => `
                <div>
                  <div style="display:flex;justify-content:space-between;font-size:0.84rem;margin-bottom:5px;">
                    <strong>${escapeHtml(g.title)}</strong>
                    <span class="mono">${formatMoney(g.current_amount, c)} / ${formatMoney(g.target_amount, c)} (${g.progress_percent}%)</span>
                  </div>
                  <div class="progress-track"><div class="progress-fill" style="width:${g.progress_percent}%;"></div></div>
                </div>`
                  )
                  .join("")
              : `<div class="empty-state" style="padding:24px;">No savings missions yet. Create goals like Laptop or Emergency Fund!</div>`
          }
        </div>
      </div>
    </div>

    <div class="glass-card">
      <div class="card-title-row">
        <h3 class="card-title"><i data-lucide="clock"></i><span>Recent Transactions</span></h3>
        <button class="btn btn-secondary btn-sm" data-goto="transactions">View Full Ledger</button>
      </div>
      <div class="table-wrap">
        <table class="nx-table">
          <thead>
            <tr>
              <th>Date</th><th>Category</th><th>Notes</th><th>Method</th><th style="text-align:right;">Amount (${c})</th><th style="text-align:right;">Actions</th>
            </tr>
          </thead>
          <tbody>
            ${renderTxRows(data.recent_transactions)}
          </tbody>
        </table>
      </div>
    </div>
  `;

  refreshIcons();
  bindTxRowActions(container, data.recent_transactions, ctx);

  container.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.addEventListener("click", () => ctx.navigate(btn.dataset.goto));
  });

  document.getElementById("ov-add-first")?.addEventListener("click", () => ctx.openTxModal());
  document.getElementById("ov-ask-ai")?.addEventListener("click", () => ctx.openAiDrawer());
  document.getElementById("ov-load-demo")?.addEventListener("click", async () => {
    try {
      await apiFetch("/api/settings/demo/load", { method: "POST" });
      showToast("Demo portfolio loaded!");
      ctx.reloadCurrentView();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  const months = data.monthly_trends.map((m) => m.month);
  renderChart("ov-trends-chart", {
    type: "line",
    data: {
      labels: months.length ? months : ["No Data"],
      datasets: [
        {
          label: "Savings",
          data: months.length ? data.monthly_trends.map((m) => m.savings) : [0],
          borderColor: "#06B6D4",
          backgroundColor: "rgba(6, 182, 212, 0.16)",
          fill: true,
          tension: 0.35,
        },
        {
          label: "Expenses",
          data: months.length ? data.monthly_trends.map((m) => m.expense) : [0],
          borderColor: "#EC4899",
          backgroundColor: "rgba(236, 72, 153, 0.1)",
          fill: false,
          tension: 0.35,
        },
      ],
    },
    options: { scales: { x: { ticks: { color: "#9CA3B8" } }, y: { ticks: { color: "#9CA3B8" }, grid: { color: "rgba(255,255,255,0.05)" } } } },
  });

  const eb = data.expense_breakdown;
  renderChart("ov-breakdown-chart", {
    type: "doughnut",
    data: {
      labels: eb.length ? eb.map((x) => x.category) : ["No Expenses"],
      datasets: [
        {
          data: eb.length ? eb.map((x) => x.amount) : [1],
          backgroundColor: eb.length ? eb.map((_, i) => PALETTE[i % PALETTE.length]) : ["rgba(255,255,255,0.08)"],
          borderWidth: 0,
        },
      ],
    },
    options: { cutout: "66%" },
  });

  renderChart("ov-in-out-chart", {
    type: "bar",
    data: {
      labels: months.length ? months : ["No Data"],
      datasets: [
        {
          label: "Income",
          data: months.length ? data.monthly_trends.map((m) => m.income) : [0],
          backgroundColor: "#10B981",
          borderRadius: 6,
        },
        {
          label: "Expenses",
          data: months.length ? data.monthly_trends.map((m) => m.expense) : [0],
          backgroundColor: "#8B5CF6",
          borderRadius: 6,
        },
      ],
    },
    options: { scales: { x: { ticks: { color: "#9CA3B8" } }, y: { ticks: { color: "#9CA3B8" }, grid: { color: "rgba(255,255,255,0.05)" } } } },
  });
}

export async function renderTransactions(container, ctx, fixedType = "all") {
  const bootstrap = window.NEXORA_BOOTSTRAP;
  const allCats = [...new Set([...bootstrap.expenseCategories, ...bootstrap.incomeCategories])];

  container.innerHTML = `
    <div class="glass-card" style="margin-bottom:18px;">
      <div class="card-title-row">
        <h3 class="card-title"><i data-lucide="filter"></i><span>${fixedType === "income" ? "Income Ledger & Streams" : "Search & Filter Transactions"}</span></h3>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn btn-primary btn-sm" id="tx-page-add-btn">
            <i data-lucide="plus"></i><span>${fixedType === "income" ? "Add Income" : "New Transaction"}</span>
          </button>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;">
        <input id="f-search" type="text" class="form-control" placeholder="Search notes, method..." />
        ${
          fixedType === "all"
            ? `<select id="f-type" class="form-control">
                <option value="all">All Types</option>
                <option value="expense">Expenses</option>
                <option value="income">Income</option>
              </select>`
            : ""
        }
        <select id="f-category" class="form-control">
          <option value="All">All Categories</option>
          ${(fixedType === "income" ? bootstrap.incomeCategories : allCats).map((c) => `<option value="${c}">${c}</option>`).join("")}
        </select>
        <select id="f-method" class="form-control">
          <option value="All">All Payment Methods</option>
          ${bootstrap.paymentMethods.map((m) => `<option value="${m}">${m}</option>`).join("")}
        </select>
        <input id="f-from" type="date" class="form-control" title="From Date" />
        <input id="f-to" type="date" class="form-control" title="To Date" />
      </div>
    </div>

    ${fixedType === "income" ? `<div class="glass-card" style="margin-bottom:18px;"><div class="card-title-row"><h3 class="card-title"><i data-lucide="trending-up"></i><span>Income Breakdown</span></h3></div><div class="chart-box" style="height:240px;"><canvas id="income-cat-chart"></canvas></div></div>` : ""}

    <div class="glass-card">
      <div class="card-title-row">
        <h3 class="card-title"><i data-lucide="list"></i><span>Transactions (<span id="tx-count-lbl">0</span>)</span></h3>
      </div>
      <div class="table-wrap">
        <table class="nx-table">
          <thead>
            <tr><th>Date</th><th>Category</th><th>Notes</th><th>Method</th><th style="text-align:right;">Amount</th><th style="text-align:right;">Actions</th></tr>
          </thead>
          <tbody id="tx-table-body"></tbody>
        </table>
      </div>
    </div>
  `;
  refreshIcons();

  document.getElementById("tx-page-add-btn").addEventListener("click", () => {
    ctx.openTxModal(fixedType === "income" ? { tx_type: "income" } : null);
  });

  async function loadFiltered() {
    const params = new URLSearchParams();
    const typeVal = fixedType !== "all" ? fixedType : (document.getElementById("f-type")?.value || "all");
    params.set("type", typeVal);
    params.set("category", document.getElementById("f-category").value);
    params.set("payment_method", document.getElementById("f-method").value);
    params.set("search", document.getElementById("f-search").value.trim());
    params.set("date_from", document.getElementById("f-from").value);
    params.set("date_to", document.getElementById("f-to").value);

    const data = await apiFetch(`/api/transactions?${params.toString()}`);
    document.getElementById("tx-count-lbl").textContent = data.count;
    const tbody = document.getElementById("tx-table-body");
    tbody.innerHTML = renderTxRows(data.transactions);
    refreshIcons();
    bindTxRowActions(tbody, data.transactions, ctx);

    if (fixedType === "income") {
      const grouped = {};
      for (const tx of data.transactions) {
        grouped[tx.category] = (grouped[tx.category] || 0) + tx.converted_amount;
      }
      const labels = Object.keys(grouped);
      renderChart("income-cat-chart", {
        type: "bar",
        data: {
          labels: labels.length ? labels : ["No Income Recorded"],
          datasets: [
            {
              label: `Income (${data.reporting_currency})`,
              data: labels.length ? labels.map((l) => grouped[l]) : [0],
              backgroundColor: "#10B981",
              borderRadius: 6,
            },
          ],
        },
        options: { scales: { x: { ticks: { color: "#9CA3B8" } }, y: { ticks: { color: "#9CA3B8" }, grid: { color: "rgba(255,255,255,0.05)" } } } },
      });
    }
  }

  ["f-search", "f-type", "f-category", "f-method", "f-from", "f-to"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener(id === "f-search" ? "input" : "change", loadFiltered);
  });

  await loadFiltered();
}

export async function renderBudgets(container, ctx) {
  const nowMonth = new Date().toISOString().slice(0, 7);
  const bootstrap = window.NEXORA_BOOTSTRAP;
  const cats = ["Overall", ...bootstrap.expenseCategories];

  container.innerHTML = `
    <div class="grid-sidebar-main">
      <div class="glass-card">
        <div class="card-title-row">
          <h3 class="card-title"><i data-lucide="sliders"></i><span>Set Monthly / Category Budget</span></h3>
        </div>
        <form id="budget-form" style="display:flex;flex-direction:column;gap:12px;">
          <div class="form-group">
            <label class="form-label" for="b-month">Month</label>
            <input id="b-month" type="month" class="form-control" value="${nowMonth}" required />
          </div>
          <div class="form-group">
            <label class="form-label" for="b-category">Category</label>
            <select id="b-category" class="form-control">
              ${cats.map((c) => `<option value="${c}">${c}</option>`).join("")}
            </select>
          </div>
          <div class="form-group">
            <label class="form-label" for="b-limit">Spending Limit (${ctx.currentCurrency})</label>
            <input id="b-limit" type="number" step="0.01" min="1" class="form-control" placeholder="10000" required />
          </div>
          <button type="submit" class="btn btn-primary">Save Budget Rule</button>
        </form>
      </div>

      <div class="glass-card">
        <div class="card-title-row">
          <h3 class="card-title"><i data-lucide="gauge"></i><span>Budget Monitors</span></h3>
          <span id="budget-summary-badge" class="badge badge-cyan">Loading...</span>
        </div>
        <div id="budget-alerts-area"></div>
        <div id="budget-list-area" style="display:flex;flex-direction:column;gap:14px;"></div>
      </div>
    </div>
  `;
  refreshIcons();

  async function loadBudgets() {
    const month = document.getElementById("b-month").value || nowMonth;
    const data = await apiFetch(`/api/budgets?month=${encodeURIComponent(month)}`);
    const c = data.reporting_currency;

    document.getElementById("budget-summary-badge").textContent = `${formatMoney(data.total_spent, c)} / ${formatMoney(data.total_budget, c)} (${data.usage_percent}%)`;

    document.getElementById("budget-alerts-area").innerHTML = (data.alerts || [])
      .map(
        (a) => `<div class="info-banner" style="background:${a.status === "exceeded" ? "rgba(239,68,68,0.14)" : "rgba(245,158,11,0.14)"};border-color:${a.status === "exceeded" ? "rgba(239,68,68,0.4)" : "rgba(245,158,11,0.4)"};color:#FDE68A;">
          <span>${escapeHtml(a.message)}</span>
        </div>`
      )
      .join("");

    const listEl = document.getElementById("budget-list-area");
    if (!data.budgets.length) {
      listEl.innerHTML = `<div class="empty-state">No budgets configured for ${month}. Add an Overall or category budget on the left.</div>`;
      return;
    }

    listEl.innerHTML = data.budgets
      .map((b) => {
        const fillCls = b.status === "exceeded" ? "danger" : b.status === "warning" ? "warning" : "";
        const badgeCls = b.status === "exceeded" ? "badge-red" : b.status === "warning" ? "badge-amber" : "badge-green";
        return `
          <div style="padding:14px;border-radius:12px;background:rgba(255,255,255,0.03);border:1px solid var(--border-subtle);">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;flex-wrap:wrap;">
              <div>
                <strong>${escapeHtml(b.category)}</strong>
                <span class="badge ${badgeCls}" style="margin-left:8px;">${b.usage_percent}% used</span>
              </div>
              <div style="display:flex;align-items:center;gap:10px;">
                <span class="mono" style="font-size:0.84rem;">${formatMoney(b.spent_amount, c)} / ${formatMoney(b.limit_amount, c)}</span>
                <button class="btn-icon del-budget-btn" data-id="${b.id}" title="Delete Budget"><i data-lucide="trash-2" style="width:14px;height:14px;"></i></button>
              </div>
            </div>
            <div class="progress-track"><div class="progress-fill ${fillCls}" style="width:${Math.min(100, b.usage_percent)}%;"></div></div>
            <div style="font-size:0.76rem;color:var(--text-muted);margin-top:6px;">
              Remaining: ${formatMoney(b.remaining_amount, c)}
            </div>
          </div>
        `;
      })
      .join("");
    refreshIcons();

    listEl.querySelectorAll(".del-budget-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/budgets/${btn.dataset.id}`, { method: "DELETE" });
          showToast("Budget removed.");
          loadBudgets();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  }

  document.getElementById("b-month").addEventListener("change", loadBudgets);
  document.getElementById("budget-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/budgets", {
        method: "POST",
        body: JSON.stringify({
          month_key: document.getElementById("b-month").value,
          category: document.getElementById("b-category").value,
          limit_amount: Number(document.getElementById("b-limit").value),
          currency: ctx.currentCurrency,
        }),
      });
      showToast("Budget saved.");
      document.getElementById("b-limit").value = "";
      loadBudgets();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  await loadBudgets();
}

export async function renderAnalytics(container) {
  const data = await apiFetch("/api/dashboard");
  const c = data.reporting_currency;

  container.innerHTML = `
    <div class="grid-2" style="margin-bottom:18px;">
      <div class="glass-card">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="bar-chart-3"></i><span>Category Spend Ranking (${c})</span></h3></div>
        <div class="chart-box tall"><canvas id="an-cat-bar"></canvas></div>
      </div>
      <div class="glass-card">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="credit-card"></i><span>Payment Method Mix</span></h3></div>
        <div class="chart-box tall"><canvas id="an-pay-doughnut"></canvas></div>
      </div>
    </div>

    <div class="glass-card">
      <div class="card-title-row"><h3 class="card-title"><i data-lucide="activity"></i><span>Monthly Savings &amp; Cashflow Velocity</span></h3></div>
      <div class="chart-box tall"><canvas id="an-velocity-chart"></canvas></div>
    </div>
  `;
  refreshIcons();

  const eb = data.expense_breakdown;
  renderChart("an-cat-bar", {
    type: "bar",
    data: {
      labels: eb.length ? eb.map((x) => x.category) : ["No Data"],
      datasets: [{ label: `Spent (${c})`, data: eb.length ? eb.map((x) => x.amount) : [0], backgroundColor: PALETTE, borderRadius: 6 }],
    },
    options: { indexAxis: "y", scales: { x: { ticks: { color: "#9CA3B8" }, grid: { color: "rgba(255,255,255,0.05)" } }, y: { ticks: { color: "#E2E8F0" } } } },
  });

  const pb = data.payment_breakdown;
  renderChart("an-pay-doughnut", {
    type: "polarArea",
    data: {
      labels: pb.length ? pb.map((x) => x.method) : ["No Data"],
      datasets: [{ data: pb.length ? pb.map((x) => x.amount) : [1], backgroundColor: PALETTE }],
    },
  });

  const tr = data.monthly_trends;
  renderChart("an-velocity-chart", {
    type: "line",
    data: {
      labels: tr.length ? tr.map((m) => m.month) : ["No Data"],
      datasets: [
        { label: "Income", data: tr.length ? tr.map((m) => m.income) : [0], borderColor: "#10B981", tension: 0.3 },
        { label: "Expenses", data: tr.length ? tr.map((m) => m.expense) : [0], borderColor: "#EC4899", tension: 0.3 },
        { label: "Net Savings", data: tr.length ? tr.map((m) => m.savings) : [0], borderColor: "#06B6D4", backgroundColor: "rgba(6,182,212,0.14)", fill: true, tension: 0.3 },
      ],
    },
    options: { scales: { x: { ticks: { color: "#9CA3B8" } }, y: { ticks: { color: "#9CA3B8" }, grid: { color: "rgba(255,255,255,0.05)" } } } },
  });
}
