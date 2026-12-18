(function () {
  if (window.lucide) {
    window.lucide.createIcons();
  }

  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";
  const errorBox = document.getElementById("auth-error");
  const loginForm = document.getElementById("login-form");
  const registerForm = document.getElementById("register-form");
  const tabs = document.querySelectorAll(".auth-tab");

  function showError(msg) {
    errorBox.textContent = msg;
    errorBox.style.display = "block";
  }

  function clearError() {
    errorBox.style.display = "none";
  }

  function switchTab(mode) {
    clearError();
    tabs.forEach((t) => t.classList.toggle("active", t.dataset.tab === mode));
    if (mode === "register") {
      loginForm.style.display = "none";
      registerForm.style.display = "flex";
    } else {
      registerForm.style.display = "none";
      loginForm.style.display = "flex";
    }
  }

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => switchTab(tab.dataset.tab));
  });

  // Initial state fix when Jinja sets inline display
  const activeTab = document.querySelector(".auth-tab.active")?.dataset.tab || "login";
  switchTab(activeTab);

  // Password visibility toggles
  document.querySelectorAll(".pw-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = document.getElementById(btn.dataset.target);
      if (!input) return;
      const isHidden = input.type === "password";
      input.type = isHidden ? "text" : "password";
      btn.innerHTML = `<i data-lucide="${isHidden ? "eye-off" : "eye"}"></i>`;
      if (window.lucide) window.lucide.createIcons();
    });
  });

  async function submitAuth(url, payload) {
    const res = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || "Authentication failed.");
    }
    window.location.href = "/app";
  }

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearError();
    const email = document.getElementById("login-email").value.trim();
    const password = document.getElementById("login-password").value;
    if (!email || !password) {
      showError("Please enter both email and password.");
      return;
    }
    try {
      await submitAuth("/api/auth/login", { email, password });
    } catch (err) {
      showError(err.message);
    }
  });

  registerForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearError();
    const full_name = document.getElementById("reg-name").value.trim();
    const email = document.getElementById("reg-email").value.trim();
    const password = document.getElementById("reg-password").value;
    const confirm_password = document.getElementById("reg-confirm").value;

    if (full_name.length < 2) {
      showError("Full name must be at least 2 characters.");
      return;
    }
    if (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) {
      showError("Password must be at least 8 characters and contain both letters and numbers.");
      return;
    }
    if (password !== confirm_password) {
      showError("Passwords do not match.");
      return;
    }
    try {
      await submitAuth("/api/auth/register", { full_name, email, password, confirm_password });
    } catch (err) {
      showError(err.message);
    }
  });
})();
