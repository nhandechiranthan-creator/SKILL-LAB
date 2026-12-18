export function getCsrfToken() {
  return document.querySelector('meta[name="csrf-token"]')?.content || "";
}

export function showToast(message, isError = false) {
  const stack = document.getElementById("toast-stack");
  if (!stack) return;
  const el = document.createElement("div");
  el.className = `toast${isError ? " error" : ""}`;
  el.textContent = message;
  stack.appendChild(el);
  setTimeout(() => el.remove(), 3600);
}

export async function apiFetch(url, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = Object.assign({}, options.headers || {});
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    headers["X-CSRF-Token"] = getCsrfToken();
  }
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(url, { ...options, headers });
  if (res.status === 401) {
    window.location.href = "/auth";
    throw new Error("Session expired. Please sign in again.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

export function formatMoney(amount, currencyCode = "INR") {
  const num = Number(amount || 0);
  const currencies = window.NEXORA_BOOTSTRAP?.currencies || {};
  const meta = currencies[currencyCode] || { symbol: `${currencyCode} `, locale: "en-IN" };
  const locale = currencyCode === "INR" ? "en-IN" : (meta.locale || "en-US");
  const absFormatted = new Intl.NumberFormat(locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Math.abs(num));
  const prefix = num < 0 ? "-" : "";
  return `${prefix}${meta.symbol}${absFormatted}`;
}

export function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function refreshIcons() {
  if (window.lucide) {
    window.lucide.createIcons();
  }
}
