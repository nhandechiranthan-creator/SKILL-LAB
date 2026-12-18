import { apiFetch, escapeHtml, refreshIcons, showToast } from "./api.js";
import { destroyAllCharts } from "./charts.js";
import { renderAnalytics, renderBudgets, renderOverview, renderTransactions } from "./modules/views_core.js";
import { renderAgentCentre, renderAutopilot, renderReceiptScanner } from "./modules/views_agents.js";
import { renderUpiSync } from "./modules/views_upi_sync.js";
import {
  renderFutureWallet,
  renderInvisibleMoney,
  renderSpendingDna,
  renderStressTest,
  renderTimeMachine,
} from "./modules/views_intelligence.js";
import {
  renderAssistant,
  renderCurrency,
  renderMissions,
  renderReports,
  renderSettings,
} from "./modules/views_planning.js";

const VIEW_META = {
  overview: { title: "Overview", subtitle: "Agentic AI Powered Intelligent Expense Management & Financial Planning" },
  transactions: { title: "Transactions", subtitle: "Complete multi-currency CRUD ledger with instant search & filters" },
  "upi-sync": { title: "Smart UPI Sync", subtitle: "Statement import for Google Pay, PhonePe, Paytm & Bank Statements with AI review" },
  income: { title: "Income", subtitle: "Track salaries, freelance payouts, and active cash inflows" },
  budgets: { title: "Budgets", subtitle: "Monthly limits, category caps, and threshold alerts" },
  analytics: { title: "Analytics", subtitle: "Deep category rankings, payment method velocity & cashflow" },
  autopilot: { title: "Financial Autopilot", subtitle: "Multi-agent planning, verification & user-approved financial automation" },
  "agent-centre": { title: "AI Agent Centre", subtitle: "Live specialized agent activity log, tools & pending approvals" },
  "future-wallet": { title: "Future Wallet", subtitle: "30, 90 & 365-day daily savings & goal acceleration simulator (Estimate)" },
  "spending-dna": { title: "Spending DNA", subtitle: "Behavioral spending profile, consistency score & frequency signatures" },
  "invisible-money": { title: "Invisible Money Detector", subtitle: "Micro-spend, subscription, surge & outlier audit backed by ledger records" },
  "time-machine": { title: "Financial Time Machine", subtitle: "Compare habit scenarios across monthly & annual horizons" },
  "stress-test": { title: "Financial Stress Test", subtitle: "Simulate expense surges, income drops & emergency shocks" },
  missions: { title: "Savings Goals", subtitle: "Goal-based milestones with automated completion projections" },
  "receipt-scanner": { title: "Receipt Scanner", subtitle: "Agent F OCR extraction with user verification before ledger entry" },
  currency: { title: "Currency Converter", subtitle: "Global 20-currency intelligence with live/cached rate provenance" },
  assistant: { title: "AI Assistant", subtitle: "Orchestrator-backed financial assistant grounded in your ledger" },
  reports: { title: "Reports", subtitle: "Weekly, monthly & annual statements with CSV and PDF export" },
  settings: { title: "Settings", subtitle: "Profile, password, AI engine & demo portfolio controls" },
};

const bootstrap = window.NEXORA_BOOTSTRAP;
let currentView = (window.location.hash || "#overview").replace("#", "");
if (!VIEW_META[currentView]) currentView = "overview";

const ctx = {
  currentCurrency: bootstrap.user?.preferred_currency || "INR",
  navigate,
  reloadCurrentView: () => renderView(currentView),
  openTxModal,
  openAiDrawer,
  updateRateBadge,
};

function updateRateBadge(rateInfo) {
  const badge = document.getElementById("global-rate-badge");
  if (!badge || !rateInfo) return;
  const isLive = Boolean(rateInfo.is_live);
  badge.className = `badge ${isLive ? "badge-green" : "badge-amber"}`;
  badge.title = rateInfo.status_label || "";
  const span = badge.querySelector(".rate-pill-text");
  if (span) {
    span.textContent = isLive ? "Live FX Rates" : "Cached FX Rates";
  }
}

async function renderView(viewName) {
  if (!VIEW_META[viewName]) viewName = "overview";
  currentView = viewName;
  window.location.hash = viewName;

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });

  const meta = VIEW_META[viewName];
  document.getElementById("view-title").textContent = meta.title;
  document.getElementById("view-subtitle").textContent = meta.subtitle;

  document.getElementById("sidebar").classList.remove("open");
  document.getElementById("sidebar-overlay").classList.remove("open");

  const container = document.getElementById("view-container");
  destroyAllCharts();
  container.innerHTML = `<div class="glass-card" style="text-align:center;padding:42px;color:var(--text-secondary);">Loading ${meta.title}...</div>`;

  try {
    switch (viewName) {
      case "overview":
        await renderOverview(container, ctx);
        break;
      case "transactions":
        await renderTransactions(container, ctx, "all");
        break;
      case "upi-sync":
        await renderUpiSync(container, ctx);
        break;
      case "income":
        await renderTransactions(container, ctx, "income");
        break;
      case "budgets":
        await renderBudgets(container, ctx);
        break;
      case "analytics":
        await renderAnalytics(container, ctx);
        break;
      case "autopilot":
        await renderAutopilot(container, ctx);
        break;
      case "agent-centre":
        await renderAgentCentre(container, ctx);
        break;
      case "future-wallet":
        await renderFutureWallet(container, ctx);
        break;
      case "spending-dna":
        await renderSpendingDna(container, ctx);
        break;
      case "invisible-money":
        await renderInvisibleMoney(container, ctx);
        break;
      case "time-machine":
        await renderTimeMachine(container, ctx);
        break;
      case "stress-test":
        await renderStressTest(container, ctx);
        break;
      case "missions":
        await renderMissions(container, ctx);
        break;
      case "receipt-scanner":
        await renderReceiptScanner(container, ctx);
        break;
      case "currency":
        await renderCurrency(container, ctx);
        break;
      case "assistant":
        await renderAssistant(container, ctx);
        break;
      case "reports":
        await renderReports(container, ctx);
        break;
      case "settings":
        await renderSettings(container, ctx);
        break;
    }

    if (window.gsap) {
      gsap.from("#view-container > *", { y: 10, opacity: 0, duration: 0.3, stagger: 0.04, ease: "power2.out", clearProps: "transform" });
    }
  } catch (err) {
    container.innerHTML = `<div class="glass-card" style="border-color:rgba(239,68,68,0.45);color:#FECACA;">Error loading ${meta.title}: ${err.message}</div>`;
  }
}

function navigate(viewName) {
  renderView(viewName);
}

// Transaction Add/Edit Modal
const txModal = document.getElementById("tx-modal");
const txTypeEl = document.getElementById("tx-type");
const txCatEl = document.getElementById("tx-category");

function populateCategories(type, selected = null) {
  const list = type === "income" ? bootstrap.incomeCategories : bootstrap.expenseCategories;
  txCatEl.innerHTML = list.map((c) => `<option value="${c}">${c}</option>`).join("");
  if (selected && list.includes(selected)) txCatEl.value = selected;
}

function openTxModal(tx = null) {
  const isEdit = Boolean(tx && tx.id);
  document.getElementById("tx-modal-title").innerHTML = `<i data-lucide="${isEdit ? "pencil" : "plus-circle"}"></i><span>${isEdit ? "Edit Transaction" : "Add Transaction"}</span>`;
  document.getElementById("tx-edit-id").value = isEdit ? tx.id : "";
  const type = tx?.tx_type || "expense";
  txTypeEl.value = type;
  populateCategories(type, tx?.category);
  document.getElementById("tx-date").value = tx?.tx_date || new Date().toISOString().slice(0, 10);
  document.getElementById("tx-amount").value = isEdit ? tx.original_amount : "";
  document.getElementById("tx-currency").value = tx?.original_currency || ctx.currentCurrency;
  document.getElementById("tx-method").value = tx?.payment_method || "UPI";
  document.getElementById("tx-notes").value = tx?.notes || "";
  txModal.classList.add("open");
  refreshIcons();
}

function closeTxModal() {
  txModal.classList.remove("open");
}

txTypeEl.addEventListener("change", () => populateCategories(txTypeEl.value));
document.getElementById("quick-add-tx-btn").addEventListener("click", () => openTxModal());
document.getElementById("close-tx-modal").addEventListener("click", closeTxModal);
document.getElementById("cancel-tx-modal").addEventListener("click", closeTxModal);

document.getElementById("tx-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const editId = document.getElementById("tx-edit-id").value;
  const payload = {
    tx_type: txTypeEl.value,
    tx_date: document.getElementById("tx-date").value,
    amount: Number(document.getElementById("tx-amount").value),
    currency: document.getElementById("tx-currency").value,
    category: txCatEl.value,
    payment_method: document.getElementById("tx-method").value,
    notes: document.getElementById("tx-notes").value.trim(),
  };

  try {
    if (editId) {
      await apiFetch(`/api/transactions/${editId}`, { method: "PUT", body: JSON.stringify(payload) });
      showToast("Transaction updated.");
    } else {
      await apiFetch("/api/transactions", { method: "POST", body: JSON.stringify(payload) });
      showToast("Transaction recorded.");
    }
    closeTxModal();
    ctx.reloadCurrentView();
  } catch (err) {
    showToast(err.message, true);
  }
});

// Integrated AI Financial Assistant Drawer
const aiDrawerModal = document.getElementById("ai-drawer-modal");
const aiDrawerMessages = document.getElementById("ai-drawer-messages");

async function openAiDrawer() {
  aiDrawerModal.classList.add("open");
  refreshIcons();
  try {
    const hist = await apiFetch("/api/ai/history");
    document.getElementById("ai-drawer-status").textContent = hist.status.label;
    const msgs = hist.messages || [];
    aiDrawerMessages.innerHTML = msgs.length
      ? msgs
          .map(
            (m) => `
          <div class="chat-bubble ${m.role}">
            ${m.role === "assistant" ? `<div style="font-size:0.68rem;color:var(--cyan);margin-bottom:3px;font-weight:600;">Expense Tracker AI (${escapeHtml(m.engine_mode)})</div>` : ""}
            <div>${escapeHtml(m.message).replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")}</div>
          </div>`
          )
          .join("")
      : `<div class="chat-bubble assistant">Ask any question or click a prompt chip above. Complex planning requests automatically invoke our Central Agent Orchestrator.</div>`;
    aiDrawerMessages.scrollTop = aiDrawerMessages.scrollHeight;
  } catch (err) {
    showToast(err.message, true);
  }
}

async function askAiFromDrawer(q) {
  if (!q) return;
  const userDiv = document.createElement("div");
  userDiv.className = "chat-bubble user";
  userDiv.textContent = q;
  aiDrawerMessages.appendChild(userDiv);
  aiDrawerMessages.scrollTop = aiDrawerMessages.scrollHeight;

  try {
    const res = await apiFetch("/api/ai/ask", { method: "POST", body: JSON.stringify({ question: q }) });
    const botDiv = document.createElement("div");
    botDiv.className = "chat-bubble assistant";
    const hasRun = res.orchestrated_run && (res.orchestrated_run.proposals || []).length > 0;
    botDiv.innerHTML = `
      <div style="font-size:0.68rem;color:var(--cyan);margin-bottom:3px;font-weight:600;">${escapeHtml(res.engine_label)}</div>
      <div>${escapeHtml(res.answer).replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")}</div>
      ${hasRun ? `<div style="margin-top:8px;"><button type="button" class="btn btn-primary btn-sm ai-go-ap">Review Proposals in Financial Autopilot</button></div>` : ""}
    `;
    aiDrawerMessages.appendChild(botDiv);
    aiDrawerMessages.scrollTop = aiDrawerMessages.scrollHeight;
    botDiv.querySelector(".ai-go-ap")?.addEventListener("click", () => {
      aiDrawerModal.classList.remove("open");
      navigate("autopilot");
    });
  } catch (err) {
    showToast(err.message, true);
  }
}

document.getElementById("open-ai-drawer-btn").addEventListener("click", openAiDrawer);
document.getElementById("close-ai-drawer").addEventListener("click", () => aiDrawerModal.classList.remove("open"));
document.getElementById("ai-drawer-clear").addEventListener("click", async () => {
  await apiFetch("/api/ai/history", { method: "DELETE" });
  aiDrawerMessages.innerHTML = `<div class="chat-bubble assistant">Conversation cleared.</div>`;
});
document.getElementById("ai-drawer-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const inp = document.getElementById("ai-drawer-input");
  const q = inp.value.trim();
  inp.value = "";
  await askAiFromDrawer(q);
});
document.querySelectorAll(".ai-drawer-chip").forEach((chip) => {
  chip.addEventListener("click", () => askAiFromDrawer(chip.dataset.q));
});

// Sidebar Navigation
document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => navigate(btn.dataset.view));
});

document.getElementById("open-sidebar-btn").addEventListener("click", () => {
  document.getElementById("sidebar").classList.add("open");
  document.getElementById("sidebar-overlay").classList.add("open");
});

const closeSidebar = () => {
  document.getElementById("sidebar").classList.remove("open");
  document.getElementById("sidebar-overlay").classList.remove("open");
};
document.getElementById("close-sidebar-btn").addEventListener("click", closeSidebar);
document.getElementById("sidebar-overlay").addEventListener("click", closeSidebar);

// Global Currency Switcher
document.getElementById("global-currency-select").addEventListener("change", async (e) => {
  const newCurr = e.target.value;
  try {
    await apiFetch("/api/currency/preference", {
      method: "PUT",
      body: JSON.stringify({ currency: newCurr }),
    });
    ctx.currentCurrency = newCurr;
    showToast(`Reporting currency switched to ${newCurr}.`);
    ctx.reloadCurrentView();
  } catch (err) {
    showToast(err.message, true);
  }
});

// Logout
document.getElementById("logout-btn").addEventListener("click", async () => {
  try {
    await apiFetch("/api/auth/logout", { method: "POST" });
  } finally {
    window.location.href = "/";
  }
});

// Init
refreshIcons();
apiFetch("/api/currency/rates").then(updateRateBadge).catch(() => {});
renderView(currentView);
