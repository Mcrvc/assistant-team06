/* Frontend-only auth guard.
 *
 * Keeps guest users out of protected navigation links and interview-start
 * actions by opening a sign-in prompt instead of navigating. It deliberately
 * reads the same Supabase session that js/api.js uses and works alongside
 * js/app.js (which remains the authoritative server-side session check).
 */
(() => {
  "use strict";

  const USERNAME_KEY = "yourin:username";
  const READY_TIMEOUT_MS = 2000;
  const PROTECTED_PAGES = new Set(["dashboard", "storage", "system-feedback", "interview"]);
  const PROTECTED_SELECTOR = [
    'a[href="dashboard.html"]',
    'a[href="storage.html"]',
    'a[href="system-feedback.html"]',
    'a[href="interview.html"]',
    "[data-auth-required]",
    "[data-new-interview]",
    "[data-start-interview]"
  ].join(",");

  function storageGet(key) {
    try { return window.localStorage.getItem(key); } catch (_) { return null; }
  }

  // Supabase v2 persists the session as JSON under "sb-<project-ref>-auth-token".
  // This is the same session js/api.js reads; it is only used as a fast,
  // synchronous hint so a click can be cancelled before the browser navigates.
  function hasPersistedSession() {
    try {
      const storage = window.localStorage;
      for (let index = 0; index < storage.length; index += 1) {
        const key = storage.key(index);
        if (!key || !/^sb-.+-auth-token$/.test(key)) continue;
        const raw = storage.getItem(key);
        if (!raw) continue;
        const session = JSON.parse(raw);
        if (!session || !session.user) continue;
        const expiresAt = Number(session.expires_at);
        if (Number.isFinite(expiresAt) && expiresAt * 1000 > Date.now()) return true;
      }
    } catch (_) { /* Storage may be disabled or contain unexpected data. */ }
    return false;
  }

  let authenticatedHint = hasPersistedSession();

  async function refreshAuthState() {
    const api = window.YourinAPI;
    if (!api || typeof api.getCurrentUser !== "function" || !window.YourinAPIReady) {
      syncAuthControls(authenticatedHint);
      return;
    }
    try {
      const ready = Promise.race([
        window.YourinAPIReady.then(() => true, () => false),
        new Promise(resolve => window.setTimeout(() => resolve(false), READY_TIMEOUT_MS))
      ]);
      if (await ready) authenticatedHint = Boolean(await api.getCurrentUser());
    } catch (_) { /* Keep the local session hint when the API is unavailable. */ }
    syncAuthControls(authenticatedHint);
  }

  function syncAuthControls(isAuthenticated) {
    document.querySelectorAll("[data-auth-visible]").forEach(element => {
      element.hidden = (element.dataset.authVisible === "auth") !== Boolean(isAuthenticated);
    });
    if (document.body?.dataset?.page === "index") {
      document.querySelectorAll('.header-nav a[data-nav="dashboard"]').forEach(link => {
        link.setAttribute("href", isAuthenticated ? "dashboard.html" : "index.html");
      });
    }
  }

  let modal = null;
  let previouslyFocused = null;

  function buildModal() {
    const backdrop = document.createElement("div");
    backdrop.className = "dialog-backdrop auth-guard-backdrop";
    backdrop.hidden = true;
    backdrop.innerHTML = `
      <div class="auth-guard-modal" role="dialog" aria-modal="true"
           aria-labelledby="auth-guard-title" aria-describedby="auth-guard-message">
        <button type="button" class="auth-guard-close" data-auth-guard-close aria-label="Close sign-in prompt">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
               stroke-width="2" stroke-linecap="round" aria-hidden="true">
            <line x1="18" y1="6" x2="6" y2="18"></line>
            <line x1="6" y1="6" x2="18" y2="18"></line>
          </svg>
        </button>
        <span class="auth-guard-icon" aria-hidden="true">
          <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor"
               stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <rect x="4" y="10" width="16" height="11" rx="3"></rect>
            <path d="M8 10V7a4 4 0 0 1 8 0v3"></path>
            <circle cx="12" cy="15.5" r="1.4"></circle>
          </svg>
        </span>
        <h2 id="auth-guard-title">Sign in required</h2>
        <p id="auth-guard-message">Please sign in or create an account to start an interview or access your dashboard.</p>
        <div class="auth-guard-actions">
          <a class="btn btn-primary" href="sign-in.html" data-auth-guard-signin>Sign In</a>
          <a class="btn btn-secondary" href="sign-up.html">Sign Up</a>
        </div>
      </div>`;

    backdrop.addEventListener("click", event => {
      if (event.target === backdrop || event.target.closest("[data-auth-guard-close]")) {
        closeSignInPrompt();
      }
    });
    document.body.appendChild(backdrop);
    return backdrop;
  }

  function openSignInPrompt() {
    const backdrop = modal || (modal = buildModal());
    previouslyFocused = document.activeElement;
    backdrop.hidden = false;
    document.body.classList.add("auth-guard-open");
    const signIn = backdrop.querySelector("[data-auth-guard-signin]");
    if (signIn) signIn.focus();
  }

  function closeSignInPrompt() {
    if (!modal || modal.hidden) return;
    modal.hidden = true;
    document.body.classList.remove("auth-guard-open");
    if (previouslyFocused && typeof previouslyFocused.focus === "function") {
      previouslyFocused.focus();
    }
    previouslyFocused = null;
  }

  document.addEventListener("keydown", event => {
    if (!modal || modal.hidden) return;
    if (event.key === "Escape") {
      event.preventDefault();
      closeSignInPrompt();
      return;
    }
    if (event.key !== "Tab") return;
    const focusable = [...modal.querySelectorAll('a[href], button:not([disabled])')];
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });

  // Capture phase runs before the page's own handlers, so the navigation can
  // be cancelled synchronously for guests before the browser follows the link.
  document.addEventListener("click", event => {
    if (event.defaultPrevented || event.button !== 0) return;
    const trigger = event.target.closest ? event.target.closest(PROTECTED_SELECTOR) : null;
    if (!trigger || authenticatedHint) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    openSignInPrompt();
  }, true);

  const page = document.body.dataset.page;

  function afterDeferredScripts() {
    // Deferred js/api.js / js/app.js have run by DOMContentLoaded, so the
    // canonical session check is available here when the page loads them.
    refreshAuthState();

    if (new URLSearchParams(window.location.search).get("auth") === "1" && !authenticatedHint) {
      openSignInPrompt();
      window.history.replaceState(null, "", window.location.pathname);
    }

    // Fallback only: js/app.js normally guards these routes against the live
    // session. If it failed to load, still stop a guest from seeing an empty view.
    if (PROTECTED_PAGES.has(page) && !window.YourinAPI && !hasPersistedSession()) {
      window.location.replace("index.html?auth=1");
    }
  }

  // Initial (synchronous) state avoids a flash of the wrong auth controls.
  syncAuthControls(authenticatedHint);
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", afterDeferredScripts, { once: true });
  } else {
    afterDeferredScripts();
  }

  window.YourinAuthGuard = {
    isAuthenticated: () => refreshAuthState().then(() => authenticatedHint),
    hasPersistedSession,
    openSignInPrompt,
    closeSignInPrompt
  };
})();
