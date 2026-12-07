/* Shared waiting states: overlay + spinner, rotated status steps, Render cold start. */
(() => {
  "use strict";

  const COLD_START_AFTER = 5000;
  const COLD_START_TEXT = "Free Render instances sleep when idle. This can take up to a minute — your work is not lost.";
  const RECENT_SERVER_REPLY_MS = 10 * 60 * 1000;

  function hasRecentServerReply() {
    try {
      const raw = sessionStorage.getItem("yourin:lastServerReplyAt");
      const ts = raw ? Number(raw) : 0;
      return Number.isFinite(ts) && ts > 0 && (Date.now() - ts) < RECENT_SERVER_REPLY_MS;
    } catch (_) {
      return false;
    }
  }

  const DEMOS = {
    questions: {
      title: "Creating your interview",
      detail: "Researching the role and writing your questions.",
      steps: [
        "Researching the role and company…",
        "Reading your CV for relevant experience…",
        "Writing targeted questions…",
        "Preparing what you'll be assessed on…"
      ],
      stepInterval: 2000,
      hideAfter: 8000
    },
    report: {
      title: "Grading your answers",
      detail: "Comparing each answer with the criteria for this role.",
      steps: [
        "Reading your answers against the role criteria…",
        "Checking every score against your own words…",
        "Writing feedback and a recommendation…",
        "Building your final report…"
      ],
      stepInterval: 2000,
      hideAfter: 8000
    },
    "cold-start": {
      title: "Waking up the server",
      detail: "The backend is starting after a period of inactivity.",
      coldStartAfter: 0,
      hideAfter: 12000
    },
    loading: {
      title: "Loading…",
      detail: "Fetching your data from the server.",
      hideAfter: 8000
    }
  };

  let overlay = null;
  let els = null;
  let current = null;
  let restoreFocus = null;

  function build() {
    overlay = document.createElement("div");
    overlay.className = "loading-overlay";
    overlay.hidden = true;
    overlay.innerHTML = [
      '<div class="loading-card" role="alertdialog" aria-modal="true" aria-labelledby="loading-title" aria-describedby="loading-detail" tabindex="-1">',
      '  <div class="loading-visual" aria-hidden="true">',
      '    <span class="loading-ring"></span>',
      '    <img class="loading-logo" src="assets/logo.svg" alt="">',
      '  </div>',
      '  <p class="loading-eyebrow" data-loading-eyebrow>Please wait</p>',
      '  <h2 class="loading-title" id="loading-title" data-loading-title>Working…</h2>',
      '  <p class="loading-detail" id="loading-detail" data-loading-detail></p>',
      '  <div class="loading-bar" aria-hidden="true"><span></span></div>',
      '  <p class="loading-cold" data-loading-cold hidden>',
      '    <strong>Waking up the demo server…</strong>',
      '    <span data-loading-cold-text></span>',
      '    <span class="loading-elapsed" data-loading-elapsed>0s</span>',
      '  </p>',
      '  <button class="btn btn-quiet btn-sm loading-cancel" type="button" data-loading-cancel hidden>Cancel</button>',
      '</div>'
    ].join("");
    document.body.appendChild(overlay);

    els = {
      card: overlay.querySelector(".loading-card"),
      eyebrow: overlay.querySelector("[data-loading-eyebrow]"),
      title: overlay.querySelector("[data-loading-title]"),
      detail: overlay.querySelector("[data-loading-detail]"),
      cold: overlay.querySelector("[data-loading-cold]"),
      coldText: overlay.querySelector("[data-loading-cold-text]"),
      elapsed: overlay.querySelector("[data-loading-elapsed]"),
      cancel: overlay.querySelector("[data-loading-cancel]")
    };

    overlay.addEventListener("keydown", onKeydown);
    els.cancel.addEventListener("click", () => {
      if (!current) return;
      if (typeof current.options.onCancel === "function") current.options.onCancel();
      hide();
    });
  }

  function setDetail(text) {
    if (!text || !els) return;
    els.detail.classList.remove("is-swapping");
    void els.detail.offsetWidth;
    els.detail.textContent = text;
    els.detail.classList.add("is-swapping");
  }

  function markColdStart() {
    if (!current || overlay.hidden) return;
    if (current.stepTimer) {
      clearInterval(current.stepTimer);
      current.stepTimer = null;
    }
    overlay.classList.add("is-cold-start");
    els.cold.hidden = false;
    els.coldText.textContent = current.options.coldStartText;

    const started = current.startedAt;
    current.elapsedTimer = setInterval(() => {
      els.elapsed.textContent = Math.round((Date.now() - started) / 1000) + "s";
    }, 500);
  }

  function clearTimers() {
    if (!current) return;
    ["stepTimer", "coldTimer", "elapsedTimer", "hideTimer", "tipTimer", "tipDelay"].forEach(key => {
      if (current[key]) {
        clearTimeout(current[key]);
        clearInterval(current[key]);
        current[key] = null;
      }
    });
  }

  function show(options = {}) {
    if (!overlay) build();
    if (current) hide();

    const opts = Object.assign({
      title: "Working…",
      eyebrow: "Please wait",
      detail: "",
      steps: null,
      stepInterval: 1800,
      coldStartAfter: COLD_START_AFTER,
      coldStartText: COLD_START_TEXT,
      cancelLabel: "Cancel",
      onCancel: null,
      hideAfter: 0
    }, options);

    current = { options: opts, stepIndex: 0, startedAt: Date.now() };

    overlay.hidden = false;
    overlay.classList.remove("is-cold-start");
    els.title.textContent = opts.title;
    els.eyebrow.textContent = opts.eyebrow;
    els.detail.textContent = opts.detail || (opts.steps && opts.steps[0]) || "";
    els.cold.hidden = true;
    els.coldText.textContent = opts.coldStartText;
    els.elapsed.textContent = "0s";
    els.cancel.hidden = !opts.onCancel;
    if (opts.onCancel) els.cancel.textContent = opts.cancelLabel;

    restoreFocus = document.activeElement;
    document.body.classList.add("has-loading");
    const main = document.querySelector("main");
    if (main) main.setAttribute("aria-busy", "true");
    requestAnimationFrame(() => els.card.focus({ preventScroll: true }));

    if (opts.steps && opts.steps.length > 1) {
      current.stepTimer = setInterval(() => {
        if (!current) return;
        current.stepIndex = (current.stepIndex + 1) % opts.steps.length;
        setDetail(opts.steps[current.stepIndex]);
      }, opts.stepInterval);
    }

    if (typeof opts.coldStartAfter === "number" && opts.coldStartAfter >= 0
        && (opts.coldStartAfter === 0 || !hasRecentServerReply())) {
      current.coldTimer = setTimeout(markColdStart, opts.coldStartAfter);
    }

    let tip = overlay.querySelector(".loading-tip");
    if (!tip) {
      tip = document.createElement("p");
      tip.className = "loading-tip";
      els.card.append(tip);
    }
    tip.hidden = true;
    const tips = window.INTERVIEW_TIPS || [];
    if (tips.length && /interview|report|grad/i.test(opts.title)) {
      let index = 0;
      const rotate = () => { tip.textContent = tips[index++ % tips.length]; tip.hidden = false; };
      current.tipDelay = setTimeout(() => {
        if (!current) return;
        rotate();
        current.tipTimer = setInterval(rotate, 5000);
      }, 1000);
    }

    if (opts.hideAfter > 0) {
      current.hideTimer = setTimeout(hide, opts.hideAfter);
    }

    return { update, hide };
  }

  function update(patch = {}) {
    if (!current) return;
    if (patch.title) els.title.textContent = patch.title;
    if (patch.eyebrow) els.eyebrow.textContent = patch.eyebrow;
    if (patch.detail) setDetail(patch.detail);
  }

  function hide() {
    if (!overlay || overlay.hidden) return;
    clearTimers();
    overlay.hidden = true;
    overlay.classList.remove("is-cold-start");
    document.body.classList.remove("has-loading");
    const main = document.querySelector("main");
    if (main) main.removeAttribute("aria-busy");
    if (restoreFocus && typeof restoreFocus.focus === "function") {
      try { restoreFocus.focus({ preventScroll: true }); } catch (_) { restoreFocus.focus(); }
    }
    restoreFocus = null;
    current = null;
  }

  function isVisible() {
    return Boolean(overlay && !overlay.hidden);
  }

  function onKeydown(event) {
    if (!current) return;
    if (event.key === "Escape" && typeof current.options.onCancel === "function") {
      event.preventDefault();
      current.options.onCancel();
      hide();
      return;
    }
    if (event.key !== "Tab") return;

    const focusables = [...overlay.querySelectorAll('button:not([hidden]), a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])')];
    if (focusables.length === 0) {
      event.preventDefault();
      els.card.focus();
      return;
    }
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function initDemo() {
    let demo = null;
    try { demo = new URLSearchParams(window.location.search).get("demo"); } catch (_) { /* Older browsers. */ }
    if (!demo || !DEMOS[demo]) return;
    show(DEMOS[demo]);
  }

  // The dashboard header must stay visible and usable while the page scrolls.
  const HEADER_PINNED_PAGES = new Set(["dashboard"]);

  function initSmartHeader() {
    const header = document.querySelector(".site-header");
    if (!header) return;
    const page = document.body.dataset.page;
    const pinned = HEADER_PINNED_PAGES.has(page);
    // Only the interview flow hides the bar on downward scroll; other pages
    // keep their navigation available at all times.
    const autoHide = page === "interview";
    let lastY = window.scrollY || 0;
    let ticking = false;
    function update() {
      const y = window.scrollY || 0;
      const overlayOpen = document.body.classList.contains("auth-guard-open") ||
        document.body.classList.contains("modal-open") ||
        Boolean(header.querySelector("[aria-expanded='true']"));
      if (y <= 16) {
        header.classList.remove("is-scrolled", "is-bar-hidden");
      } else {
        header.classList.add("is-scrolled");
        if (pinned || overlayOpen || !autoHide) {
          header.classList.remove("is-bar-hidden");
        } else if (y > lastY + 6 && y > 80) {
          header.classList.add("is-bar-hidden");
        } else if (y < lastY - 6) {
          header.classList.remove("is-bar-hidden");
        }
      }
      lastY = y;
      ticking = false;
    }
    window.addEventListener("scroll", () => {
      if (!ticking) {
        window.requestAnimationFrame(update);
        ticking = true;
      }
    }, { passive: true });
  }

  // Shared Yori artwork. The interview stage and the report empty states both
  // mount this exact sprite so the mascot never drifts between screens.
  const YORI_SPRITE = `
<svg class="robot-sprite" viewBox="0 0 160 180" width="124" height="138" aria-hidden="true">
  <g class="robot-antenna-group">
    <line x1="80" y1="36" x2="80" y2="18" stroke="#4F8F9B" stroke-width="4" stroke-linecap="round"/>
    <circle class="robot-antenna-orb" cx="80" cy="15" r="9" fill="#92C7CF"/>
    <circle class="robot-antenna-glow" cx="80" cy="15" r="4.5" fill="#FBF9F1"/>
  </g>
  <g class="robot-arm robot-arm-left">
    <rect x="22" y="104" width="14" height="32" rx="7" fill="#6AAEB8" transform="rotate(12 29 120)"/>
    <circle cx="27" cy="136" r="7" fill="#AAD7D9"/>
  </g>
  <g class="robot-arm robot-arm-right">
    <rect x="124" y="104" width="14" height="32" rx="7" fill="#6AAEB8" transform="rotate(-15 131 120)"/>
    <circle cx="134" cy="135" r="7" fill="#AAD7D9"/>
  </g>
  <g class="robot-body-group">
    <rect x="42" y="94" width="76" height="66" rx="28" fill="#FBF9F1" stroke="#4F8F9B" stroke-width="3"/>
    <g class="robot-belly-logo">
      <circle cx="80" cy="127" r="17.5" fill="#6AAEB8" stroke="#4F8F9B" stroke-width="1.6"/>
      <g transform="translate(64.5, 117.8) scale(0.275)">
        <ellipse cx="55.5071" cy="33.1148" rx="44.4929" ry="33.1148" fill="#FBF9F1"/>
        <path d="M28.2591 16.4663L69.0427 48.5547L12.5244 67.2825L28.2591 16.4663Z" fill="#FBF9F1"/>
        <path d="M72.005 41.8112C69.2788 45.6863 65.2031 48.4155 60.534 49.4925C55.8648 50.5696 50.9192 49.9213 46.6143 47.6679C42.3095 45.4146 38.9376 41.7092 37.1242 37.239C35.3108 32.7688 35.179 27.8372 36.7531 23.359C38.3272 18.8808 41.5005 15.1599 45.6843 12.8866C49.8682 10.6132 54.7786 9.9417 59.5047 10.9966C64.2308 12.0514 68.4519 14.7611 71.385 18.6229C74.3181 22.4847 75.7641 27.2365 75.4547 31.997L55.5786 30.255L72.005 41.8112Z" fill="#203D43"/>
      </g>
    </g>
  </g>
  <g class="robot-head-group">
    <rect x="20" y="52" width="12" height="26" rx="6" fill="#4F8F9B"/>
    <circle cx="26" cy="65" r="3" fill="#92C7CF"/>
    <rect x="128" y="52" width="12" height="26" rx="6" fill="#4F8F9B"/>
    <circle cx="134" cy="65" r="3" fill="#92C7CF"/>
    <g class="robot-ear-waves" aria-hidden="true">
      <path class="ear-wave-1" d="M 142 56 A 12 12 0 0 1 142 74" stroke="#4dd0e1" stroke-width="2.2" stroke-linecap="round" fill="none"/>
      <path class="ear-wave-2" d="M 147 51 A 18 18 0 0 1 147 79" stroke="#92C7CF" stroke-width="2.2" stroke-linecap="round" fill="none"/>
    </g>
    <rect x="28" y="32" width="104" height="68" rx="26" fill="#FBF9F1" stroke="#4F8F9B" stroke-width="3.5"/>
    <rect class="robot-visor" x="38" y="42" width="84" height="48" rx="18" fill="#203D43"/>
    <g class="face-normal">
      <circle class="robot-cheek" cx="48" cy="74" r="4.5" fill="#F4A5A5" opacity="0.65"/>
      <circle class="robot-cheek" cx="112" cy="74" r="4.5" fill="#F4A5A5" opacity="0.65"/>
      <g class="robot-eyes-gaze" id="robot-eyes-gaze">
        <g class="robot-eyes">
          <ellipse class="robot-eye robot-eye-left" cx="58" cy="60" rx="6.5" ry="8" fill="#92C7CF"/>
          <circle class="robot-eye-shine-left" cx="60" cy="57" r="2.5" fill="#FFFFFF"/>
          <ellipse class="robot-eye robot-eye-right" cx="102" cy="60" rx="6.5" ry="8" fill="#92C7CF"/>
          <circle class="robot-eye-shine-right" cx="104" cy="57" r="2.5" fill="#FFFFFF"/>
        </g>
      </g>
      <path class="robot-teardrop robot-teardrop-left" d="M 58 67 C 58 67 60.8 70.8 60.8 72.5 A 2.8 2.8 0 1 1 55.2 72.5 C 55.2 70.8 58 67 58 67 Z" fill="#94a9b8"/>
      <path class="robot-teardrop robot-teardrop-right" d="M 102 67 C 102 67 104.8 70.8 104.8 72.5 A 2.8 2.8 0 1 1 99.2 72.5 C 99.2 70.8 102 67 102 67 Z" fill="#94a9b8"/>
      <g class="robot-mouth-group">
        <path class="robot-mouth-idle" d="M 73 72 Q 80 78 87 72" stroke="#92C7CF" stroke-width="3" stroke-linecap="round" fill="none"/>
        <ellipse class="robot-mouth-open" cx="80" cy="74" rx="7" ry="5.5" fill="#92C7CF"/>
      </g>
    </g>
    <g class="face-happy">
      <circle class="robot-cheek robot-cheek-happy" cx="47" cy="73" r="5.5" fill="#F48FB1" opacity="0.85"/>
      <circle class="robot-cheek robot-cheek-happy" cx="113" cy="73" r="5.5" fill="#F48FB1" opacity="0.85"/>
      <path class="robot-eye-happy" d="M 51 62 Q 58 53 65 62" stroke="#92C7CF" stroke-width="3.2" stroke-linecap="round" fill="none"/>
      <path class="robot-eye-happy" d="M 95 62 Q 102 53 109 62" stroke="#92C7CF" stroke-width="3.2" stroke-linecap="round" fill="none"/>
      <path class="robot-mouth-happy" d="M 70 71 Q 80 83 90 71 Z" fill="#92C7CF"/>
    </g>
  </g>
</svg>`;

  function yoriMarkup() {
    return YORI_SPRITE;
  }

  function mountYoriMascots() {
    document.querySelectorAll("[data-yori-mascot-sprite]").forEach(host => {
      if (host.dataset.yoriMounted === "true") return;
      host.innerHTML = YORI_SPRITE;
      host.dataset.yoriMounted = "true";
    });
  }

  window.YourinUI = window.YourinUI || {};
  window.YourinUI.loading = { show, hide, update, isVisible };
  window.YourinUI.yori = { markup: yoriMarkup, mount: mountYoriMascots };
  mountYoriMascots();

  function initAll() {
    initDemo();
    initSmartHeader();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAll, { once: true });
  } else {
    initAll();
  }
})();
