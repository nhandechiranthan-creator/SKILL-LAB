import { apiFetch, escapeHtml, formatMoney, refreshIcons, showToast } from "../api.js";
import { PALETTE, renderChart } from "../charts.js";

export async function renderFutureWallet(container, ctx) {
  const [dash, goalsRes] = await Promise.all([apiFetch("/api/dashboard"), apiFetch("/api/goals")]);
  const c = dash.reporting_currency;
  const goals = goalsRes.goals || [];
  const defaultDaily = c === "INR" ? 100 : 5;
  const defaultMonthly = Math.max(0, dash.kpis.monthly_savings);

  container.innerHTML = `
    <div class="info-banner" style="background:rgba(139,92,246,0.12);border-color:rgba(139,92,246,0.35);">
      <span><strong>Transparent Projection Estimate:</strong> Calculations are mathematical estimates from your inputs and recorded ledger averages — not guaranteed financial returns.</span>
      <span class="badge badge-purple">Signature Simulator</span>
    </div>

    <div class="grid-sidebar-main">
      <div class="glass-card glow-border">
        <div class="card-title-row">
          <h3 class="card-title"><i data-lucide="orbit"></i><span>What-If Controls</span></h3>
        </div>
        <div style="display:flex;flex-direction:column;gap:14px;">
          <div class="form-group">
            <label class="form-label" for="fw-daily">Hypothetical Daily Saving (${c}/day): <strong id="fw-daily-lbl" class="mono">${defaultDaily}</strong></label>
            <input id="fw-daily-slider" type="range" min="0" max="${c === "INR" ? 2000 : 100}" step="${c === "INR" ? 25 : 1}" value="${defaultDaily}" class="range-slider" />
            <input id="fw-daily" type="number" min="0" step="1" value="${defaultDaily}" class="form-control" />
          </div>

          <div class="form-group">
            <label class="form-label" for="fw-monthly">Current Monthly Savings (${c})</label>
            <input id="fw-monthly" type="number" min="0" step="100" value="${Math.round(defaultMonthly)}" class="form-control" />
          </div>

          <div class="form-group">
            <label class="form-label" for="fw-cut">Discretionary Spend Reduction: <strong id="fw-cut-lbl" class="mono">10%</strong></label>
            <input id="fw-cut" type="range" min="0" max="60" step="5" value="10" class="range-slider" />
          </div>

          <div class="form-group">
            <label class="form-label" for="fw-yield">Optional Annual Yield Estimate: <strong id="fw-yield-lbl" class="mono">0%</strong></label>
            <input id="fw-yield" type="range" min="0" max="15" step="0.5" value="0" class="range-slider" />
          </div>

          <div class="form-group">
            <label class="form-label" for="fw-goal">Target Financial Goal</label>
            <select id="fw-goal" class="form-control">
              <option value="">Custom Target Amount</option>
              ${goals.map((g) => `<option value="${g.id}">${escapeHtml(g.title)} (${formatMoney(g.target_amount, c)})</option>`).join("")}
            </select>
          </div>

          <div id="fw-custom-target-wrap" class="form-group">
            <label class="form-label" for="fw-custom-target">Custom Goal Target (${c})</label>
            <input id="fw-custom-target" type="number" min="100" value="${c === "INR" ? 50000 : 1500}" class="form-control" />
          </div>

          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <input id="fw-scen-name" type="text" class="form-control" placeholder="Scenario name (e.g. ₹100/day Challenge)" style="flex:1;" />
            <button id="fw-save-scen" class="btn btn-secondary btn-sm">Save Scenario</button>
          </div>
        </div>
      </div>

      <div style="display:flex;flex-direction:column;gap:18px;">
        <div class="kpi-grid" style="margin-bottom:0;">
          <div class="glass-card kpi-card">
            <div class="kpi-header"><span>30-Day Outcome</span><span class="badge badge-cyan">Estimate</span></div>
            <div id="fw-out-30" class="kpi-value">—</div>
            <div id="fw-extra-30" class="kpi-foot">—</div>
          </div>
          <div class="glass-card kpi-card">
            <div class="kpi-header"><span>90-Day Outcome</span><span class="badge badge-blue">Estimate</span></div>
            <div id="fw-out-90" class="kpi-value">—</div>
            <div id="fw-extra-90" class="kpi-foot">—</div>
          </div>
          <div class="glass-card kpi-card">
            <div class="kpi-header"><span>365-Day Outcome</span><span class="badge badge-purple">Estimate</span></div>
            <div id="fw-out-365" class="kpi-value">—</div>
            <div id="fw-extra-365" class="kpi-foot">—</div>
          </div>
          <div class="glass-card kpi-card">
            <div class="kpi-header"><span>Goal ETA</span><span class="badge badge-green">Milestone</span></div>
            <div id="fw-goal-eta" class="kpi-value" style="font-size:1.25rem;">—</div>
            <div id="fw-goal-accel" class="kpi-foot">—</div>
          </div>
        </div>

        <div class="glass-card">
          <div class="card-title-row">
            <h3 class="card-title"><i data-lucide="trending-up"></i><span>Current Pace vs Future Wallet Projection</span></h3>
            <span id="fw-goal-badge" class="badge badge-purple">Goal</span>
          </div>
          <div class="chart-box tall"><canvas id="fw-chart"></canvas></div>
          <div id="fw-formula" style="margin-top:12px;font-size:0.78rem;color:var(--text-secondary);background:rgba(255,255,255,0.03);padding:10px 12px;border-radius:10px;" class="mono"></div>
        </div>

        <div class="glass-card">
          <div class="card-title-row">
            <h3 class="card-title"><i data-lucide="layers"></i><span>Saved Scenario Comparisons</span></h3>
          </div>
          <div id="fw-saved-list" class="table-wrap"></div>
        </div>
      </div>
    </div>
  `;
  refreshIcons();

  const dailyInput = document.getElementById("fw-daily");
  const dailySlider = document.getElementById("fw-daily-slider");
  const monthlyInput = document.getElementById("fw-monthly");
  const cutSlider = document.getElementById("fw-cut");
  const yieldSlider = document.getElementById("fw-yield");
  const goalSel = document.getElementById("fw-goal");
  const customWrap = document.getElementById("fw-custom-target-wrap");
  const customTargetInput = document.getElementById("fw-custom-target");

  async function runSim() {
    document.getElementById("fw-daily-lbl").textContent = dailyInput.value;
    document.getElementById("fw-cut-lbl").textContent = `${cutSlider.value}%`;
    document.getElementById("fw-yield-lbl").textContent = `${yieldSlider.value}%`;

    const payload = {
      daily_saving: Number(dailyInput.value || 0),
      current_monthly_savings: Number(monthlyInput.value || 0),
      spending_cut_pct: Number(cutSlider.value || 0),
      annual_yield_pct: Number(yieldSlider.value || 0),
      goal_id: goalSel.value || null,
    };
    if (!goalSel.value) {
      payload.goal_target = Number(customTargetInput.value || 50000);
      payload.goal_current = 0;
    }

    const res = await apiFetch("/api/future-wallet", {
      method: "POST",
      body: JSON.stringify(payload),
    });

    const sim = res.outcomes.simulated_scenario;
    const cur = res.outcomes.current_scenario;

    document.getElementById("fw-out-30").textContent = formatMoney(sim.day_30, c);
    document.getElementById("fw-extra-30").textContent = `+${formatMoney(res.outcomes.extra_30, c)} vs current (${formatMoney(cur.day_30, c)})`;

    document.getElementById("fw-out-90").textContent = formatMoney(sim.day_90, c);
    document.getElementById("fw-extra-90").textContent = `+${formatMoney(res.outcomes.extra_90, c)} vs current (${formatMoney(cur.day_90, c)})`;

    document.getElementById("fw-out-365").textContent = formatMoney(sim.day_365, c);
    document.getElementById("fw-extra-365").textContent = `+${formatMoney(res.outcomes.extra_365, c)} vs current (${formatMoney(cur.day_365, c)})`;

    document.getElementById("fw-goal-eta").textContent = sim.estimated_goal_date || "Increase savings";
    document.getElementById("fw-goal-accel").textContent =
      res.outcomes.days_accelerated !== null && res.outcomes.days_accelerated > 0
        ? `${res.outcomes.days_accelerated} days faster than current pace`
        : sim.days_to_goal !== null
          ? `~${sim.days_to_goal} days to ${res.inputs.goal_title}`
          : "Need positive daily saving rate";

    document.getElementById("fw-goal-badge").textContent = `${res.inputs.goal_title}: ${formatMoney(res.inputs.goal_target, c)}`;
    document.getElementById("fw-formula").textContent = res.formula_notes;

    renderChart("fw-chart", {
      type: "line",
      data: {
        labels: res.timeline.map((p) => p.label),
        datasets: [
          {
            label: "Simulated Future Wallet",
            data: res.timeline.map((p) => p.simulated_pace),
            borderColor: "#06B6D4",
            backgroundColor: "rgba(6, 182, 212, 0.16)",
            fill: true,
            tension: 0.35,
          },
          {
            label: "Current Pace",
            data: res.timeline.map((p) => p.current_pace),
            borderColor: "#8B5CF6",
            borderDash: [6, 4],
            tension: 0.35,
          },
        ],
      },
      options: { scales: { x: { ticks: { color: "#9CA3B8" } }, y: { ticks: { color: "#9CA3B8" }, grid: { color: "rgba(255,255,255,0.05)" } } } },
    });

    const savedEl = document.getElementById("fw-saved-list");
    if (!res.saved_comparisons.length) {
      savedEl.innerHTML = `<div class="empty-state" style="padding:18px;">Save a scenario on the left to compare multiple "What-If" strategies side by side.</div>`;
    } else {
      savedEl.innerHTML = `
        <table class="nx-table">
          <thead><tr><th>Scenario</th><th>Daily Habit</th><th>Spend Cut</th><th>30-Day</th><th>90-Day</th><th>365-Day</th><th></th></tr></thead>
          <tbody>
            ${res.saved_comparisons
              .map(
                (s) => `
              <tr>
                <td><strong>${escapeHtml(s.name)}</strong></td>
                <td class="mono">${formatMoney(s.daily_saving, c)}/day</td>
                <td>${s.spending_cut_pct}%</td>
                <td class="mono">${formatMoney(s.day_30, c)}</td>
                <td class="mono">${formatMoney(s.day_90, c)}</td>
                <td class="mono" style="color:#67E8F9;font-weight:700;">${formatMoney(s.day_365, c)}</td>
                <td style="text-align:right;"><button class="btn-icon del-scen-btn" data-id="${s.id}"><i data-lucide="trash-2" style="width:14px;height:14px;"></i></button></td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      `;
      refreshIcons();
      savedEl.querySelectorAll(".del-scen-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          await apiFetch(`/api/scenarios/${b.dataset.id}`, { method: "DELETE" });
          showToast("Scenario deleted.");
          runSim();
        });
      });
    }
  }

  dailySlider.addEventListener("input", () => {
    dailyInput.value = dailySlider.value;
    runSim();
  });
  dailyInput.addEventListener("input", () => {
    dailySlider.value = dailyInput.value;
    runSim();
  });
  [monthlyInput, cutSlider, yieldSlider, customTargetInput].forEach((el) => el.addEventListener("input", runSim));
  goalSel.addEventListener("change", () => {
    customWrap.style.display = goalSel.value ? "none" : "flex";
    runSim();
  });

  document.getElementById("fw-save-scen").addEventListener("click", async () => {
    const name = document.getElementById("fw-scen-name").value.trim();
    if (name.length < 2) {
      showToast("Enter a scenario name first.", true);
      return;
    }
    try {
      await apiFetch("/api/scenarios", {
        method: "POST",
        body: JSON.stringify({
          scenario_type: "future_wallet",
          name,
          params: {
            daily_saving: Number(dailyInput.value || 0),
            current_monthly_savings: Number(monthlyInput.value || 0),
            spending_cut_pct: Number(cutSlider.value || 0),
          },
        }),
      });
      document.getElementById("fw-scen-name").value = "";
      showToast("Scenario saved for comparison.");
      runSim();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  await runSim();
}

export async function renderSpendingDna(container) {
  const dna = await apiFetch("/api/spending-dna");
  const c = dna.reporting_currency;

  container.innerHTML = `
    <div class="glass-card glow-border" style="margin-bottom:18px;">
      <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:16px;">
        <div>
          <span class="badge badge-purple" style="margin-bottom:8px;">${escapeHtml(dna.profile_badge)}</span>
          <h2 style="font-size:1.8rem;">${escapeHtml(dna.profile_name)}</h2>
          <p style="color:var(--text-secondary);margin:6px 0 0;max-width:720px;">${escapeHtml(dna.profile_summary)}</p>
        </div>
        <div style="display:flex;gap:10px;flex-wrap:wrap;">
          ${(dna.traits || [])
            .map(
              (t) => `<div style="padding:10px 14px;border-radius:12px;background:rgba(255,255,255,0.04);border:1px solid var(--border-subtle);">
                <div style="font-size:0.72rem;color:var(--text-muted);">${escapeHtml(t.label)}</div>
                <div style="font-weight:700;font-size:0.95rem;">${escapeHtml(t.value)}</div>
              </div>`
            )
            .join("")}
        </div>
      </div>
    </div>

    <div class="grid-2" style="margin-bottom:18px;">
      <div class="glass-card">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="dna"></i><span>Behavioral DNA Radar</span></h3></div>
        <div class="chart-box tall"><canvas id="dna-radar-chart"></canvas></div>
      </div>

      <div class="glass-card">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="layers"></i><span>Category Distribution</span></h3></div>
        <div style="display:flex;flex-direction:column;gap:12px;">
          ${
            dna.category_distribution.length
              ? dna.category_distribution
                  .map(
                    (cat) => `
              <div>
                <div style="display:flex;justify-content:space-between;font-size:0.84rem;margin-bottom:4px;">
                  <strong>${escapeHtml(cat.category)} <span style="color:var(--text-muted);font-weight:400;">(${cat.count || 0}x)</span></strong>
                  <span class="mono">${formatMoney(cat.amount, c)} (${cat.percentage || 0}%)</span>
                </div>
                <div class="progress-track"><div class="progress-fill" style="width:${cat.percentage || 0}%;"></div></div>
              </div>`
                  )
                  .join("")
              : `<div class="empty-state">Add expense transactions to generate category distribution.</div>`
          }
        </div>
      </div>
    </div>

    <div class="glass-card">
      <div class="card-title-row"><h3 class="card-title"><i data-lucide="repeat"></i><span>Most Frequent Expense Signatures</span></h3></div>
      ${
        dna.most_frequent_expenses.length
          ? `<div class="grid-3">${dna.most_frequent_expenses
              .map(
                (f) => `<div style="padding:14px;border-radius:12px;background:rgba(255,255,255,0.03);border:1px solid var(--border-subtle);">
                  <div style="font-weight:700;">${escapeHtml(f.label)}</div>
                  <div style="color:var(--cyan);font-size:0.84rem;margin-top:4px;" class="mono">${f.count} times &bull; ${formatMoney(f.total_amount, c)}</div>
                </div>`
              )
              .join("")}</div>`
          : `<div class="empty-state">Not enough recurring expense entries yet.</div>`
      }
    </div>
  `;
  refreshIcons();

  const axes = dna.radar_axes || [];
  renderChart("dna-radar-chart", {
    type: "radar",
    data: {
      labels: axes.length ? axes.map((a) => a.axis) : ["Consistency", "Discipline", "Velocity", "Diversity", "Savings"],
      datasets: [
        {
          label: dna.profile_name,
          data: axes.length ? axes.map((a) => a.score) : [0, 0, 0, 0, 0],
          borderColor: "#06B6D4",
          backgroundColor: "rgba(139, 92, 246, 0.28)",
          pointBackgroundColor: "#06B6D4",
        },
      ],
    },
    options: {
      scales: {
        r: {
          min: 0,
          max: 100,
          ticks: { color: "#9CA3B8", backdropColor: "transparent" },
          grid: { color: "rgba(255,255,255,0.09)" },
          angleLines: { color: "rgba(255,255,255,0.09)" },
          pointLabels: { color: "#E2E8F0", font: { size: 12 } },
        },
      },
    },
  });
}

export async function renderInvisibleMoney(container) {
  const data = await apiFetch("/api/invisible-money");
  const c = data.reporting_currency;

  if (!data.has_data) {
    container.innerHTML = `<div class="glass-card empty-state"><h3>No Expense Data Yet</h3><p>${escapeHtml(data.message)}</p></div>`;
    return;
  }

  container.innerHTML = `
    <div class="kpi-grid">
      <div class="glass-card kpi-card">
        <div class="kpi-header"><span>Expenses Analyzed</span><i data-lucide="radar" style="width:16px;height:16px;color:var(--cyan);"></i></div>
        <div class="kpi-value">${data.total_expenses_analyzed}</div>
        <div class="kpi-foot">Real SQLite records scanned</div>
      </div>
      <div class="glass-card kpi-card">
        <div class="kpi-header"><span>Estimated Monthly Leak</span><i data-lucide="droplets" style="width:16px;height:16px;color:var(--amber);"></i></div>
        <div class="kpi-value" style="color:#FCD34D;">${formatMoney(data.estimated_monthly_leak, c)}</div>
        <div class="kpi-foot">From micro-spends, subscriptions &amp; surges</div>
      </div>
      <div class="glass-card kpi-card">
        <div class="kpi-header"><span>Annualized Leak Impact</span><i data-lucide="flame" style="width:16px;height:16px;color:var(--pink);"></i></div>
        <div class="kpi-value" style="color:#F9A8D4;">${formatMoney(data.estimated_annual_leak, c)}</div>
        <div class="kpi-foot">Potential 12-month savings opportunity</div>
      </div>
    </div>

    <div style="display:flex;flex-direction:column;gap:16px;">
      ${
        data.insights.length
          ? data.insights
              .map(
                (ins, idx) => `
          <div class="glass-card">
            <div class="card-title-row">
              <div>
                <span class="badge ${ins.severity === "high" ? "badge-red" : ins.severity === "medium" ? "badge-amber" : "badge-blue"}" style="margin-bottom:6px;">${escapeHtml(ins.type.replaceAll("_", " "))}</span>
                <h3 class="card-title">${escapeHtml(ins.title)}</h3>
              </div>
              <div style="text-align:right;">
                <div class="mono" style="font-size:1.1rem;font-weight:700;color:#67E8F9;">${formatMoney(ins.impact_amount, c)}</div>
                <div style="font-size:0.75rem;color:var(--text-muted);">${ins.transaction_count} supporting transactions</div>
              </div>
            </div>
            <p style="margin:0 0 8px;color:var(--text-primary);">${escapeHtml(ins.summary)}</p>
            <p style="margin:0 0 12px;color:#6EE7B7;font-size:0.86rem;"><strong>Actionable Recommendation:</strong> ${escapeHtml(ins.action)}</p>
            <button class="btn btn-secondary btn-sm toggle-ev-btn" data-idx="${idx}">
              <i data-lucide="eye"></i><span>View Supporting Transactions (${ins.supporting_transactions.length})</span>
            </button>
            <div id="ev-box-${idx}" style="display:none;margin-top:12px;" class="table-wrap">
              <table class="nx-table">
                <thead><tr><th>Date</th><th>Category</th><th>Notes</th><th>Method</th><th style="text-align:right;">Amount</th></tr></thead>
                <tbody>
                  ${ins.supporting_transactions
                    .map(
                      (t) => `<tr>
                        <td class="mono">${escapeHtml(t.date)}</td>
                        <td>${escapeHtml(t.category)}</td>
                        <td>${escapeHtml(t.notes)}</td>
                        <td>${escapeHtml(t.payment_method)}</td>
                        <td class="mono" style="text-align:right;">${formatMoney(t.converted_amount, c)}</td>
                      </tr>`
                    )
                    .join("")}
                </tbody>
              </table>
            </div>
          </div>`
              )
              .join("")
          : `<div class="glass-card empty-state">No hidden leaks or anomalies detected yet — your spending patterns look clean!</div>`
      }
    </div>
  `;
  refreshIcons();

  container.querySelectorAll(".toggle-ev-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const box = document.getElementById(`ev-box-${btn.dataset.idx}`);
      if (box) box.style.display = box.style.display === "none" ? "block" : "none";
    });
  });
}

export async function renderTimeMachine(container, ctx) {
  const c = ctx.currentCurrency;
  const defExtra = c === "INR" ? 3000 : 50;
  const defDaily = c === "INR" ? 120 : 3;

  container.innerHTML = `
    <div class="grid-sidebar-main">
      <div class="glass-card glow-border">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="history"></i><span>Scenario Parameters</span></h3></div>
        <div style="display:flex;flex-direction:column;gap:14px;">
          <div class="form-group">
            <label class="form-label">Shopping &amp; Entertainment Cut: <strong id="tm-shop-lbl" class="mono">30%</strong></label>
            <input id="tm-shop" type="range" min="0" max="90" step="5" value="30" class="range-slider" />
          </div>
          <div class="form-group">
            <label class="form-label">Extra Monthly Savings Boost (${c})</label>
            <input id="tm-extra" type="number" min="0" step="100" value="${defExtra}" class="form-control" />
          </div>
          <div class="form-group">
            <label class="form-label">Daily Micro-Spend Reduction (${c}/day)</label>
            <input id="tm-daily" type="number" min="0" step="10" value="${defDaily}" class="form-control" />
          </div>
          <div id="tm-baseline-box" style="padding:12px;border-radius:12px;background:rgba(255,255,255,0.03);font-size:0.82rem;color:var(--text-secondary);"></div>
        </div>
      </div>

      <div style="display:flex;flex-direction:column;gap:18px;">
        <div id="tm-cards" class="grid-2"></div>
        <div class="glass-card">
          <div class="card-title-row"><h3 class="card-title"><i data-lucide="bar-chart-2"></i><span>12-Month Cumulative Savings Comparison</span></h3></div>
          <div class="chart-box tall"><canvas id="tm-chart"></canvas></div>
        </div>
      </div>
    </div>
  `;
  refreshIcons();

  async function runTM() {
    const shop = Number(document.getElementById("tm-shop").value || 0);
    document.getElementById("tm-shop-lbl").textContent = `${shop}%`;
    const res = await apiFetch("/api/time-machine", {
      method: "POST",
      body: JSON.stringify({
        shopping_cut_pct: shop,
        extra_monthly_save: Number(document.getElementById("tm-extra").value || 0),
        daily_spend_cut: Number(document.getElementById("tm-daily").value || 0),
      }),
    });

    const cur = res.reporting_currency;
    const b = res.baseline;
    document.getElementById("tm-baseline-box").innerHTML = `
      <strong>Your Historical Baseline:</strong><br/>
      Avg Income: ${formatMoney(b.avg_monthly_income, cur)}/mo<br/>
      Avg Expense: ${formatMoney(b.avg_monthly_expense, cur)}/mo<br/>
      Avg Savings: ${formatMoney(b.avg_monthly_savings, cur)}/mo
    `;

    document.getElementById("tm-cards").innerHTML = res.scenarios
      .map(
        (s, idx) => `
        <div class="glass-card">
          <div class="card-title-row">
            <strong>${escapeHtml(s.name)}</strong>
            <span class="badge ${idx === 0 ? "badge-blue" : "badge-green"}">${idx === 0 ? "Baseline" : `${formatMoney(s.expense_diff, cur)}/mo exp`}</span>
          </div>
          <div style="display:flex;justify-content:space-between;margin-bottom:6px;">
            <span style="color:var(--text-secondary);font-size:0.84rem;">Monthly Savings</span>
            <strong class="mono">${formatMoney(s.monthly_savings, cur)}</strong>
          </div>
          <div style="display:flex;justify-content:space-between;margin-bottom:6px;">
            <span style="color:var(--text-secondary);font-size:0.84rem;">Annual Projected</span>
            <strong class="mono" style="color:#67E8F9;">${formatMoney(s.annual_savings, cur)}</strong>
          </div>
          <div style="font-size:0.78rem;color:var(--text-muted);">${escapeHtml(s.description)}</div>
        </div>`
      )
      .join("");

    renderChart("tm-chart", {
      type: "line",
      data: {
        labels: res.months_axis,
        datasets: res.scenarios.map((s, idx) => ({
          label: s.name,
          data: res.chart_series[s.key],
          borderColor: PALETTE[idx % PALETTE.length],
          tension: 0.3,
        })),
      },
      options: { scales: { x: { ticks: { color: "#9CA3B8" } }, y: { ticks: { color: "#9CA3B8" }, grid: { color: "rgba(255,255,255,0.05)" } } } },
    });
  }

  ["tm-shop", "tm-extra", "tm-daily"].forEach((id) => document.getElementById(id).addEventListener("input", runTM));
  await runTM();
}

export async function renderStressTest(container, ctx) {
  const c = ctx.currentCurrency;
  const defUnexp = c === "INR" ? 5000 : 100;

  container.innerHTML = `
    <div class="grid-sidebar-main">
      <div class="glass-card glow-border">
        <div class="card-title-row"><h3 class="card-title"><i data-lucide="shield-alert"></i><span>Shock Simulator</span></h3></div>
        <div style="display:flex;flex-direction:column;gap:14px;">
          <div class="form-group">
            <label class="form-label">Monthly Expense Surge: <strong id="st-surge-lbl" class="mono">+20%</strong></label>
            <input id="st-surge" type="range" min="0" max="100" step="5" value="20" class="range-slider" />
          </div>
          <div class="form-group">
            <label class="form-label">Monthly Income Drop: <strong id="st-drop-lbl" class="mono">0%</strong></label>
            <input id="st-drop" type="range" min="0" max="80" step="5" value="0" class="range-slider" />
          </div>
          <div class="form-group">
            <label class="form-label">Unexpected Single Expense (${c})</label>
            <input id="st-unexp" type="number" min="0" step="500" value="${defUnexp}" class="form-control" />
          </div>
          <div class="form-group">
            <label class="form-label">Stack Additional Shocks</label>
            <label style="display:flex;align-items:center;gap:8px;font-size:0.84rem;cursor:pointer;">
              <input type="checkbox" class="st-extra-chk" value="${c === "INR" ? 8000 : 150}" data-name="Medical Bill" /> Medical Emergency (${formatMoney(c === "INR" ? 8000 : 150, c)})
            </label>
            <label style="display:flex;align-items:center;gap:8px;font-size:0.84rem;cursor:pointer;">
              <input type="checkbox" class="st-extra-chk" value="${c === "INR" ? 12000 : 250}" data-name="Laptop/Phone Repair" /> Device Repair (${formatMoney(c === "INR" ? 12000 : 250, c)})
            </label>
            <label style="display:flex;align-items:center;gap:8px;font-size:0.84rem;cursor:pointer;">
              <input type="checkbox" class="st-extra-chk" value="${c === "INR" ? 6000 : 120}" data-name="Urgent Travel" /> Urgent Family Travel (${formatMoney(c === "INR" ? 6000 : 120, c)})
            </label>
          </div>
        </div>
      </div>

      <div style="display:flex;flex-direction:column;gap:18px;">
        <div class="kpi-grid" style="margin-bottom:0;">
          <div class="glass-card kpi-card">
            <div class="kpi-header"><span>Resilience Rating</span></div>
            <div id="st-severity" class="kpi-value" style="font-size:1.25rem;">—</div>
            <div id="st-runway" class="kpi-foot">—</div>
          </div>
          <div class="glass-card kpi-card">
            <div class="kpi-header"><span>Remaining Balance</span></div>
            <div id="st-rem-bal" class="kpi-value">—</div>
            <div id="st-base-bal" class="kpi-foot">—</div>
          </div>
          <div class="glass-card kpi-card">
            <div class="kpi-header"><span>Post-Shock Savings</span></div>
            <div id="st-rem-sav" class="kpi-value">—</div>
            <div id="st-budget-imp" class="kpi-foot">—</div>
          </div>
        </div>

        <div class="glass-card">
          <div class="card-title-row"><h3 class="card-title"><i data-lucide="bar-chart"></i><span>Baseline vs Stressed Cashflow</span></h3></div>
          <div class="chart-box"><canvas id="st-chart"></canvas></div>
        </div>

        <div class="glass-card">
          <div class="card-title-row"><h3 class="card-title"><i data-lucide="lightbulb"></i><span>Suggested Recovery Adjustments</span></h3></div>
          <ul id="st-suggestions" style="margin:0;padding-left:20px;display:flex;flex-direction:column;gap:8px;color:var(--text-secondary);"></ul>
        </div>
      </div>
    </div>
  `;
  refreshIcons();

  async function runST() {
    const surge = Number(document.getElementById("st-surge").value || 0);
    const drop = Number(document.getElementById("st-drop").value || 0);
    document.getElementById("st-surge-lbl").textContent = `+${surge}%`;
    document.getElementById("st-drop-lbl").textContent = `-${drop}%`;

    const extraShocks = Array.from(document.querySelectorAll(".st-extra-chk:checked")).map((chk) => ({
      name: chk.dataset.name,
      amount: Number(chk.value),
    }));

    const res = await apiFetch("/api/stress-test", {
      method: "POST",
      body: JSON.stringify({
        expense_surge_pct: surge,
        income_drop_pct: drop,
        unexpected_expense: Number(document.getElementById("st-unexp").value || 0),
        extra_shocks: extraShocks,
      }),
    });

    const cur = res.reporting_currency;
    const r = res.results;
    const b = res.baseline;

    const sevEl = document.getElementById("st-severity");
    sevEl.textContent = r.severity_label;
    sevEl.style.color = r.severity === "critical" ? "#FCA5A5" : r.severity === "warning" ? "#FCD34D" : "#6EE7B7";

    document.getElementById("st-runway").textContent =
      r.runway_months !== null ? `Estimated emergency runway: ${r.runway_months} months` : "Add expenses to compute runway";
    document.getElementById("st-rem-bal").textContent = formatMoney(r.remaining_balance, cur);
    document.getElementById("st-base-bal").textContent = `Baseline balance: ${formatMoney(b.current_balance, cur)}`;
    document.getElementById("st-rem-sav").textContent = formatMoney(r.remaining_monthly_savings, cur);
    document.getElementById("st-rem-sav").style.color = r.remaining_monthly_savings < 0 ? "#FCA5A5" : "#6EE7B7";
    document.getElementById("st-budget-imp").textContent =
      r.budget_impact_percent !== null ? `Budget utilization under shock: ${r.budget_impact_percent}%` : "No monthly budget configured";

    document.getElementById("st-suggestions").innerHTML = res.suggested_adjustments.map((s) => `<li>${escapeHtml(s)}</li>`).join("");

    renderChart("st-chart", {
      type: "bar",
      data: {
        labels: ["Monthly Income", "Monthly Outflow", "Monthly Savings"],
        datasets: [
          {
            label: "Normal Baseline",
            data: [b.month_income, b.month_expenses, b.monthly_savings],
            backgroundColor: "#3B82F6",
            borderRadius: 6,
          },
          {
            label: "Under Stress Shock",
            data: [r.stressed_income, r.total_stressed_outflow, r.remaining_monthly_savings],
            backgroundColor: "#EC4899",
            borderRadius: 6,
          },
        ],
      },
      options: { scales: { x: { ticks: { color: "#9CA3B8" } }, y: { ticks: { color: "#9CA3B8" }, grid: { color: "rgba(255,255,255,0.05)" } } } },
    });
  }

  ["st-surge", "st-drop", "st-unexp"].forEach((id) => document.getElementById(id).addEventListener("input", runST));
  document.querySelectorAll(".st-extra-chk").forEach((chk) => chk.addEventListener("change", runST));
  await runST();
}
