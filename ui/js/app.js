/* Yourin application controller. Authentication uses Supabase; interview data will move to the API. */
(async () => {
  "use strict";

  const page = document.body.dataset.page;
  // Clean links left by older native auth forms before awaiting configuration.
  // The forms now use POST; this cannot undo a URL already logged elsewhere.
  if (page === "dashboard") {
    const query = new URLSearchParams(window.location.search);
    if (["username", "password", "confirm-password"].some(key => query.has(key))) {
      window.history.replaceState(null, "", window.location.pathname);
    }
  }
  const PUBLIC_PAGES = ["index", "sign-in", "sign-up"];
  // These routes show the shared sign-in prompt instead of a bare login page
  // when a guest opens them directly (js/auth-guard.js renders the modal).
  const PROMPT_GUARDED_PAGES = ["dashboard", "storage", "system-feedback", "interview"];
  const USERNAME_CACHE_KEY = "yourin:username";

  function readCachedUsername() {
    try {
      return localStorage.getItem(USERNAME_CACHE_KEY) || "";
    } catch (_) {
      return "";
    }
  }

  function cacheUsername(username) {
    try {
      if (username) localStorage.setItem(USERNAME_CACHE_KEY, username);
      else localStorage.removeItem(USERNAME_CACHE_KEY);
    } catch (_) { /* Storage may be disabled. */ }
  }

  function paintUsername(username) {
    if (!username) return;
    document.querySelectorAll("[data-username]").forEach(element => {
      element.textContent = username;
    });
  }

  // Paint the cached name before any network request so the header never flashes "User".
  const cachedUsername = readCachedUsername();
  paintUsername(cachedUsername);
  if (page === "profile" && cachedUsername) {
    const profileUsernameInput = document.getElementById("profile-username");
    if (profileUsernameInput && !profileUsernameInput.value) {
      profileUsernameInput.value = cachedUsername;
    }
  }

  function showStartupError(message) {
    // The public landing page must stay readable even when backend config is absent.
    if (page === "index") {
      console.warn("Landing page running without backend configuration:", message);
      return;
    }
    const authError = (page === "sign-in" || page === "sign-up")
      ? document.querySelector("#auth-error")
      : null;

    if (authError) {
      authError.textContent = message;
      authError.hidden = false;
    } else {
      const main = document.querySelector("main") || document.body;
      main.textContent = "";
      const card = document.createElement("section");
      card.className = "panel";
      card.style.maxWidth = "680px";
      card.style.margin = "80px auto";
      card.style.padding = "32px";
      const heading = document.createElement("h1");
      heading.textContent = "Connection unavailable";
      const copy = document.createElement("p");
      copy.textContent = message;
      const actions = document.createElement("div");
      actions.style.display = "flex";
      actions.style.gap = "12px";
      actions.style.marginTop = "16px";
      const retryBtn = document.createElement("button");
      retryBtn.type = "button";
      retryBtn.className = "btn";
      retryBtn.textContent = "Retry";
      retryBtn.addEventListener("click", () => window.location.reload());
      const link = document.createElement("a");
      link.className = "btn btn-secondary";
      link.href = "sign-in.html";
      link.textContent = "Back to sign in";
      actions.append(retryBtn, link);
      card.append(heading, copy, actions);
      main.appendChild(card);
    }

    document.querySelectorAll('button[type="submit"]').forEach(button => {
      button.disabled = true;
    });
  }

  let startupLoading = null;
  const startupLoadingTimer = setTimeout(() => {
    if (window.YourinUI?.loading?.show) {
      startupLoading = window.YourinUI.loading.show({
        title: "Connecting to server",
        eyebrow: "Please wait",
        detail: "Checking your session and loading configuration.",
        coldStartAfter: 3500
      });
    }
  }, 1200);

  try {
    await window.YourinAPIReady;
  } catch (err) {
    console.error("Authentication initialization failed:", err);
    // Fallback route guard: a guest who opens a protected page directly must
    // not land on a broken authenticated view when config is unavailable.
    if (PROMPT_GUARDED_PAGES.includes(page) &&
        window.YourinAuthGuard?.hasPersistedSession?.() === false) {
      try {
        sessionStorage.setItem("yourin:redirectAfterLogin", window.location.pathname + window.location.search);
      } catch (_) { /* Session storage may be unavailable. */ }
      window.location.replace("index.html?auth=1");
      return;
    }
    showStartupError(err?.message || "Authentication is not configured. Please contact the team.");
    return;
  } finally {
    clearTimeout(startupLoadingTimer);
    if (startupLoading) startupLoading.hide();
  }

  const api = window.YourinAPI;
  if (!api) {
    showStartupError("The authentication API could not be initialized.");
    return;
  }

  let authenticatedUser = null;
  try {
    authenticatedUser = await api.getCurrentUser();
  } catch (err) {
    console.error("Session verification failed:", err);
    showStartupError(err?.message || "Unable to verify your session. Please refresh the page.");
    return;
  }

  if (!PUBLIC_PAGES.includes(page) && !authenticatedUser) {
    try {
      sessionStorage.setItem("yourin:redirectAfterLogin", window.location.pathname + window.location.search);
    } catch (_) { /* Session storage may be unavailable. */ }
    window.location.replace(PROMPT_GUARDED_PAGES.includes(page) ? "index.html?auth=1" : "sign-in.html");
    return;
  }

  if ((page === "sign-in" || page === "sign-up") && authenticatedUser) {
    window.location.replace("dashboard.html");
    return;
  }

  const DATA = window.POC_DATA;
  if (!DATA) {
    showStartupError("Application data is unavailable.");
    return;
  }

  const USER_ID = authenticatedUser?.id || "anonymous";
  const KEY = `yourin-poc-v2:${USER_ID}`;
  const PREFIX = `yourin-poc:${USER_ID}:`;
  const $ = selector => document.querySelector(selector);
  const $$ = selector => [...document.querySelectorAll(selector)];
  const jobKeys = ["job-source", "job-title", "domain", "company", "position"];
  const manualJobKeys = ["job-title", "domain", "company", "position"];
  const strings = (value, length) => Array.isArray(value) && value.length === length && value.every(item => typeof item === "string");
  // An interview may hold any number of answers now (the planner schedules
  // 6-12 questions, 15 max), so cached state is validated by range, not a
  // fixed 3.
  const answerList = value => Array.isArray(value) && value.length >= 1 && value.length <= 15 && value.every(item => typeof item === "string");
  const identity = name => String(name || "").trim().toLocaleLowerCase();
  const go = url => { window.location.href = url; };
  const authenticatedUsername = authenticatedUser?.user_metadata?.username || cachedUsername ||
    (authenticatedUser?.email ? String(authenticatedUser.email).split("@")[0] : "");
  if (authenticatedUser?.user_metadata?.username) {
    cacheUsername(authenticatedUser.user_metadata.username);
  }
  paintUsername(authenticatedUsername);

  function newAccount(username) {
    return {
      username,
      cv: ["", "", "", ""],
      job: {},
      syncCV: true,
      activeId: null,
      feedback: [],
      cvMode: "text",
      cvPdf: null,
      // Interviews are loaded from the API. Never seed demo entries here, or
      // they can stay on screen when the backend is slow or unavailable.
      interviews: []
    };
  }
  // Ignore corrupt or incompatible stored state instead of breaking the page.
  function validState(value) {
    return value && value.version === 2 && Number.isFinite(value.updatedAt) &&
      typeof value.currentAccount === "string" && Array.isArray(value.accounts) &&
      value.accounts.length > 0 && value.accounts.every(account =>
        account && typeof account.username === "string" && account.username.trim() &&
        strings(account.cv, 4) && account.job && typeof account.job === "object" &&
        Array.isArray(account.feedback) && Array.isArray(account.interviews) &&
        account.interviews.every(interview =>
          interview && typeof interview.id === "string" && typeof interview.name === "string" &&
          typeof interview.date === "string" && answerList(interview.answers) &&
          (interview.cv === null || strings(interview.cv, 4))));
  }
  let state = {
    version: 2, updatedAt: 0, currentAccount: authenticatedUsername,
    accounts: [newAccount(authenticatedUsername)]
  };
  let saveTimer = null;
  const candidates = [];
  let tabState = null;
  try { candidates.push(JSON.parse(localStorage.getItem(KEY))); } catch (_) { /* Storage may be disabled. */ }
  try {
    if (window.name.startsWith(PREFIX)) {
      const savedTab = JSON.parse(window.name.slice(PREFIX.length));
      if (validState(savedTab)) { tabState = savedTab; candidates.push(savedTab); }
    }
  } catch (_) { /* Ignore unrelated window names. */ }
  for (const candidate of candidates) {
    if (validState(candidate) && candidate.updatedAt >= state.updatedAt) state = candidate;
  }
  let account = state.accounts.find(item => identity(item.username) === identity(authenticatedUsername));
  if (!account && state.accounts.length === 1) {
    // The Supabase user id is the storage key, so a username change must keep the same local data.
    account = state.accounts[0];
  }
  if (!account) {
    account = newAccount(authenticatedUsername);
    state.accounts.push(account);
  }
  account.username = authenticatedUsername;
  state.currentAccount = authenticatedUsername;
  if (!account.cvMode) account.cvMode = "text";

  // Remove the old 29/2/2026 demo interviews from previously stored state so
  // they cannot reappear when a sync is slow or fails.
  let removedSampleInterviews = false;
  for (const stored of state.accounts) {
    if (!Array.isArray(stored.interviews)) continue;
    const kept = stored.interviews.filter(item => !item || item.sample !== true);
    if (kept.length === stored.interviews.length) continue;
    stored.interviews = kept;
    if (stored.activeId && !kept.some(item => item.id === stored.activeId)) {
      stored.activeId = null;
    }
    removedSampleInterviews = true;
  }
  if (removedSampleInterviews) save();

  // Restore the saved CV only on pages that edit or use it. Other pages should
  // not wait for this request during startup. Keep the local cache as a fallback
  // for offline/unconfigured runs.
  async function restoreCVFromBackend() {
    try {
      const cvResult = await api.getCV({ loading: false, notify: false });
      if (cvResult && cvResult.ok && cvResult.data) {
        account.cv = Array.isArray(cvResult.data.cv) ? cvResult.data.cv : account.cv;
        account.cvMode = cvResult.data.cvMode || account.cvMode;
        account.cvPdf = cvResult.data.cvPdf === undefined ? account.cvPdf : cvResult.data.cvPdf;
        save();
      }
    } catch (_) { /* Keep local CV data if the backend is unavailable. */ }
  }

  function save() {
    if (saveTimer !== null) clearTimeout(saveTimer);
    saveTimer = null;
    state.updatedAt = Date.now();
    const serialized = JSON.stringify(state);
    try {
      localStorage.setItem(KEY, serialized);
      if (window.name.startsWith(PREFIX)) window.name = "";
    } catch (_) {
      try { window.name = PREFIX + serialized; } catch (_) { /* Storage may be disabled. */ }
    }
  }
  function scheduleSave() {
    if (saveTimer !== null) clearTimeout(saveTimer);
    saveTimer = setTimeout(save, 300);
  }
  function flushSave() {
    if (saveTimer !== null) save();
  }
  document.addEventListener("visibilitychange", () => { if (document.hidden) flushSave(); });
  window.addEventListener("beforeunload", flushSave);
  window.addEventListener("pagehide", flushSave);
  function error(selector, message) {
    const element = $(selector);
    if (!element) return;
    element.textContent = message;
    element.hidden = false;
  }
  function activeInterview() {
    return account.interviews.find(item => item.id === account.activeId);
  }
  function reportInterview() {
    const serverInterviews = account.interviews.filter(item =>
      item && item.sample !== true && item.server === true
    );
    const active = serverInterviews.find(item => item.id === account.activeId && item.finished);
    return active
      || serverInterviews.find(item => item.finished)
      || serverInterviews.find(item => item.id === account.activeId)
      || null;
  }

  // Interview dates are stored as en-GB "DD/MM/YYYY" (or an ISO created_at).
  // Normalize them so the dashboard can show a consistent "MM/DD/YYYY" label.
  function parseInterviewDate(value) {
    if (typeof value !== "string") return null;
    const text = value.trim();
    if (!text) return null;
    const parts = text.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
    if (parts) {
      const first = Number(parts[1]);
      const second = Number(parts[2]);
      const year = Number(parts[3]);
      if (first > 12 && second > 12) return null;
      // Stored dates use en-GB "DD/MM/YYYY"; only treat a value as US-style
      // when the second part is clearly a day (e.g. an older "12/25/2026").
      const usStyle = second > 12 && first <= 12;
      const month = usStyle ? first : second;
      const day = usStyle ? second : first;
      if (month < 1 || month > 12 || day < 1 || day > 31) return null;
      return new Date(year, month - 1, day);
    }
    const parsed = new Date(text);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
  }
  function interviewDate(interview) {
    const created = interview.created_at ? new Date(interview.created_at) : null;
    if (created && !Number.isNaN(created.getTime())) return created;
    return parseInterviewDate(interview.date);
  }
  function interviewDateLabel(interview) {
    const date = interviewDate(interview);
    if (!date) return typeof interview.date === "string" ? interview.date : "";
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return `${month}/${day}/${date.getFullYear()}`;
  }
  function interviewSortTime(interview) {
    const date = interviewDate(interview);
    return date ? date.getTime() : 0;
  }

  function normalizeInterviewName(name) {
    return String(name || "").replace(/\s+/g, " ").trim().slice(0, 200);
  }
  function uniqueInterviewName(baseName, excludeId = null) {
    const base = normalizeInterviewName(baseName) || "New Interview";
    const taken = new Set(
      (account.interviews || [])
        .filter(item => item && item.id !== excludeId && item.sample !== true)
        .map(item => normalizeInterviewName(item.name).toLowerCase())
        .filter(Boolean)
    );
    if (!taken.has(base.toLowerCase())) return base;
    let suffixNumber = 2;
    while (suffixNumber < 1000) {
      const suffix = ` (${suffixNumber})`;
      const candidate = normalizeInterviewName(base.slice(0, 200 - suffix.length) + suffix);
      if (!taken.has(candidate.toLowerCase())) return candidate;
      suffixNumber += 1;
    }
    return normalizeInterviewName(base.slice(0, 190) + " " + Date.now().toString(36));
  }
  function startInterview(customCV, customPdf, source) {
    const id = "interview-" + Date.now();
    let interviewCV = ["", "", "", ""];
    let interviewPdfItem = null;
    let mode = "text";

    if (customPdf) {
      interviewPdfItem = { ...customPdf };
      mode = "pdf";
    } else if (customCV && customCV.some(text => text && text.trim())) {
      interviewCV = [...customCV];
      mode = "text";
    } else if (source !== "none" && account.syncCV) {
      if (account.cvPdf || account.cvMode === "pdf") {
        interviewPdfItem = account.cvPdf ? { ...account.cvPdf } : null;
        mode = "pdf";
      } else {
        interviewCV = [...account.cv];
        mode = "text";
      }
    }

    const item = {
      id,
      name: uniqueInterviewName("New Interview " + (account.interviews.length + 1)),
      date: new Date().toLocaleDateString("en-GB"),
      finished: false,
      answers: ["", "", ""],
      cv: interviewCV,
      cvPdf: interviewPdfItem,
      cvMode: mode,
      job: { ...account.job }
    };
    account.interviews.unshift(item);
    account.activeId = id;
    save();
    return item;
  }
  function splitCvText(text) {
    const clean = String(text || "").trim().slice(0, 20000);
    return [0, 5000, 10000, 15000].map(start => clean.slice(start, start + 5000));
  }
  function buildCvText(value) {
    const parts = Array.isArray(value) ? value : [value];
    return parts
      .map(part => typeof part === "string" ? part.trim() : "")
      .filter(Boolean)
      .join("\n\n")
      .slice(0, 40000) || null;
  }
  function addServerInterview(created, view, options = {}) {
    const details = Array.isArray(view && view.questions) && view.questions.length
      ? view.questions
      : (created && created.question ? [created.question] : []);
    const answerTotal = details.length || 3;
    const answers = Array.isArray(view && view.answers)
      ? view.answers.map(answer => (answer && typeof answer.text === "string" ? answer.text : ""))
      : details.map(() => "");
    while (answers.length < answerTotal) answers.push("");
    answers.length = answerTotal;

    const name = typeof view?.name === "string" && view.name.trim()
      ? view.name.trim()
      : (options.name || "New Interview");
    const item = {
      id: created.id,
      name: name.slice(0, 200),
      date: new Date().toLocaleDateString("en-GB"),
      created_at: view?.created_at || new Date().toISOString(),
      finished: view?.status === "finalized",
      answers,
      cv: Array.isArray(options.cv) && options.cv.length === 4
        ? options.cv.map(part => typeof part === "string" ? part : "")
        : ["", "", "", ""],
      cvPdf: options.cvPdf || null,
      cvMode: options.cvMode || "text",
      job: options.job && typeof options.job === "object" ? { ...options.job } : { ...account.job },
      jobProfile: view?.job_profile || options.jobProfile || null,
      questions: details.map(question => (
        typeof question === "string" ? question : (question && typeof question.text === "string" ? question.text : "")
      )),
      questionDetails: details,
      totalQuestions: Number.isInteger(created.total_questions) && created.total_questions > 0
        ? created.total_questions
        : (details.length || 3),
      revision: Number.isInteger(view?.revision) ? view.revision : (Number.isInteger(created.revision) ? created.revision : 0),
      status: view?.status || created.status || "in_progress",
      currentQuestion: Number.isInteger(view?.current_question)
        ? view.current_question
        : (Number.isInteger(created.current_question) ? created.current_question : 0),
      progress: view?.progress || null,
      report: view?.report || null,
      questionGeneration: view?.question_generation || created.question_generation || null,
      server: true
    };
    account.interviews.unshift(item);
    account.activeId = item.id;
    save();
    return item;
  }
  function serverInterviewFromView(view, existing = null) {
    const details = Array.isArray(view?.questions)
      ? view.questions
      : (Array.isArray(existing?.questionDetails)
        ? existing.questionDetails
        : (Array.isArray(existing?.questions) ? existing.questions : []));
    const questions = details.map(question => (
      typeof question === "string"
        ? question
        : (question && typeof question.text === "string" ? question.text : "")
    ));
    const answerTotal = questions.length || 3;
    const answers = Array.isArray(view?.answers)
      ? view.answers.map(answer => (answer && typeof answer.text === "string" ? answer.text : ""))
      : (Array.isArray(existing?.answers) ? [...existing.answers] : questions.map(() => ""));
    while (answers.length < answerTotal) answers.push("");
    answers.length = answerTotal;

    const createdAt = view?.created_at ? new Date(view.created_at) : null;
    const date = createdAt && !Number.isNaN(createdAt.getTime())
      ? createdAt.toLocaleDateString("en-GB")
      : (existing?.date || "");

    return {
      id: view?.id || existing?.id,
      rootInterviewId: view?.root_interview_id || null,
      parentInterviewId: view?.parent_interview_id || null,
      attemptNumber: view?.attempt_number || 1,
      wasInterrupted: Boolean(view?.was_interrupted || view?.status === "interrupted" || existing?.wasInterrupted),
      name: typeof view?.name === "string" && view.name.trim()
        ? view.name.slice(0, 200)
        : (existing?.name || "Interview"),
      date,
      created_at: view?.created_at || existing?.created_at || "",
      updatedAt: view?.updated_at || existing?.updatedAt || "",
      finished: view?.status ? view.status === "finalized" : existing?.finished === true,
      answers,
      cv: Array.isArray(existing?.cv) ? [...existing.cv] : ["", "", "", ""],
      cvPdf: existing?.cvPdf || null,
      cvMode: existing?.cvMode || "text",
      job: existing?.job && typeof existing.job === "object" ? { ...existing.job } : {},
      jobProfile: view?.job_profile || existing?.jobProfile || null,
      questions,
      questionDetails: details,
      totalQuestions: details.length || existing?.totalQuestions || 3,
      revision: Number.isInteger(view?.revision) ? view.revision : (existing?.revision || 0),
      status: view?.status || existing?.status || "in_progress",
      currentQuestion: Number.isInteger(view?.current_question)
        ? view.current_question
        : (existing?.currentQuestion || 0),
      progress: view?.progress || existing?.progress || null,
      report: view?.report || existing?.report || null,
      followUp: view?.follow_up || null,
      followUps: view?.follow_ups?.length ? view.follow_ups : (view?.follow_up ? [view.follow_up] : []),
      questionGeneration: view?.question_generation || existing?.questionGeneration || null,
      server: true
    };
  }
  async function startRetake(interview, button, questionIndices = null) {
    if (!interview.server || !interview.finished || button?.disabled) return;
    if (button) button.disabled = true;
    const indices = Array.isArray(questionIndices) && questionIndices.length
      ? [...new Set(questionIndices)].filter(Number.isInteger).sort((a, b) => a - b)
      : null;
    const modeKey = indices ? `starred:${indices.join(",")}` : "full";
    const key = `yourin:retake-request:${interview.id}:${modeKey}`;
    let requestId;
    try {
      requestId = sessionStorage.getItem(key) || crypto.randomUUID();
      sessionStorage.setItem(key, requestId);
    } catch (_) { requestId = crypto.randomUUID(); }
    const payload = indices ? { request_id: requestId, question_indices: indices } : { request_id: requestId };
    const loading = indices
      ? {
          title: "Preparing your starred retake",
          detail: `Creating a focused session with ${indices.length} starred question${indices.length === 1 ? "" : "s"}.`,
          coldStartAfter: null
        }
      : {
          title: "Preparing your next attempt",
          detail: "Reusing the saved questions and criteria.",
          coldStartAfter: null
        };
    try {
      const result = await api.request(`/api/interviews/${encodeURIComponent(interview.id)}/retake`, {
        method: "POST", body: JSON.stringify(payload), loading
      });
      if (!result.ok || !result.data) return;
      const next = serverInterviewFromView(result.data);
      account.interviews = [next, ...account.interviews.filter(x => x.id !== next.id)];
      account.activeId = next.id;
      save();
      try { sessionStorage.removeItem(key); } catch (_) {}
      go(`interview.html?id=${encodeURIComponent(next.id)}`);
    } finally {
      if (button) button.disabled = false;
    }
  }

  function saveJob() {
    account.job = Object.fromEntries(jobKeys.map(key => {
      const el = $("#" + key);
      return [key, el ? el.value.trim() : (account.job && account.job[key] ? account.job[key] : "")];
    }));
    const syncCvCheckbox = $("#sync-cv");
    account.syncCV = syncCvCheckbox ? syncCvCheckbox.checked : account.syncCV !== false;
    account.cvSource = account.syncCV ? "saved" : "none";
    save();
  }
  function saveCV() {
    const profCvRaw = $("#prof-cv-raw");
    if (profCvRaw) {
      account.cv = [profCvRaw.value.trim(), "", "", ""];
    } else {
      const cvInputs = $$("[data-cv]");
      if (cvInputs.length) {
        account.cv = cvInputs.map(input => input.value);
      }
    }
    save();
  }
  function saveAnswer() {
    const input = $("[data-answer]");
    if (!input) return;
    const interview = activeInterview() || startInterview();
    interview.answers[Number(input.dataset.answer)] = input.value;
    save();
  }

  paintUsername(account.username);

  const navMap = {
    "dashboard": "dashboard",
    "storage": "storage",
    "system-feedback": "feedback",
    "profile": "profile"
  };
  const activeNav = navMap[page];
  if (activeNav) {
    const activeLink = $(`[data-nav="${activeNav}"]`);
    if (activeLink) activeLink.classList.add("is-active");
  }

  $$("[data-sign-out]").forEach(link => link.addEventListener("click", async event => {
    event.preventDefault();
    const destination = link.getAttribute("href") || "sign-in.html";
    try {
      await api.signOut();
    } catch (err) {
      console.error("Sign out failed:", err);
    }
    try { sessionStorage.removeItem("yourin:redirectAfterLogin"); } catch (_) { /* Ignore. */ }
    cacheUsername("");
    window.location.replace(destination);
  }));

  // Toggle password visibility (show/hide)
  $$("[data-toggle-password]").forEach(btn => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.togglePassword;
      const input = $("#" + targetId);
      if (!input) return;
      const isPassword = input.type === "password";
      input.type = isPassword ? "text" : "password";
      btn.setAttribute("aria-label", isPassword ? "Hide password" : "Show password");
      btn.setAttribute("aria-pressed", isPassword ? "true" : "false");
      btn.setAttribute("title", isPassword ? "Hide password" : "Show password");
      const eyeShow = btn.querySelector(".eye-show");
      const eyeHide = btn.querySelector(".eye-hide");
      if (eyeShow && eyeHide) {
        eyeShow.classList.toggle("is-hidden", isPassword);
        eyeHide.classList.toggle("is-hidden", !isPassword);
      }
    });
  });

  const authForms = $$("#auth-form, #sign-in-form, #sign-up-form, .auth-form");
  authForms.forEach(authForm => {
    authForm.addEventListener("submit", async event => {
      event.preventDefault();

      const authError = $("#auth-error");
      if (authError) {
        authError.hidden = true;
        authError.textContent = "";
      }

      const username = ($("#username")?.value || "").trim();
      const password = $("#password")?.value || "";
      const confirmPassword = $("#confirm-password")?.value || "";

      if (!username || !password) {
        return error("#auth-error", "Enter your username and password.");
      }
      if (page === "sign-up" && password !== confirmPassword) {
        return error("#auth-error", "Passwords do not match.");
      }

      const submitButton = authForm.querySelector('[type="submit"]');
      if (submitButton) submitButton.disabled = true;

      try {
        if (page === "sign-up") {
          const result = await api.signUp(username, password, confirmPassword);
          if (result.requiresEmailConfirmation) {
            error("#auth-error", "Account created, but Supabase requires email confirmation. Ask the team to disable confirmation for @yourin.app accounts.");
            return;
          }
        } else {
          await api.signIn(username, password);
        }

        cacheUsername(username.trim().toLowerCase());

        let target = "dashboard.html";
        try {
          const saved = sessionStorage.getItem("yourin:redirectAfterLogin");
          sessionStorage.removeItem("yourin:redirectAfterLogin");
          if (saved && saved.startsWith("/") && !saved.startsWith("//") &&
              !saved.includes("sign-in.html") && !saved.includes("sign-up.html")) {
            target = saved;
          }
        } catch (_) { /* Session storage may be unavailable. */ }

        window.location.replace(target);
      } catch (err) {
        error("#auth-error", err?.message || "Authentication failed. Please try again.");
      } finally {
        if (submitButton) submitButton.disabled = false;
      }
    });
  });

  $$("[data-new-interview]").forEach(link => link.addEventListener("click", () => {
    account.activeId = null;
    account.job = {};
    save();
  }));

  if (page === "profile") {
    const cvSyncPromise = restoreCVFromBackend();

    const usernameInput = $("#profile-username");
    const passwordInput = $("#account-password");
    const verifyPasswordInput = $("#verify-password");
    const unlockBtn = $("#unlock-password-btn");
    const passwordUnlockBox = $("#password-unlock-box");
    const profileStatus = $("#profile-status");
    const profileError = $("#profile-error");
    const profileForm = $("#profile-form");

    let isPasswordUnlocked = false;
    let verifiedPassword = "";

    function clearProfileError() {
      if (profileError) {
        profileError.hidden = true;
        profileError.textContent = "";
      }
    }

    function lockProfileFields() {
      if (usernameInput) usernameInput.readOnly = true;
      if (passwordInput) {
        passwordInput.value = "";
        passwordInput.readOnly = true;
        passwordInput.type = "password";
        passwordInput.placeholder = "Enter a new password";
      }
      if (verifyPasswordInput) verifyPasswordInput.value = "";
      if (passwordUnlockBox) passwordUnlockBox.hidden = false;
      isPasswordUnlocked = false;
      verifiedPassword = "";
    }

    if (usernameInput) {
      usernameInput.value = authenticatedUsername;
      usernameInput.readOnly = true;
    }
    if (passwordInput) {
      passwordInput.value = "";
      passwordInput.placeholder = "Enter a new password";
      passwordInput.readOnly = true;
      passwordInput.type = "password";
    }

    async function unlockProfile() {
      if (!verifyPasswordInput || !unlockBtn) return;

      const entered = verifyPasswordInput.value;
      clearProfileError();
      if (profileStatus) profileStatus.textContent = "";

      if (!entered) {
        error("#profile-error", "Enter your current password to unlock.");
        verifyPasswordInput.focus();
        return;
      }

      unlockBtn.disabled = true;
      try {
        await api.unlockEditing(entered);
        isPasswordUnlocked = true;
        verifiedPassword = entered;
        if (usernameInput) usernameInput.readOnly = true;
        if (passwordInput) passwordInput.readOnly = false;
        if (passwordUnlockBox) passwordUnlockBox.hidden = true;
        if (profileStatus) profileStatus.textContent = "Editing unlocked. Set a new password below.";
        if (passwordInput) passwordInput.focus();
      } catch (err) {
        error("#profile-error", err?.message || "Password verification failed.");
        verifyPasswordInput.focus();
      } finally {
        unlockBtn.disabled = false;
      }
    }

    if (unlockBtn) unlockBtn.addEventListener("click", unlockProfile);

    if (profileForm) {
      profileForm.addEventListener("submit", async event => {
        event.preventDefault();
        clearProfileError();
        if (profileStatus) profileStatus.textContent = "";

        if (!isPasswordUnlocked) {
          return error("#profile-error", "Verify your current password before saving changes.");
        }

        const newPassword = passwordInput ? passwordInput.value : "";

        if (!newPassword) {
          lockProfileFields();
          if (profileStatus) profileStatus.textContent = "No password changes detected. Account information kept as-is.";
          return;
        }
        if (newPassword.length < 8 || newPassword.length > 128) {
          return error("#profile-error", "A new password must contain 8-128 characters.");
        }
        if (newPassword === verifiedPassword) {
          lockProfileFields();
          if (profileStatus) profileStatus.textContent = "No password changes detected. Account information kept as-is.";
          return;
        }

        const saveButton = $("#save-profile");
        if (saveButton) saveButton.disabled = true;

        try {
          await api.updateAccount({ password: newPassword });
          authenticatedUser = await api.getCurrentUser();
          lockProfileFields();

          if (profileStatus) profileStatus.textContent = "Password updated.";
        } catch (err) {
          error("#profile-error", err?.message || "Unable to save account changes.");
        } finally {
          if (saveButton) saveButton.disabled = false;
        }
      });
    }

    // CV Section Management
    const cvStatus = $("#cv-status");
    const pdfStatus = $("#pdf-status");
    const pdfError = $("#pdf-error");

    async function persistCvToBackend() {
      if (!api || typeof api.saveCV !== "function") return false;
      try {
        const result = await api.saveCV({
          cv: Array.isArray(account.cv) ? account.cv : ["", "", "", ""],
          cvMode: account.cvMode || "text",
          cvPdf: account.cvPdf || null
        }, { loading: false, notify: true });
        if (result && result.ok) {
          if (cvStatus) cvStatus.textContent = "CV saved to server.";
          return true;
        }
      } catch (_) { /* Shared error handling covers network/server failures. */ }
      return false;
    }

    const cvDropzone = $("#cv-pdf-dropzone");
    const cvFileInput = $("#cv-pdf-file-input");
    const cvPdfCard = $("#cv-pdf-card");
    const pdfFileName = $("#pdf-file-name");
    const pdfFileSize = $("#pdf-file-size");
    const pdfFileDate = $("#pdf-file-date");
    const profCvRawInput = $("#prof-cv-raw");

    // Helper to clear raw CV text when user chooses PDF input
    function clearCvSections() {
      if (profCvRawInput) profCvRawInput.value = "";
      account.cv = ["", "", "", ""];
      account.cvMode = "pdf";
      save();
      if (cvStatus) cvStatus.textContent = "";
    }

    // Helper to clear PDF when user types in raw CV text
    function clearPdfFile() {
      if (account.cvPdf) {
        account.cvPdf = null;
        account.cvMode = "text";
        if (cvFileInput) cvFileInput.value = "";
        renderPdfState();
        if (pdfStatus) pdfStatus.textContent = "";
        save();
      }
    }

    // Clear legacy sample text from DATA.cv so profile starts blank by default
    if (Array.isArray(account.cv) && DATA.cv && JSON.stringify(account.cv) === JSON.stringify(DATA.cv)) {
      account.cv = ["", "", "", ""];
      save();
    }

    // Populate Raw CV Textarea (cleared if account has active PDF CV)
    const isPdfActive = Boolean(account.cvPdf || account.cvMode === "pdf");
    if (profCvRawInput) {
      profCvRawInput.value = isPdfActive ? "" : account.cv.filter(s => typeof s === "string" && s.trim()).join("\n\n");
      profCvRawInput.addEventListener("input", () => {
        clearPdfFile();
        saveCV();
        if (cvStatus) cvStatus.textContent = "Unsaved changes. Click Save CV to save.";
      });
    }

    const saveCvButton = $("#save-cv-btn");
    if (saveCvButton) {
      saveCvButton.addEventListener("click", async () => {
        const hasRawText = Boolean(profCvRawInput && profCvRawInput.value.trim());
        if (hasRawText || account.cvMode !== "pdf") {
          clearPdfFile();
          saveCV();
        }
        if (cvStatus) cvStatus.textContent = "Saving CV...";
        const saved = await persistCvToBackend();
        if (!saved && cvStatus) {
          cvStatus.textContent = "Failed to save CV to server. Please try again.";
        }
      });
    }

    // Render PDF Card State
    function renderPdfState() {
      if (account.cvPdf) {
        cvDropzone.classList.add("is-hidden");
        cvPdfCard.classList.remove("is-hidden");
        pdfFileName.textContent = account.cvPdf.name;
        pdfFileSize.textContent = account.cvPdf.size;
        pdfFileDate.textContent = "Uploaded " + (account.cvPdf.date || "recently");
      } else {
        cvDropzone.classList.remove("is-hidden");
        cvPdfCard.classList.add("is-hidden");
      }
    }

    renderPdfState();
    cvSyncPromise.then(() => {
      renderPdfState();
      if (profCvRawInput && account.cvMode !== "pdf" && !profCvRawInput.value.trim()) {
        profCvRawInput.value = buildCvText(account.cv);
      }
    });

    // PDF Upload handling
    async function handlePdfFile(file) {
      pdfError.hidden = true;
      if (!file) return;
      if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") {
        error("#pdf-error", "Please upload a valid PDF file (.pdf).");
        return;
      }
      if (!api || typeof api.parseCvPdf !== "function") {
        error("#pdf-error", "PDF parsing service is unavailable. Please paste your CV text instead.");
        return;
      }
      pdfStatus.textContent = `Reading "${file.name}"...`;
      const parsed = await api.parseCvPdf(file);
      if (!parsed || !parsed.ok || !parsed.data || !parsed.data.text) {
        pdfStatus.textContent = "";
        const msg = window.YourinErrors?.messageFromPayload?.(parsed?.data) ||
          "Could not extract text from this PDF. Please paste your CV text instead.";
        error("#pdf-error", msg);
        return;
      }
      clearCvSections();
      account.cv = splitCvText(parsed.data.text);
      const sizeStr = file.size > 1024 * 1024
        ? (file.size / (1024 * 1024)).toFixed(1) + " MB"
        : Math.round(file.size / 1024) + " KB";

      account.cvPdf = {
        name: file.name,
        size: sizeStr,
        date: new Date().toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })
      };
      account.cvMode = "pdf";
      save();
      renderPdfState();
      const saved = await persistCvToBackend();
      pdfStatus.textContent = saved
        ? `PDF "${file.name}" saved! Extracted ${parsed.data.chars} characters.`
        : `Extracted ${parsed.data.chars} characters from "${file.name}", but failed to save to server.`;
    }

    $("#browse-pdf-btn").addEventListener("click", (e) => {
      e.stopPropagation();
      cvFileInput.click();
    });
    cvDropzone.addEventListener("click", () => {
      cvFileInput.click();
    });
    cvFileInput.addEventListener("change", () => {
      if (cvFileInput.files && cvFileInput.files[0]) {
        handlePdfFile(cvFileInput.files[0]);
      }
    });

    // Drag and Drop
    ["dragenter", "dragover"].forEach(eventName => {
      cvDropzone.addEventListener(eventName, e => {
        e.preventDefault();
        e.stopPropagation();
        cvDropzone.classList.add("drag-over");
      });
    });
    ["dragleave", "drop"].forEach(eventName => {
      cvDropzone.addEventListener(eventName, e => {
        e.preventDefault();
        e.stopPropagation();
        cvDropzone.classList.remove("drag-over");
      });
    });
    cvDropzone.addEventListener("drop", e => {
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
        handlePdfFile(e.dataTransfer.files[0]);
      }
    });

    // Replace and Remove PDF
    $("#replace-pdf-btn").addEventListener("click", () => {
      clearCvSections();
      cvFileInput.click();
    });
    $("#remove-pdf-btn").addEventListener("click", () => {
      account.cvPdf = null;
      account.cvMode = "text";
      save();
      renderPdfState();
      pdfStatus.textContent = "PDF removed.";
      persistCvToBackend();
    });
  }

  if (page === "job-profile") {
    // Sync saved CV in the background so Extend, JD inputs, and toggles respond immediately.
    const cvSyncPromise = restoreCVFromBackend();

    // Migrate legacy job-url to job-source if needed
    if (!account.job["job-source"] && typeof account.job["job-url"] === "string" && account.job["job-url"].trim()) {
      account.job["job-source"] = account.job["job-url"].trim();
    }

    jobKeys.forEach(key => {
      const input = $("#" + key);
      if (!input) return;
      input.value = typeof account.job[key] === "string" ? account.job[key] : "";
      input.addEventListener("input", () => {
        const jobError = $("#job-error");
        if (jobError) jobError.hidden = true;
        saveJob();
      });
    });

    // 1. Job Profile Mode Switching (Paste vs Manual) anchored in .panel-header
    const jobPasteMode = $("#job-paste-mode");
    const jobManualMode = $("#job-manual-mode");
    const jobModeSwitchBtn = $("#job-mode-switch-btn");
    const jobModeHint = $("#job-mode-hint");
    let jobInputMode = "paste";

    function setJobMode(mode) {
      jobInputMode = mode;
      const jobError = $("#job-error");
      if (jobError) jobError.hidden = true;
      if (mode === "manual") {
        jobPasteMode.classList.add("is-hidden");
        jobManualMode.classList.remove("is-hidden");
        if (jobModeHint) jobModeHint.textContent = "Have a job description, HTML, or link?";
        if (jobModeSwitchBtn) jobModeSwitchBtn.textContent = "Paste job description instead";
      } else {
        jobManualMode.classList.add("is-hidden");
        jobPasteMode.classList.remove("is-hidden");
        if (jobModeHint) jobModeHint.textContent = "Don't have a job description?";
        if (jobModeSwitchBtn) jobModeSwitchBtn.textContent = "Enter 4 fields manually";
      }
    }

    if (jobModeSwitchBtn) {
      jobModeSwitchBtn.addEventListener("click", () => {
        setJobMode(jobInputMode === "paste" ? "manual" : "paste");
      });
    }

    // Always start in paste/link description mode by default
    setJobMode("paste");

    // 2. CV Section Extend Toggle ("Use CV for this interview?")
    const cvSectionToggle = $("#cv-section-toggle");
    const cvSectionBody = $("#cv-section-body");
    let isCvOpen = false;

    function setCvSectionOpen(open) {
      isCvOpen = open;
      if (open) {
        cvSectionBody.classList.remove("is-hidden");
        cvSectionBody.setAttribute("aria-hidden", "false");
        cvSectionToggle.setAttribute("aria-expanded", "true");
        cvSectionToggle.classList.add("is-open");
      } else {
        cvSectionBody.classList.add("is-hidden");
        cvSectionBody.setAttribute("aria-hidden", "true");
        cvSectionToggle.setAttribute("aria-expanded", "false");
        cvSectionToggle.classList.remove("is-open");
      }
    }

    if (cvSectionToggle) {
      cvSectionToggle.addEventListener("click", () => {
        setCvSectionOpen(!isCvOpen);
      });
    }

    // 3. CV Mode Switching inside CV Section (Saved vs Custom)
    const cvSavedMode = $("#cv-saved-mode");
    const cvCustomMode = $("#cv-custom-mode");
    const switchToCustomCvBtn = $("#switch-to-custom-cv");
    const switchToSavedCvBtn = $("#switch-to-saved-cv");
    const syncCvCheckbox = $("#sync-cv");
    const jobCvRawInput = $("#job-cv-raw");
    let cvInputMode = "saved";

    if (syncCvCheckbox) {
      syncCvCheckbox.checked = account.syncCV !== false;
      syncCvCheckbox.addEventListener("change", saveJob);
    }

    function setCvMode(mode) {
      cvInputMode = mode;
      const jobError = $("#job-error");
      if (jobError) jobError.hidden = true;
      if (mode === "custom") {
        cvSavedMode.classList.add("is-hidden");
        cvCustomMode.classList.remove("is-hidden");
      } else {
        cvCustomMode.classList.add("is-hidden");
        cvSavedMode.classList.remove("is-hidden");
        // Returning to the saved-CV banner must also restore the sync choice,
        // otherwise the visible mode and the checkbox disagree.
        if (syncCvCheckbox) {
          syncCvCheckbox.checked = true;
          saveJob();
        }
      }
    }

    if (switchToCustomCvBtn) {
      switchToCustomCvBtn.addEventListener("click", () => setCvMode("custom"));
    }
    if (switchToSavedCvBtn) {
      switchToSavedCvBtn.addEventListener("click", () => setCvMode("saved"));
    }

    // 4. Custom PDF Upload handling for this interview (Old style dropzone + card)
    let interviewPdf = null;
    let interviewPdfText = "";
    const interviewPdfDropzone = $("#interview-pdf-dropzone");
    const interviewPdfInput = $("#interview-pdf-input");
    const interviewPdfCard = $("#interview-pdf-card");
    const interviewPdfName = $("#interview-pdf-name");
    const interviewPdfSize = $("#interview-pdf-size");
    const interviewPdfStatus = $("#interview-pdf-status");

    function clearCustomInterviewPdf() {
      if (interviewPdf) {
        interviewPdf = null;
        interviewPdfText = "";
        if (interviewPdfInput) interviewPdfInput.value = "";
        if (interviewPdfCard) interviewPdfCard.classList.add("is-hidden");
        if (interviewPdfDropzone) interviewPdfDropzone.classList.remove("is-hidden");
        if (interviewPdfStatus) interviewPdfStatus.textContent = "";
      }
    }

    if (jobCvRawInput) {
      jobCvRawInput.addEventListener("input", () => {
        clearCustomInterviewPdf();
      });
    }

    async function handleInterviewPdf(file) {
      if (!file) return;
      if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") {
        if (interviewPdfStatus) interviewPdfStatus.textContent = "Please upload a valid PDF file (.pdf).";
        return;
      }
      if (jobCvRawInput) {
        jobCvRawInput.value = "";
      }
      const sizeStr = file.size > 1024 * 1024
        ? (file.size / (1024 * 1024)).toFixed(1) + " MB"
        : Math.round(file.size / 1024) + " KB";

      if (!api || typeof api.parseCvPdf !== "function") {
        if (interviewPdfStatus) interviewPdfStatus.textContent = "PDF parsing service is unavailable. Please paste your CV text instead.";
        return;
      }
      if (interviewPdfStatus) interviewPdfStatus.textContent = `Reading "${file.name}"...`;
      const parsed = await api.parseCvPdf(file);
      if (!parsed || !parsed.ok || !parsed.data || !parsed.data.text) {
        const msg = window.YourinErrors?.messageFromPayload?.(parsed?.data) ||
          "Could not extract text from this PDF. Please paste your CV text instead.";
        if (interviewPdfStatus) interviewPdfStatus.textContent = msg;
        error("#job-error", msg);
        return;
      }
      interviewPdfText = parsed.data.text;
      interviewPdf = { name: file.name, size: sizeStr };
      if (interviewPdfDropzone) interviewPdfDropzone.classList.add("is-hidden");
      if (interviewPdfCard) interviewPdfCard.classList.remove("is-hidden");
      if (interviewPdfName) interviewPdfName.textContent = file.name;
      if (interviewPdfSize) interviewPdfSize.textContent = sizeStr;
      if (interviewPdfStatus) interviewPdfStatus.textContent = `Attached "${file.name}" to this interview.`;
    }

    if (interviewPdfDropzone) {
      interviewPdfDropzone.addEventListener("click", () => {
        if (interviewPdfInput) interviewPdfInput.click();
      });
      interviewPdfDropzone.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          if (interviewPdfInput) interviewPdfInput.click();
        }
      });
      ["dragenter", "dragover"].forEach(eventName => {
        interviewPdfDropzone.addEventListener(eventName, e => {
          e.preventDefault();
          e.stopPropagation();
          interviewPdfDropzone.classList.add("drag-over");
        });
      });
      ["dragleave", "drop"].forEach(eventName => {
        interviewPdfDropzone.addEventListener(eventName, e => {
          e.preventDefault();
          e.stopPropagation();
          interviewPdfDropzone.classList.remove("drag-over");
        });
      });
      interviewPdfDropzone.addEventListener("drop", e => {
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
          handleInterviewPdf(e.dataTransfer.files[0]);
        }
      });
    }

    const interviewBrowseBtn = $("#interview-browse-pdf-btn");
    if (interviewBrowseBtn) {
      interviewBrowseBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        if (interviewPdfInput) interviewPdfInput.click();
      });
    }

    if (interviewPdfInput) {
      interviewPdfInput.addEventListener("change", () => {
        if (interviewPdfInput.files && interviewPdfInput.files[0]) {
          handleInterviewPdf(interviewPdfInput.files[0]);
        }
      });
    }

    const interviewReplaceBtn = $("#interview-replace-pdf-btn");
    if (interviewReplaceBtn) {
      interviewReplaceBtn.addEventListener("click", () => {
        if (interviewPdfInput) interviewPdfInput.click();
      });
    }

    const interviewRemoveBtn = $("#interview-remove-pdf-btn");
    if (interviewRemoveBtn) {
      interviewRemoveBtn.addEventListener("click", () => {
        clearCustomInterviewPdf();
        if (jobCvRawInput) {
          jobCvRawInput.value = "";
          jobCvRawInput.focus();
        }
      });
    }

    $("#job-form").addEventListener("submit", async event => {
      event.preventDefault();
      const jobError = $("#job-error");
      if (jobError) jobError.hidden = true;
      saveJob();

      if (jobInputMode === "paste") {
        if (!account.job["job-source"]) {
          return error("#job-error", "Paste a job description, HTML, or job link, or click 'Enter 4 fields manually'.");
        }
      } else {
        if (manualJobKeys.some(key => !account.job[key])) {
          return error("#job-error", "Enter a value for each of the 4 job profile fields.");
        }
      }

      let cvText = null;
      let cvLocal = ["", "", "", ""];
      let cvPdf = null;
      let cvMode = "text";

      if (isCvOpen) {
        if (cvInputMode === "custom") {
          if (interviewPdf) {
            cvText = buildCvText(interviewPdfText);
            cvLocal = [interviewPdfText, "", "", ""];
            cvPdf = { ...interviewPdf };
            cvMode = "pdf";
          } else {
            const rawText = jobCvRawInput ? jobCvRawInput.value.trim() : "";
            if (!rawText) {
              return error("#job-error", "Paste your CV text or upload a PDF resume, or switch back to saved CV.");
            }
            cvLocal = [rawText, "", "", ""];
            cvText = buildCvText(rawText);
            cvMode = "text";
          }
        } else if (syncCvCheckbox && syncCvCheckbox.checked) {
          await cvSyncPromise;
          if (account.cvPdf || account.cvMode === "pdf") {
            cvLocal = [...account.cv];
            cvText = buildCvText(account.cv);
            cvPdf = account.cvPdf ? { ...account.cvPdf } : null;
            cvMode = "pdf";
          } else {
            cvLocal = [...account.cv];
            cvText = buildCvText(account.cv);
            cvMode = "text";
          }
        }
      }

      const jobTitle = (account.job["job-title"] || "").trim();
      const jobProfile = {
        title: jobTitle.slice(0, 200),
        domain: (account.job.domain || "").trim().slice(0, 200),
        company: (account.job.company || "").trim().slice(0, 200),
        level: (account.job.position || "").trim().slice(0, 200),
        description: (jobInputMode === "paste" ? (account.job["job-source"] || "").trim() : "").slice(0, 20000)
      };
      const payload = {
        job_profile: jobProfile,
        cv: cvText,
        name: uniqueInterviewName(jobTitle || "New Interview " + (account.interviews.length + 1))
      };

      const submitButton = $("#job-form button[type='submit']");
      const originalButtonText = submitButton ? submitButton.textContent : "";
      let loading = null;
      if (submitButton) {
        submitButton.disabled = true;
        submitButton.textContent = "Creating interview...";
      }
      if (window.YourinUI?.loading?.show) {
        loading = window.YourinUI.loading.show({
          title: "Creating your interview",
          eyebrow: "Please wait",
          detail: "Reading the role and writing your first questions.",
          steps: [
            "Reading the job profile...",
            "Finding role-specific themes...",
            "Writing interview questions...",
            "Preparing your interview..."
          ],
          coldStartAfter: null
        });
      }

      try {
        const result = await api.request("/api/interviews", {
          method: "POST",
          body: JSON.stringify(payload),
          loading: false
        });
        if (!result.ok || !result.data || !result.data.id) {
          const message = window.YourinErrors?.messageFromPayload?.(result.data) ||
            "Unable to create the interview. Please try again.";
          error("#job-error", message);
          return;
        }

        const created = result.data;
        const viewResult = await api.request(`/api/interviews/${encodeURIComponent(created.id)}`, {
          loading: false
        });
        if (viewResult.status === 401) return;
        const view = viewResult.ok ? viewResult.data : null;
        if (!view) {
          window.YourinErrors?.showToast?.(
            "Interview created, but the full question list could not be loaded. Reopen it from Your Interview.",
            { type: "warning" }
          );
        }

        const createdItem = addServerInterview(created, view, {
          name: payload.name,
          cv: cvLocal,
          cvPdf,
          cvMode,
          job: { ...account.job },
          jobProfile
        });
        go(`interview.html?id=${encodeURIComponent(createdItem.id)}`);
      } catch (err) {
        console.error("Interview creation failed:", err);
        error("#job-error", "Unable to create the interview. Please try again.");
      } finally {
        if (loading) loading.hide();
        if (submitButton) {
          submitButton.disabled = false;
          submitButton.textContent = originalButtonText;
        }
      }
    });
    $$("[data-save-job]").forEach(link => link.addEventListener("click", saveJob));
    // Enable this form only after its submit handler and cached inputs are
    // ready. An early native submit otherwise reloads the page and loses input.
    $("#job-source").readOnly = false;
    $("#job-form button[type='submit']").disabled = false;
    $("#job-form").inert = false;
  }

  if (page === "interview" || page === "interview-1" || page === "interview-2" || page === "interview-3" || $("#interview-step-track")) {
    let requestedInterviewId = null;
    try {
      requestedInterviewId = new URLSearchParams(window.location.search).get("id");
    } catch (_) {}

    let interview = requestedInterviewId
      ? account.interviews.find(item => item.id === requestedInterviewId)
      : activeInterview();
    let initialServerView = null;

    if (requestedInterviewId && !interview) {
      const fetched = await api.request(`/api/interviews/${encodeURIComponent(requestedInterviewId)}`, {
        loading: { title: "Loading interview", detail: "Fetching your interview questions.", coldStartAfter: null },
        notify: true
      });
      if (fetched.status === 401) return;
      if (fetched.ok && fetched.data && fetched.data.id) {
        initialServerView = fetched.data;
        interview = serverInterviewFromView(fetched.data);
        account.interviews.unshift(interview);
        account.activeId = interview.id;
        save();
      } else {
        window.YourinErrors?.showBanner?.(
          "Unable to load this interview from the server. Please return to Your Interview and try again.",
          { type: "error", actionLabel: "Retry", onAction: () => window.location.reload() }
        );
        return;
      }
    } else if (requestedInterviewId && interview && account.activeId !== interview.id) {
      account.activeId = interview.id;
      save();
    }

    if (!interview) {
      interview = startInterview();
    }

    let signOutAfterSave = false;

    function isServerInterview() {
      return Boolean(interview && interview.server === true && interview.id);
    }

    let followBusy = false;
    let awaitingFollowIndex = null;
    let currentFollowId = null;
    let decisionTimer = null;
    let changingQuestion = false;
    let exitTarget = null;
    let allowUnload = false;
    const cursorKey = `yourin:cursor:${interview.id}`;
    function activeFollowUp(index = currentStep) {
      return [...(interview.followUps || [])].reverse().find(f => f.parent_index === index && f.status !== "invalidated");
    }
    function visibleFollowUp() {
      return (interview.followUps || []).find(f => f.request_id === currentFollowId && ["ready", "answered"].includes(f.status));
    }
    function followDraftKey(follow = visibleFollowUp() || activeFollowUp()) {
      return `yourin:follow-up:${interview.id}:${follow?.request_id || "none"}`;
    }
    function followDraft(follow = visibleFollowUp() || activeFollowUp()) {
      try { return sessionStorage.getItem(followDraftKey(follow)) ?? follow?.answer ?? ""; }
      catch (_) { return follow?.answer || ""; }
    }
    function mainDraftKey(index) {
      return `yourin:draft:${USER_ID}:${interview.id}:${index}`;
    }
    function mainDraft(index) {
      try { return sessionStorage.getItem(mainDraftKey(index)); } catch (_) { return null; }
    }
    function clearMainDraft(index) {
      try { sessionStorage.removeItem(mainDraftKey(index)); } catch (_) {}
    }
    function storeComposer() {
      if (!answerInput) return;
      const follow = visibleFollowUp();
      if (follow) {
        if (follow.status === "ready") {
          try { sessionStorage.setItem(followDraftKey(follow), answerInput.value); } catch (_) {}
        }
      } else {
        interview.answers[currentStep] = answerInput.value;
        if (answerInput.value === interview.submittedTexts?.[currentStep]) clearMainDraft(currentStep);
        else {
          try { sessionStorage.setItem(mainDraftKey(currentStep), answerInput.value); } catch (_) {}
        }
      }
      scheduleSave();
    }
    function spokenQuestion() {
      const follow = visibleFollowUp();
      return follow ? `Regarding your previous answer: ${follow.question}` : (questions[currentStep] || "");
    }
    async function followWrite(action, extra = {}) {
      flushSave();
      if (followBusy) return false;
      followBusy = true;
      const draftKey = followDraftKey();
      try {
        return await enqueueServerWrite(async () => {
          const result = await api.request(`/api/interviews/${encodeURIComponent(interview.id)}/follow-up${action}`, {
            method: "POST", loading: false, notify: true,
            body: JSON.stringify({ revision: interview.revision, ...extra })
          });
          if (!result.ok || !result.data) {
            if (result.status === 409) await refreshServerInterview();
            return false;
          }
          applyServerView(interview, result.data, { preserveDrafts: true });
          if (action === "/answer" || action === "/skip") {
            if (currentFollowId === extra.request_id) currentFollowId = null;
            try { sessionStorage.removeItem(draftKey); } catch (_) {}
          }
          startGradingPoll();
          return true;
        });
      } finally { followBusy = false; }
    }
    async function saveFollowDraft() {
      const follow = visibleFollowUp();
      const text = followDraft(follow);
      if (follow?.status !== "ready" || !text.trim()) return true;
      return followWrite("/answer", { request_id: follow.request_id, text });
    }
    function clearDecisionTimer() {
      if (decisionTimer) clearTimeout(decisionTimer);
      decisionTimer = null;
    }
    async function advanceAfterDecision() {
      if (awaitingFollowIndex === null || changingQuestion || exitTarget) return;
      const from = awaitingFollowIndex;
      const follow = activeFollowUp(from);
      if (follow?.status === "generating") {
        updateAnswerStatusUI();
        if (nextBtn) nextBtn.disabled = true;
        if (answerInput) answerInput.readOnly = true;
        if (!decisionTimer) {
          decisionTimer = setTimeout(async () => {
            decisionTimer = null;
            const latest = activeFollowUp(from);
            if (awaitingFollowIndex !== from || latest?.request_id !== follow.request_id || latest?.status !== "generating") return;
            await followWrite("/skip", { request_id: follow.request_id, only_if_generating: true });
            await advanceAfterDecision();
          }, 15000);
        }
        return;
      }
      clearDecisionTimer();
      awaitingFollowIndex = null;
      if (follow?.status === "ready") renderStep(from, follow.request_id);
      else await moveToNextMain(from);
    }
    function leaveInterview(url) {
      allowUnload = true;
      clearDecisionTimer();
      if (gradingPoll) {
        window.clearTimeout(gradingPoll);
        gradingPoll = null;
      }
      go(url);
    }

    async function moveToNextMain(from) {
      if (from < totalQuestions - 1) {
        if (isServerInterview() && interview.currentQuestion !== from + 1 && !await saveProgressToServer(from + 1)) {
          showAnswerError("Could not save your position. Try Next again.");
          return;
        }
        renderStep(from + 1);
      } else {
        save();
        leaveInterview(interview.server && interview.id ? `done-interview.html?id=${encodeURIComponent(interview.id)}` : "done-interview.html");
      }
    }

    let writeQueue = Promise.resolve();
    let pendingServerWrites = 0;
    function enqueueServerWrite(task) {
      pendingServerWrites += 1;
      const next = writeQueue.then(task, task);
      writeQueue = next.catch(() => {}).finally(() => {
        pendingServerWrites = Math.max(0, pendingServerWrites - 1);
      });
      return next;
    }

    window.addEventListener("beforeunload", event => {
      if (allowUnload) return;
      if (pendingServerWrites > 0 || (interview.followUp?.status === "ready" && followDraft().trim())) {
        event.preventDefault();
        event.returnValue = "";
      }
    });

    function applyServerView(target, view, options = {}) {
      if (!target || !view) return;
      if (Number.isInteger(view.revision) && view.revision < target.revision) return;
      const preserveDrafts = options.preserveDrafts === true;
      const draftSource = options.draftSource || target;
      if (typeof view.name === "string" && view.name.trim()) target.name = view.name.trim();
      if (typeof view.status === "string") target.status = view.status;
      if (view.was_interrupted === true || view.status === "interrupted") target.wasInterrupted = true;
      if (view.root_interview_id) target.rootInterviewId = view.root_interview_id;
      if (Number.isInteger(view.attempt_number)) target.attemptNumber = view.attempt_number;
      if (Number.isInteger(view.revision)) target.revision = view.revision;
      if (Number.isInteger(view.current_question)) target.currentQuestion = view.current_question;
      if (Array.isArray(view.questions)) {
        target.questionDetails = view.questions;
        target.questions = view.questions.map(question => (
          typeof question === "string" ? question : (question && typeof question.text === "string" ? question.text : "")
        ));
        target.totalQuestions = view.questions.length || target.totalQuestions || 3;
      }
      target.report = view.report || target.report || null;
      target.followUp = view.follow_up || null;
      target.followUps = view.follow_ups?.length ? view.follow_ups : (view.follow_up ? [view.follow_up] : []);
      target.gradingIds = (view.answers || []).map(answer => answer.grading_id);
      const answers = Array.isArray(view.answers) ? view.answers : [];
      const prevAnswers = Array.isArray(draftSource.answers) ? draftSource.answers : [];
      const prevSubmitted = Array.isArray(draftSource.submittedTexts) ? draftSource.submittedTexts : [];
      const answerCount = (Array.isArray(view.questions) && view.questions.length)
        || (Number.isInteger(target.totalQuestions) && target.totalQuestions > 0 ? target.totalQuestions : 3);
      const texts = [];
      const statuses = [];
      const grades = [];
      const errors = [];
      const serverTexts = [];
      for (let i = 0; i < answerCount; i++) {
        const answer = answers[i] || {};
        const serverText = typeof answer.text === "string" ? answer.text : "";
        const localText = typeof prevAnswers[i] === "string" ? prevAnswers[i] : "";
        const submittedText = typeof prevSubmitted[i] === "string" ? prevSubmitted[i] : "";
        const draft = mainDraft(i);
        if (view.status === "finalized" || draft === serverText) clearMainDraft(i);
        const hasUnsentDraft = preserveDrafts && view.status !== "finalized" &&
          (draft !== null ? draft !== serverText : localText !== submittedText);
        texts.push(hasUnsentDraft ? (draft ?? localText) : serverText);
        serverTexts.push(serverText);
        statuses.push(typeof answer.grading_status === "string" ? answer.grading_status : "unanswered");
        grades.push(answer.grade || null);
        errors.push(answer.error_code || null);
      }
      target.answers = texts;
      target.answerStatuses = statuses;
      target.answerGrades = grades;
      target.answerErrors = errors;
      target.submittedTexts = serverTexts;
      scheduleSave();
    }

    async function refreshServerInterview({ allowFollowRecovery = true } = {}) {
      if (!isServerInterview()) return null;
      const result = await api.request(`/api/interviews/${encodeURIComponent(interview.id)}`, {
        loading: false,
        notify: false
      });
      if (result.ok && result.data) {
        applyServerView(interview, result.data, { preserveDrafts: true });
        if (allowFollowRecovery && currentFollowId && !visibleFollowUp()) {
          renderStep(currentStep);
          showAnswerError("This follow-up changed in another tab. Your draft is kept in this tab; review the current main answer before continuing.");
        }
      } else if (result.status === 409) {
        // keep local state; backend may have moved
      }
      return result;
    }

    function submitCurrentAnswer(index) {
      flushSave();
      return enqueueServerWrite(async () => {
        if (!isServerInterview()) return true;
        const text = String(interview.answers[index] || "");
        if (!text.trim()) return true;
        const status = Array.isArray(interview.answerStatuses) ? interview.answerStatuses[index] : "";
        const submitted = Array.isArray(interview.submittedTexts) ? String(interview.submittedTexts[index] || "") : "";
        if ((status === "graded" || status === "pending") && text === submitted) {
          return true;
        }
        try {
          const combined = activeFollowUp(index);
          const retryCombined = status === "rejected" && text === submitted && combined?.status === "answered";
          const path = retryCombined ? "follow-up/retry-grade" : `answers/${index}`;
          const result = await api.request(`/api/interviews/${encodeURIComponent(interview.id)}/${path}`, {
            method: "POST",
            body: JSON.stringify({ revision: interview.revision, ...(retryCombined ? { request_id: combined.request_id } : { text }) }),
            loading: false
          });
          if (!result.ok || !result.data) {
            if (result.status === 409) await refreshServerInterview();
            if (window.YourinErrors && typeof window.YourinErrors.handleStatus === "function") {
              window.YourinErrors.handleStatus(result.status, result.data);
            }
            return false;
          }
          applyServerView(interview, result.data, { preserveDrafts: true });
          startGradingPoll();
          updateAnswerStatusUI();
          return true;
        } catch (err) {
          console.error("Submit answer failed:", err);
          return false;
        }
      });
    }

    function saveProgressToServer(targetStep, status = "in_progress", includeAnswers = false) {
      return enqueueServerWrite(async () => {
        if (!isServerInterview()) return true;
        const nextStatus = status === "interrupted" ? "interrupted" : "in_progress";
        try {
          const result = await api.request(`/api/interviews/${encodeURIComponent(interview.id)}/progress`, {
            method: "POST",
            body: JSON.stringify({
              revision: interview.revision,
              current_question: Math.max(0, Math.min(
                (Array.isArray(interview.questions) && interview.questions.length
                  ? interview.questions.length - 1 : 2), targetStep)),
              status: nextStatus,
              ...(includeAnswers ? { answers: interview.answers } : {})
            }),
            loading: false,
            notify: true
          });
          if (result.ok && result.data) {
            applyServerView(interview, result.data, { preserveDrafts: true });
            return true;
          }
          if (result.status === 409) await refreshServerInterview();
          return false;
        } catch (_) {
          return false;
        }
      });
    }

    let gradingPoll = null;
    let pollInFlight = false;
    let pollStopped = false;
    let decisionPollAttempt = 0;
    function startGradingPoll(resetDecision = false) {
      if (!isServerInterview() || pollStopped) return;
      if (resetDecision) {
        decisionPollAttempt = 0;
        if (gradingPoll) window.clearTimeout(gradingPoll);
        gradingPoll = null;
      }
      if (gradingPoll || pollInFlight) return;
      const hasPending = interview.answerStatuses?.some(status => status === "pending");
      if (!hasPending && !(interview.followUps || []).some(f => f.status === "generating")) return;
      const delay = awaitingFollowIndex !== null
        ? [350, 600, 1000, 1500][Math.min(decisionPollAttempt++, 3)] : 1500;
      gradingPoll = window.setTimeout(async () => {
        gradingPoll = null;
        pollInFlight = true;
        try {
          await refreshServerInterview({ allowFollowRecovery: !(followBusy || changingQuestion || pendingServerWrites > 0) });
          if (pollStopped) return;
          updateAnswerStatusUI();
          await advanceAfterDecision();
        } finally {
          pollInFlight = false;
          startGradingPoll();
        }
      }, delay);
    }

    function updateAnswerStatusUI() {
      const status = Array.isArray(interview.answerStatuses) ? (interview.answerStatuses[currentStep] || "") : "";
      let element = document.getElementById("answer-status");
      if (!element) {
        element = document.createElement("span");
        element.id = "answer-status";
        element.style.marginLeft = "0.75rem";
        element.style.fontSize = "0.85rem";
        const badge = document.getElementById("question-badge");
        if (badge && badge.parentNode) badge.parentNode.insertBefore(element, badge.nextSibling);
      }
      const grade = Array.isArray(interview.answerGrades) ? interview.answerGrades[currentStep] : null;
      if (awaitingFollowIndex === currentStep && activeFollowUp()?.status === "generating") {
        element.textContent = "Checking your answer...";
      } else if (visibleFollowUp()?.status === "ready") {
        element.textContent = "Answer this follow-up to continue.";
      } else if (status === "graded" && grade && typeof grade.score === "number") {
        element.textContent = "Graded";
      } else if (status === "pending") {
        element.textContent = "Grading...";
      } else if (status === "rejected") {
        const code = Array.isArray(interview.answerErrors) ? interview.answerErrors[currentStep] : null;
        element.textContent = code ? `Rejected (${code})` : "Rejected - resubmit";
      } else if (status === "skipped") {
        element.textContent = "Skipped";
      } else if (status === "draft") {
        element.textContent = "Draft";
      } else {
        element.textContent = "";
      }
      let retry = document.getElementById("retry-follow-up-grade");
      if (!retry) {
        retry = document.createElement("button");
        retry.type = "button";
        retry.id = "retry-follow-up-grade";
        retry.className = "btn btn-secondary";
        retry.textContent = "Retry grading";
        retry.addEventListener("click", async () => {
          const follow = activeFollowUp();
          retry.disabled = true;
          if (follow?.status === "answered") await followWrite("/retry-grade", { request_id: follow.request_id });
          else await enqueueServerWrite(async () => {
            const result = await api.request(`/api/interviews/${encodeURIComponent(interview.id)}/answers/${currentStep}/retry-grade`, {
              method: "POST", body: JSON.stringify({ revision: interview.revision }), loading: false, notify: true });
            if (result.ok && result.data) applyServerView(interview, result.data, { preserveDrafts: true });
            else if (result.status === 409) await refreshServerInterview();
            startGradingPoll();
          });
          retry.disabled = false;
          updateAnswerStatusUI();
        });
        element.after(retry);
      }
      retry.hidden = ["generating", "ready"].includes(activeFollowUp()?.status) || !["pending", "rejected"].includes(status);
    }

    if (isServerInterview()) {
      if (!Array.isArray(interview.answerStatuses)) interview.answerStatuses = ["unanswered", "unanswered", "unanswered"];
      if (!Array.isArray(interview.answerGrades)) interview.answerGrades = [null, null, null];
      if (!Array.isArray(interview.answerErrors)) interview.answerErrors = [null, null, null];
      if (!Array.isArray(interview.submittedTexts)) interview.submittedTexts = ["", "", ""];
      try {
        // Keep the loading overlay up until the real questions (or a cached
        // copy) are ready, so the page never shows placeholder questions.
        const initial = initialServerView ? { ok: true, data: initialServerView } : await api.request(`/api/interviews/${encodeURIComponent(interview.id)}`, {
          loading: {
            title: "Loading your interview",
            detail: "Fetching your questions and saved answers.",
            coldStartAfter: 5000
          },
          notify: true
        });
        if (initial.ok && initial.data) {
          const tabInterview = tabState?.accounts.find(item => identity(item.username) === identity(tabState.currentAccount))
            ?.interviews.find(item => item.id === interview.id);
          applyServerView(interview, initial.data, { preserveDrafts: true, draftSource: tabInterview || interview });
        }
      } catch (_) {}
      if (Array.isArray(interview.answerStatuses) && interview.answerStatuses.some(status => status === "pending")) {
        startGradingPoll();
      }
    }

    const fallbackQuestions = DATA.questions || [
      "Imagine you're tasked with curating a time capsule that defines the year 2026 for an alien civilization. What are three objects you put inside?",
      "To be, or not to be, that is the question: whether 'tis nobler in the mind to suffer the slings and arrows of outrageous fortune, or to take arms against a sea of troubles, and by opposing end them.",
      "Wat een wartaa. Het is echt niet alsof ik bezorgd om je was ofzo. Mijn colonne verplaatste zich puur toevallig langs deze strategische route, dus haal je maar niks in je hoofd, begrepen?"
    ];
    const storedQuestions = Array.isArray(interview.questions)
      ? interview.questions.filter(question => typeof question === "string")
      : [];
    const usesStoredQuestions = interview.server === true || storedQuestions.length > 0;
    const questions = usesStoredQuestions ? storedQuestions : fallbackQuestions;
    const totalQuestions = usesStoredQuestions
      ? (Number.isInteger(interview.totalQuestions) && interview.totalQuestions > 0
        ? interview.totalQuestions
        : Math.max(3, questions.length))
      : questions.length;

    let currentStep = 0;
    try {
      const params = new URLSearchParams(window.location.search);
      const qParam = parseInt(params.get("q"), 10);
      if (!isNaN(qParam) && qParam >= 1 && qParam <= Math.max(1, questions.length)) {
        currentStep = qParam - 1;
      } else if (isServerInterview() && Number.isInteger(interview.currentQuestion)) {
        currentStep = Math.max(0, Math.min(questions.length - 1, interview.currentQuestion));
      }
    } catch (_) {}
    const pendingFollow = (interview.followUps || []).find(f => ["generating", "ready"].includes(f.status));
    if (pendingFollow) {
      currentStep = pendingFollow.parent_index;
      awaitingFollowIndex = currentStep;
    }

    // The planner schedules 6-12 questions (15 max), so the answer slots
    // follow the real question count instead of a hard-coded three. They are
    // only ever grown, never truncated: an in-flight draft must survive.
    const answerSlots = Math.min(15, Math.max(3, questions.length,
      Number.isInteger(interview.totalQuestions) ? interview.totalQuestions : 0));
    while (interview.answers.length < answerSlots) {
      interview.answers.push("");
    }
    if (!Array.isArray(interview.answerStatuses)) interview.answerStatuses = [];
    if (!Array.isArray(interview.answerGrades)) interview.answerGrades = [];
    if (!Array.isArray(interview.answerErrors)) interview.answerErrors = [];
    if (!Array.isArray(interview.submittedTexts)) interview.submittedTexts = [];
    while (interview.answerStatuses.length < answerSlots) interview.answerStatuses.push("unanswered");
    while (interview.answerGrades.length < answerSlots) interview.answerGrades.push(null);
    while (interview.answerErrors.length < answerSlots) interview.answerErrors.push(null);
    while (interview.submittedTexts.length < answerSlots) interview.submittedTexts.push("");
    const questionTitle = $("#question-title");
    const questionBadge = $("#question-badge");
    const questionText = $("#question-text");
    const generationNotice = $("#generation-notice");
    const answerSection = $("#answer-section");
    const interviewNavigation = $("#interview-navigation");
    const answerInput = $("#answer");
    const charCountEl = $("#answer-char-count");
    const prevBtn = $("#prev-question-btn");
    const nextBtn = $("#next-question-btn");
    const micToggleBtn = $("#mic-toggle-btn");
    const micLabel = $("#mic-btn-label");
    const micSub = $("#mic-btn-sub");
    const voiceWaveform = $("#voice-waveform");
    const exitModal = $("#interview-exit-modal");
    const exitModalName = $("#saved-name");
    const exitModalConfirmBtn = $("#exit-modal-confirm-btn");
    const exitModalCancelBtn = $("#exit-modal-cancel-btn");
    const saveQuitBtn = $("#save-quit-btn");
    const exitError = $("#interview-exit-error");
    const answerError = $("#interview-answer-error");

    const robotStage = $("#robot-stage");
    const robotReplayBtn = $("#robot-replay-btn");
    const interviewStarBtn = $("#interview-star-btn");
    let mimeTimer = null;
    let typingGazeTimer = null;
    let isRobotSpeaking = false;

    function syncInterviewStarButton() {
      if (!interviewStarBtn) return;
      const follow = visibleFollowUp();
      const qText = questions[currentStep]?.trim() || "";
      const canStar = !follow && Boolean(qText);
      interviewStarBtn.classList.toggle("is-hidden", !canStar);
      if (!canStar) return;
      const starred = isQuestionStarred(interview.id, currentStep);
      interviewStarBtn.classList.toggle("is-starred", starred);
      interviewStarBtn.setAttribute("aria-pressed", String(starred));
      interviewStarBtn.textContent = starred ? "★ Starred" : "☆ Star";
    }

    interviewStarBtn?.addEventListener("click", () => {
      if (visibleFollowUp()) return;
      const qText = questions[currentStep]?.trim();
      if (!qText) return;
      const draftAnswer = (answerInput && Number(answerInput.dataset.answer) === currentStep)
        ? answerInput.value.trim()
        : (interview.answers[currentStep] || "").trim();
      toggleStarredQuestion({
        id: makeStarId(interview.id, currentStep),
        interviewId: interview.id,
        rootInterviewId: interview.rootInterviewId || interview.id,
        interviewName: interview.name || "Interview",
        questionIndex: currentStep,
        question: qText,
        answer: draftAnswer || "In progress",
        feedback: "This answer has not been graded yet.",
        label: "",
        improvementTip: "",
        savedAt: new Date().toISOString()
      });
      syncInterviewStarButton();
    });

    function setReplayButtonState(speaking) {
      isRobotSpeaking = Boolean(speaking);
      if (!robotReplayBtn) return;
      const label = robotReplayBtn.querySelector("span");
      const icon = robotReplayBtn.querySelector("svg path");
      robotReplayBtn.classList.toggle("is-speaking", isRobotSpeaking);
      robotReplayBtn.setAttribute(
        "aria-label",
        isRobotSpeaking ? "Stop question reading" : "Replay question reading"
      );
      if (label) label.textContent = isRobotSpeaking ? "Stop" : "Replay";
      if (icon) icon.setAttribute("d", isRobotSpeaking ? "M6 6h12v12H6z" : "M8 5v14l11-7z");
    }

    // A fallback question set (the AI writer was unavailable) must never look
    // like the real one: say so, instead of silently showing generic prompts.
    function updateGenerationNotice() {
      if (!generationNotice) return;
      generationNotice.hidden = true;
      generationNotice.classList.add("is-hidden");
      generationNotice.textContent = "";
    }

    let isRecording = false;

    function setRobotGaze(x, y) {
      if (!robotStage) return;
      robotStage.style.setProperty("--eye-x", `${x}px`);
      robotStage.style.setProperty("--eye-y", `${y}px`);
    }

    function resetRobotGaze() {
      if (!robotStage) return;
      setRobotGaze(0, 0);
      robotStage.classList.remove("is-watching", "is-typing");
    }

    function updateGazeOnTyping() {
      if (!robotStage || !answerInput) return;
      if (robotStage.classList.contains("is-miming")) return;

      robotStage.classList.remove("is-idle");
      robotStage.classList.add("is-watching", "is-typing");

      const text = answerInput.value;
      const cursorPos = answerInput.selectionStart ?? text.length;
      const totalLen = Math.max(1, text.length);
      const ratio = Math.max(0, Math.min(1, cursorPos / totalLen));
      const eyeX = (ratio - 0.5) * 6.4;
      setRobotGaze(eyeX.toFixed(1), 3.5);

      if (typingGazeTimer) clearTimeout(typingGazeTimer);
      typingGazeTimer = setTimeout(() => {
        if (!robotStage.classList.contains("is-miming") && !isRecording) {
          robotStage.classList.remove("is-typing");
          setRobotGaze(0, 2);
        }
      }, 1600);
    }

    let mimeGeneration = 0;
    function startRobotMime(customDuration) {
      const generation = ++mimeGeneration;
      if (!robotStage) return;
      setReplayButtonState(false);
      if (mimeTimer) clearTimeout(mimeTimer);
      if (typingGazeTimer) clearTimeout(typingGazeTimer);
      resetRobotGaze();

      const qText = spokenQuestion();
      if (window.Voice && typeof window.Voice.speak === "function" && window.Voice.ttsSupported()) {
        robotStage.classList.remove("is-miming", "is-listening", "is-watching", "is-typing");
        robotStage.classList.add("is-idle", "is-loading-tts");

        const started = window.Voice.speak(qText, {
          onStart: () => {
            if (generation !== mimeGeneration || !robotStage) return;
            setReplayButtonState(true);
            robotStage.classList.remove("is-idle", "is-listening", "is-watching", "is-typing", "is-loading-tts");
            robotStage.classList.add("is-miming");
          },
          onEnd: () => {
            if (generation === mimeGeneration) stopRobotMime();
          }
        });
        if (started) return;
        robotStage.classList.remove("is-loading-tts");
      }

      robotStage.classList.remove("is-idle", "is-listening", "is-watching", "is-typing", "is-loading-tts");
      robotStage.classList.add("is-miming");

      const duration = customDuration || Math.max(3000, Math.min(5500, qText.length * 40));

      mimeTimer = setTimeout(() => {
        if (generation === mimeGeneration) stopRobotMime();
      }, duration);
    }

    function stopRobotMime() {
      mimeGeneration += 1;
      setReplayButtonState(false);
      if (mimeTimer) clearTimeout(mimeTimer);
      if (window.Voice && typeof window.Voice.stopSpeaking === "function") {
        window.Voice.stopSpeaking();
      }
      if (!robotStage) return;
      robotStage.classList.remove("is-miming", "is-loading-tts");
      if (!isRecording) {
        robotStage.classList.add("is-idle");
      }
    }

    if (robotReplayBtn) {
      robotReplayBtn.addEventListener("click", () => {
        if (isRobotSpeaking) {
          stopRobotMime();
          return;
        }
        startRobotMime();
      });
    }

    function updateCharCount() {
      if (!charCountEl || !answerInput) return;
      const count = answerInput.value.length;
      charCountEl.textContent = `${count} character${count === 1 ? "" : "s"}`;
    }

    function renderStep(index, followId = null) {
      if (isRecording) stopRecording();
      stopRobotMime();
      currentStep = Math.max(0, Math.min(index, totalQuestions - 1));
      currentFollowId = followId;
      const follow = visibleFollowUp();
      if (!follow) currentFollowId = null;
      interview.currentQuestion = currentStep;
      try { sessionStorage.setItem(cursorKey, JSON.stringify({ index: currentStep, followId: currentFollowId })); } catch (_) {}
      updateGenerationNotice();
      clearAnswerError();
      if (questionTitle) questionTitle.textContent = `Question ${currentStep + 1}${follow ? " - Follow-up" : ""}`;
      if (questionBadge) questionBadge.textContent = `${currentStep + 1} of ${totalQuestions}${follow ? " - Follow-up" : ""}`;
      updateAnswerStatusUI();
      syncInterviewStarButton();
      if (questionText) questionText.textContent = spokenQuestion() || "This question is not available yet. Reopen the interview from Your Interview.";
      if (answerSection) answerSection.classList.remove("is-hidden");
      if (interviewNavigation) interviewNavigation.classList.remove("is-hidden");
      robotStage?.removeAttribute("aria-busy");
      if (answerInput) {
        answerInput.dataset.answer = currentStep;
        answerInput.value = follow ? followDraft(follow) : (interview.answers[currentStep] || "");
        answerInput.readOnly = follow?.status === "answered";
        answerInput.maxLength = 10000;
        updateCharCount();
      }
      if (micToggleBtn) micToggleBtn.disabled = follow?.status === "answered";
      document.getElementById("skip-question-btn")?.classList.toggle("is-hidden", follow?.status === "answered");
      if (prevBtn) {
        prevBtn.classList.toggle("is-hidden", currentStep === 0 && !follow);
        prevBtn.disabled = false;
      }
      if (nextBtn) {
        nextBtn.disabled = !questions[currentStep]?.trim();
        nextBtn.textContent = currentStep === totalQuestions - 1 ? "Finalize Interview" : "Next Question \u2192";
      }
      save();
      startRobotMime();
    }
    function clearAnswerError() {
      if (answerError) answerError.hidden = true;
      answerInput?.removeAttribute("aria-invalid");
      answerInput?.setCustomValidity("");
    }
    function showAnswerError(message) {
      if (answerError) { answerError.textContent = message; answerError.hidden = false; }
      answerInput?.setAttribute("aria-invalid", "true");
      answerInput?.focus();
    }

    if (answerInput) {
      answerInput.addEventListener("input", () => {
        clearAnswerError();
        storeComposer();
        updateCharCount();
        updateGazeOnTyping();
      });

      answerInput.addEventListener("focus", () => {
        if (!robotStage.classList.contains("is-miming") && !isRecording) {
          robotStage.classList.add("is-watching");
          setRobotGaze(0, 3);
        }
      });

      answerInput.addEventListener("blur", () => {
        if (!isRecording) {
          resetRobotGaze();
          if (!robotStage.classList.contains("is-miming")) {
            robotStage.classList.add("is-idle");
          }
        }
      });

      answerInput.addEventListener("keyup", updateGazeOnTyping);
      answerInput.addEventListener("click", updateGazeOnTyping);
    }

    async function changeQuestion(direction, button) {
      if (changingQuestion || exitTarget || !button || button.disabled) return;
      const from = currentStep;
      const follow = visibleFollowUp();
      storeComposer();
      flushSave();
      if (direction > 0 && !answerInput.value.trim()) {
        showAnswerError("Please answer this question before continuing.");
        return;
      }
      changingQuestion = true;
      clearDecisionTimer();
      awaitingFollowIndex = null;
      if (isRecording) stopRecording();
      button.disabled = true;
      answerInput.readOnly = true;
      try {
        if (direction < 0) {
          // Previous keeps a local draft; it never silently submits an answer.
          const previous = follow ? from : Math.max(0, from - 1);
          if (isServerInterview() && !await saveProgressToServer(previous)) {
            showAnswerError("Could not save your position. Try again."); return;
          }
          const previousFollow = !follow ? activeFollowUp(previous) : null;
          renderStep(previous, ["ready", "answered"].includes(previousFollow?.status) ? previousFollow.request_id : null);
        } else if (follow) {
          if (!await saveFollowDraft()) { showAnswerError("Could not save your follow-up. Try again."); return; }
          await moveToNextMain(from);
        } else if (isServerInterview()) {
          if (!await submitCurrentAnswer(from)) { showAnswerError("Could not submit your answer. Try again."); return; }
          if (!(interview.followUps || []).some(f => f.parent_index === from && f.status !== "invalidated")) {
            if (!await followWrite("", { parent_index: from, parent_grading_id: interview.gradingIds[from] })) return;
          }
          awaitingFollowIndex = from;
        } else { await moveToNextMain(from); }
      } finally {
        changingQuestion = false;
        button.disabled = false;
        answerInput.readOnly = visibleFollowUp()?.status === "answered";
      }
      if (awaitingFollowIndex !== null) {
        await advanceAfterDecision();
        startGradingPoll(true);
      }
    }
    prevBtn?.addEventListener("click", () => changeQuestion(-1, prevBtn));
    nextBtn?.addEventListener("click", () => changeQuestion(1, nextBtn));

    const skipBtn = document.getElementById("skip-question-btn");
    skipBtn?.addEventListener("click", async () => {
      if (changingQuestion || followBusy || exitTarget || !isServerInterview()) return;
      flushSave();
      const index = currentStep;
      const follow = visibleFollowUp();
      changingQuestion = true;
      clearDecisionTimer();
      awaitingFollowIndex = null;
      skipBtn.disabled = true;
      nextBtn.disabled = true;
      if (isRecording) stopRecording();
      stopRobotMime();
      try {
        let ok;
        if (follow?.status === "ready") {
          ok = await followWrite("/skip", { request_id: follow.request_id });
        } else if (follow) {
          ok = true;
        } else {
          ok = await enqueueServerWrite(async () => {
            const result = await api.request(`/api/interviews/${encodeURIComponent(interview.id)}/answers/${index}/skip`, {
              method: "POST", loading: false, notify: true,
              body: JSON.stringify({ revision: interview.revision })
            });
            if (result.ok && result.data) {
              // Explicitly discarding this composer must not be kept as an unsent draft.
              clearMainDraft(index);
              interview.answers[index] = "";
              applyServerView(interview, result.data, { preserveDrafts: true });
              return true;
            }
            if (result.status === 409) await refreshServerInterview();
            return false;
          });
        }
        if (ok) { await moveToNextMain(index); startGradingPoll(); }
      } finally {
        changingQuestion = false;
        skipBtn.disabled = false;
        nextBtn.disabled = false;
      }
    });

    async function persistInterviewBeforeExit() {
      if (isRecording) stopRecording();
      storeComposer();
      flushSave();
      const leavingFollow = visibleFollowUp();
      const followSaved = await saveFollowDraft();
      const resumeStep = leavingFollow?.status === "ready" && activeFollowUp()?.status === "answered"
        ? Math.min(currentStep + 1, totalQuestions - 1) : currentStep;
      const saved = followSaved && await saveProgressToServer(resumeStep, "interrupted", true);
      await writeQueue;
      return saved;
    }

    saveQuitBtn?.addEventListener("click", async () => {
      if (changingQuestion || exitTarget || saveQuitBtn.disabled) return;
      exitTarget = "dashboard.html";
      saveQuitBtn.disabled = true;
      saveQuitBtn.setAttribute("aria-busy", "true");
      const saveQuitLabel = saveQuitBtn.querySelector("span");
      const originalLabel = saveQuitLabel ? saveQuitLabel.textContent : saveQuitBtn.textContent;
      if (saveQuitLabel) saveQuitLabel.textContent = "Saving…";
      else saveQuitBtn.textContent = "Saving…";
      try {
        if (await persistInterviewBeforeExit()) {
          save();
          leaveInterview("dashboard.html");
          return;
        }
      } catch (_) { /* Report the same failure below. */ }
      exitTarget = null;
      saveQuitBtn.disabled = false;
      saveQuitBtn.removeAttribute("aria-busy");
      if (saveQuitLabel) saveQuitLabel.textContent = originalLabel;
      else saveQuitBtn.textContent = originalLabel;
      showAnswerError("Could not save your interview. Please try again.");
    });

    const exitBackground = $$(".site-header, .interview-panel, .site-footer");
    function setExitDialogOpen(open) {
      exitModal.classList.toggle("is-hidden", !open);
      if (!open) exitModalConfirmBtn?.classList.remove("is-programmatic-focus");
      exitBackground.forEach(element => { element.inert = open; });
    }
    exitModalConfirmBtn?.addEventListener("blur", () => {
      exitModalConfirmBtn.classList.remove("is-programmatic-focus");
    });
    exitModalConfirmBtn?.addEventListener("click", async event => {
      event.preventDefault();
      exitModalConfirmBtn.disabled = true;
      exitModalCancelBtn.disabled = true;
      exitModalConfirmBtn.textContent = "Saving...";
      exitError.hidden = true;
      if (!await persistInterviewBeforeExit()) {
        exitError.textContent = "Could not save your interview. Try again or keep answering.";
        exitError.hidden = false;
        exitModalConfirmBtn.disabled = false;
        exitModalCancelBtn.disabled = false;
        exitModalConfirmBtn.textContent = "Save and leave";
        return;
      }
      if (signOutAfterSave) {
        try { await api.signOut(); }
        catch (_) {
          exitError.textContent = "Could not sign out. Try again.";
          exitError.hidden = false;
          exitModalConfirmBtn.disabled = false;
          exitModalCancelBtn.disabled = false;
          return;
        }
        try { sessionStorage.removeItem("yourin:redirectAfterLogin"); } catch (_) {}
        cacheUsername("");
      }
      leaveInterview(exitTarget || "dashboard.html");
    });
    exitModalCancelBtn?.addEventListener("click", () => {
      exitTarget = null;
      signOutAfterSave = false;
      setExitDialogOpen(false);
      answerInput?.focus();
      advanceAfterDecision();
    });
    function triggerSaveAndExit(targetHref) {
      if (changingQuestion || !exitModal || !exitModal.classList.contains("is-hidden")) return;
      storeComposer();
      flushSave();
      exitTarget = targetHref || "dashboard.html";
      if (exitModalName) exitModalName.textContent = interview.name;
      exitError.hidden = true;
      exitModalConfirmBtn.textContent = "Save and leave";
      exitModalConfirmBtn.disabled = false;
      exitModalCancelBtn.disabled = false;
      setExitDialogOpen(true);
      exitModalConfirmBtn.classList.add("is-programmatic-focus");
      exitModalConfirmBtn.focus({ preventScroll: true });
    }
    exitModal?.addEventListener("keydown", event => {
      if (event.key === "Escape" && !exitModalConfirmBtn.disabled) exitModalCancelBtn.click();
      if (event.key === "Tab") {
        event.preventDefault();
        (document.activeElement === exitModalConfirmBtn ? exitModalCancelBtn : exitModalConfirmBtn).focus();
      }
    });
    try {
      history.pushState({ interview: true }, "");
      window.addEventListener("popstate", () => triggerSaveAndExit("dashboard.html"));
    } catch (_) {}

    // Bug log: the mic failed silently in some browsers. Explain each failure.
    const MIC_ERRORS = {
      "not-allowed": "Microphone access is blocked. Allow the microphone for this site in your browser settings, or type your answer.",
      "service-not-allowed": "This browser does not allow speech-to-text here. Try Chrome or Edge, or type your answer.",
      "audio-capture": "No working microphone was found. Plug one in or choose another microphone next to the record button.",
      "network": "Speech-to-text needs an internet connection (Chrome/Edge send audio to their speech service). Please type your answer.",
      "language-not-supported": "Speech-to-text does not support English in this browser. Please type your answer."
    };

    function showMicNotice(message) {
      if (window.YourinErrors && typeof window.YourinErrors.showToast === "function") {
        window.YourinErrors.showToast(message, { type: "warning" });
        return;
      }
      showAnswerError(message);
    }

    function startRecording() {
      if (!window.Voice?.sttSupported()) {
        showMicNotice("Voice input works in Chrome or Edge. In this browser, please type your answer.");
        return;
      }
      const recordingStep = currentStep;
      const recordingFollowId = currentFollowId;
      isRecording = true;
      if (window.Voice && typeof window.Voice.stopSpeaking === "function") {
        window.Voice.stopSpeaking();
      }
      if (robotStage) {
        if (mimeTimer) clearTimeout(mimeTimer);
        if (typingGazeTimer) clearTimeout(typingGazeTimer);
        robotStage.classList.remove("is-miming", "is-loading-tts", "is-idle", "is-watching", "is-typing");
        robotStage.classList.add("is-listening");
        setRobotGaze(0, 3.5);
      }
      if (micToggleBtn) micToggleBtn.classList.add("is-recording");
      if (micLabel) micLabel.textContent = "Recording... (Click to stop)";
      if (micSub) micSub.textContent = "Listening to your voice...";
      if (voiceWaveform) voiceWaveform.classList.add("is-active");

      if (window.Voice && typeof window.Voice.startListening === "function" && window.Voice.sttSupported()) {
        const started = window.Voice.startListening({
          getText: () => (answerInput ? answerInput.value : ""),
          onText: (text) => {
            if (!answerInput || !isRecording || currentStep !== recordingStep || currentFollowId !== recordingFollowId) return;
            answerInput.value = text;
            storeComposer();
            updateCharCount();
          },
          onError: (err) => {
            // Keep the mic active on transient network errors; only stop on fatal errors.
            if (err !== "network" && isRecording) stopRecording();
            if (err !== "aborted") {
              showMicNotice(MIC_ERRORS[err] || "Speech-to-text stopped unexpectedly. Please try again or type your answer.");
            }
          },
          onEnd: () => {
            if (isRecording) stopRecording();
          }
        });
        if (started) return;
      }

      stopRecording();
      showMicNotice("Could not start speech recognition. Please try again or type your answer.");
    }

    function stopRecording() {
      isRecording = false;
      if (window.Voice && typeof window.Voice.stopListening === "function") {
        window.Voice.stopListening();
      }
      if (robotStage) {
        robotStage.classList.remove("is-listening");
        resetRobotGaze();
        robotStage.classList.add("is-idle");
      }
      if (micToggleBtn) micToggleBtn.classList.remove("is-recording");
      if (micLabel) micLabel.textContent = "Record Answer with Microphone";
      if (micSub) micSub.textContent = "Click to start speech-to-text";
      if (voiceWaveform) voiceWaveform.classList.remove("is-active");
    }

    if (micToggleBtn) {
      micToggleBtn.addEventListener("click", () => {
        setMicMenuOpen(false);
        if (isRecording) {
          stopRecording();
        } else {
          startRecording();
        }
      });
    }

    // Split microphone control: the main button records; the corner trigger
    // opens the same device list without starting or stopping the recording.
    const micSplit = $("#mic-split");
    const micMenuTrigger = $("#mic-menu-trigger");
    const micMenu = $("#mic-menu");
    let micMenuOpen = false;
    let micMenuRequest = 0;

    function positionMicMenu() {
      if (!micMenu || !micMenuTrigger || micMenu.hidden) return;
      micMenu.classList.remove("is-below");
      const rect = micMenuTrigger.getBoundingClientRect();
      const menuHeight = micMenu.offsetHeight + 12;
      const spaceAbove = rect.top;
      const spaceBelow = window.innerHeight - rect.bottom;
      if (spaceAbove < menuHeight && spaceBelow > spaceAbove) {
        micMenu.classList.add("is-below");
      }
    }

    function setMicMenuOpen(open) {
      if (!micMenu || !micMenuTrigger) return;
      micMenuOpen = Boolean(open);
      micMenu.hidden = !micMenuOpen;
      micMenuTrigger.setAttribute("aria-expanded", micMenuOpen ? "true" : "false");
      if (!micMenuOpen) return;
      positionMicMenu();
      refreshMicMenu(false);
    }

    async function refreshMicMenu(askPermission) {
      const voice = window.Voice;
      if (!micMenu || !micMenuTrigger) return;
      if (!voice?.sttSupported?.() || !voice?.micPickerSupported?.()) {
        micMenuTrigger.hidden = true;
        micSplit?.classList.remove("has-mic-menu");
        setMicMenuOpen(false);
        return;
      }

      micSplit?.classList.add("has-mic-menu");
      micMenuTrigger.hidden = false;
      const request = ++micMenuRequest;
      let mics = [];
      try {
        mics = await voice.listMicrophones({ askPermission });
      } catch (_) {
        mics = [];
      }
      if (request !== micMenuRequest) return;

      const saved = voice.getMicrophone();
      const hasSaved = mics.some(mic => mic.id === saved);
      const devices = [{ id: "", label: "Default microphone" }, ...mics];
      const items = devices.map(device => {
        const item = document.createElement("button");
        item.type = "button";
        item.className = "mic-menu-item";
        item.setAttribute("role", "menuitemradio");
        const active = device.id ? device.id === saved : (!saved || !hasSaved);
        item.setAttribute("aria-checked", active ? "true" : "false");

        const check = document.createElement("span");
        check.className = "mic-menu-check";
        check.setAttribute("aria-hidden", "true");
        check.textContent = "✓";

        const label = document.createElement("span");
        label.className = "mic-menu-label";
        label.textContent = device.label || "Microphone";
        item.append(check, label);

        item.addEventListener("click", () => {
          voice.setMicrophone?.(device.id);
          if (isRecording) {   // switch device on the next recording
            stopRecording();
          }
          setMicMenuOpen(false);
          refreshMicMenu(false);
        });
        return item;
      });

      if (!mics.some(mic => mic.label)) {
        const ask = document.createElement("button");
        ask.type = "button";
        ask.className = "mic-menu-item mic-menu-ask";
        ask.setAttribute("role", "menuitem");
        ask.textContent = "Show my microphones…";
        ask.addEventListener("click", () => refreshMicMenu(true));
        items.push(ask);
      }

      micMenu.replaceChildren(...items);
      if (micMenuOpen) positionMicMenu();
    }

    if (micMenuTrigger) {
      micMenuTrigger.addEventListener("click", event => {
        event.stopPropagation();
        setMicMenuOpen(!micMenuOpen);
      });
    }
    if (micMenu) {
      micMenu.addEventListener("click", event => event.stopPropagation());
      navigator.mediaDevices?.addEventListener?.("devicechange", () => refreshMicMenu(false));
      refreshMicMenu(false);
    }
    document.addEventListener("click", event => {
      if (!micMenuOpen) return;
      if (micSplit && micSplit.contains(event.target)) return;
      setMicMenuOpen(false);
    });
    document.addEventListener("keydown", event => {
      if (event.key !== "Escape" || !micMenuOpen) return;
      setMicMenuOpen(false);
      micMenuTrigger?.focus();
    });
    window.addEventListener("resize", positionMicMenu);
    window.addEventListener("scroll", () => {
      if (micMenuOpen) positionMicMenu();
    }, { passive: true });

    $$("[data-save-answer]").forEach(link => link.addEventListener("click", () => {
      storeComposer();
      if (isServerInterview()) saveProgressToServer(currentStep, "in_progress", true).catch(() => {});
    }));
    window.addEventListener("pagehide", () => {
      pollStopped = true;
      if (gradingPoll) window.clearTimeout(gradingPoll);
      clearDecisionTimer();
      // Drafts are persisted in the current tab on each input. A browser close
      // cannot reliably complete HTTP writes or stand in for Save and leave.
    }, { once: true });

    let initialFollowId = null;
    try {
      const cursor = JSON.parse(sessionStorage.getItem(cursorKey));
      if (cursor?.index === currentStep && (interview.followUps || []).some(f => f.request_id === cursor.followId && ["ready", "answered"].includes(f.status))) initialFollowId = cursor.followId;
    } catch (_) {}
    if (pendingFollow?.status === "ready") initialFollowId = pendingFollow.request_id;
    renderStep(currentStep, initialFollowId);
    if (pendingFollow) advanceAfterDecision();
    updateAnswerStatusUI();
    if ((interview.followUps || []).some(f => f.status === "generating")) startGradingPoll();
    if (isServerInterview() && Array.isArray(interview.answerStatuses) && interview.answerStatuses.some(status => status === "pending")) {
      startGradingPoll();
    }
  }

  if (page === "interview-interrupt") {
    const interview = activeInterview();
    if (interview) $("#saved-name").textContent = interview.name;
    $(".site-header").inert = true;
    $(".site-footer").inert = true;
    const home = $(".saved-dialog a");
    home.focus();
    // The source uses a dedicated frame for this dialog.
    $(".saved-dialog").addEventListener("keydown", event => {
      if (event.key === "Tab") { event.preventDefault(); home.focus(); }
    });
  }

  if (page === "done-interview") {
    let requestedDoneId = null;
    try {
      requestedDoneId = new URLSearchParams(window.location.search).get("id");
    } catch (_) {}
    let initialInterview = requestedDoneId
      ? account.interviews.find(item => item.id === requestedDoneId)
      : activeInterview();
    const lookupId = requestedDoneId || initialInterview?.id || account.activeId;

    // Both retakes and continued (previously interrupted) interviews already have
    // a saved name, so do not ask the candidate to name them again.
    const isRetake = item => Boolean(item && item.rootInterviewId && item.rootInterviewId !== item.id);
    const isResumed = item => Boolean(item && (item.wasInterrupted || item.status === "interrupted"));
    const shouldSkipNaming = item => isRetake(item) || isResumed(item);
    const nameField = $("#interview-name")?.closest(".field");
    const submitBtn = $("#done-form button[type='submit']");

    function applyNamingUi(item) {
      if (!nameField) return;
      let note = nameField.nextElementSibling;
      if (note && !note.classList.contains("retake-name-note")) note = null;
      if (shouldSkipNaming(item)) {
        nameField.hidden = true;
        if (!note) {
          note = document.createElement("p");
          note.className = "retake-name-note";
          nameField.after(note);
        }
        note.textContent = isRetake(item)
          ? `Saved as "${item.name}". No new name needed for a retake.`
          : `Saved as "${item.name}". No new name needed when continuing.`;
      } else {
        nameField.hidden = false;
        if (note) note.remove();
      }
      if (submitBtn) submitBtn.disabled = false;
    }

    if (initialInterview) {
      applyNamingUi(initialInterview);
    }

    if (lookupId && (!initialInterview || initialInterview.server === true)) {
      try {
        const fetched = await api.request(`/api/interviews/${encodeURIComponent(lookupId)}`, {
          loading: false,
          notify: false
        });
        if (fetched.ok && fetched.data && fetched.data.id) {
          initialInterview = serverInterviewFromView(fetched.data, initialInterview || null);
          const idx = account.interviews.findIndex(item => item.id === initialInterview.id);
          if (idx >= 0) account.interviews[idx] = initialInterview;
          else account.interviews.unshift(initialInterview);
          account.activeId = initialInterview.id;
          save();
        }
      } catch (_) { /* fall back to local cache */ }
    } else if (initialInterview && account.activeId !== initialInterview.id) {
      account.activeId = initialInterview.id;
      save();
    }

    applyNamingUi(initialInterview);
    $("#done-form").addEventListener("submit", async event => {
      event.preventDefault();
      let interview = requestedDoneId
        ? account.interviews.find(item => item.id === requestedDoneId)
        : activeInterview();
      if (!interview && lookupId) {
        try {
          const recovered = await api.request(`/api/interviews/${encodeURIComponent(lookupId)}`, {
            loading: false,
            notify: false
          });
          if (recovered.ok && recovered.data) {
            interview = serverInterviewFromView(recovered.data, null);
            account.interviews.unshift(interview);
            account.activeId = interview.id;
            save();
          }
        } catch (_) { /* handled below */ }
      }
      if (!interview || interview.server !== true || !interview.id) {
        window.YourinErrors?.showToast?.(
          "No active server interview found to finalize. Please open it from Your Interview.",
          { type: "error" }
        );
        return;
      }

      const skipNaming = shouldSkipNaming(interview);
      const name = skipNaming ? "" : $("#interview-name").value.trim();
      const requestedName = normalizeInterviewName(name || interview.name || "New Interview");
      const duplicateName = account.interviews.some(item =>
        item && item.id !== interview.id
        && normalizeInterviewName(item.name).toLowerCase() === requestedName.toLowerCase()
      );
      if (!skipNaming && duplicateName) {
        window.YourinErrors?.showToast?.(
          "An interview with this name already exists. Please choose a different name.",
          { type: "error" }
        );
        $("#interview-name")?.focus();
        return;
      }
      // Resumed and retake sessions keep their saved name, but finalization
      // must never create a second dashboard entry with the same title.
      const targetName = skipNaming && duplicateName
        ? uniqueInterviewName(requestedName, interview.id)
        : requestedName;
      const loading = window.YourinUI?.loading?.show ? window.YourinUI.loading.show({
        title: "Finalizing your interview",
        eyebrow: "Please wait",
        detail: "Checking your answers and building your personalized report.",
        steps: [
          "Checking all answers are graded...",
          "Analyzing your answers and JD alignment...",
          "Gathering salary range, job links, and study materials...",
          "Preparing your report..."
        ],
        coldStartAfter: null
      }) : null;

      try {
        // Wait for grading to finish before finalizing, keeping revision synced.
        let attempts = 0;
        let latestView = null;
        while (attempts < 60) {
          const viewResult = await api.request(`/api/interviews/${encodeURIComponent(interview.id)}`, {
            loading: false,
            notify: false
          });
          if (viewResult.ok && viewResult.data) {
            latestView = viewResult.data;
            if (Number.isInteger(latestView.revision)) {
              interview.revision = latestView.revision;
            }
            if (typeof latestView.status === "string") {
              interview.status = latestView.status;
              interview.finished = latestView.status === "finalized";
            }
            if (latestView.status === "finalized") {
              const serverName = String(latestView.name || "").trim().toLowerCase();
              if (!name || serverName === targetName.trim().toLowerCase()) {
                interview.name = typeof latestView.name === "string" ? latestView.name : interview.name;
                interview.report = latestView.report || interview.report || null;
                save();
                go(`report.html?id=${encodeURIComponent(interview.id)}`);
                return;
              }
              break;
            }
            const statuses = Array.isArray(latestView.answers)
              ? latestView.answers.map(answer => answer.grading_status)
              : [];
            const pendingCount = statuses.filter(status => status === "pending").length;
            if (pendingCount === 0) break;
          }
          await new Promise(resolve => setTimeout(resolve, 2000));
          attempts += 1;
        }

        let finalizeResult = await api.request(`/api/interviews/${encodeURIComponent(interview.id)}/finalize`, {
          method: "POST",
          body: JSON.stringify({
            revision: interview.revision,
            name: targetName
          }),
          loading: false
        });
        if (finalizeResult.status === 409 && finalizeResult.data?.error?.code !== "duplicate_name" && finalizeResult.data?.error?.code !== "already_finalized") {
          const refreshed = await api.request(`/api/interviews/${encodeURIComponent(interview.id)}`, {
            loading: false,
            notify: false
          });
          if (refreshed.ok && refreshed.data && Number.isInteger(refreshed.data.revision)) {
            interview.revision = refreshed.data.revision;
            if (refreshed.data.status === "finalized" && (!name || String(refreshed.data.name || "").trim().toLowerCase() === targetName.trim().toLowerCase())) {
              finalizeResult = refreshed;
            } else {
              finalizeResult = await api.request(`/api/interviews/${encodeURIComponent(interview.id)}/finalize`, {
                method: "POST",
                body: JSON.stringify({
                  revision: interview.revision,
                  name: targetName
                }),
                loading: false
              });
            }
          }
        }
        if (!finalizeResult.ok || !finalizeResult.data) {
          if (window.YourinErrors && typeof window.YourinErrors.handleStatus === "function") {
            window.YourinErrors.handleStatus(finalizeResult.status, finalizeResult.data);
          } else {
            window.YourinErrors?.showToast?.("Unable to finalize the interview. Please try again.", { type: "error" });
          }
          return;
        }

        const view = finalizeResult.data;
        interview.name = typeof view.name === "string" ? view.name : interview.name;
        interview.finished = view.status === "finalized";
        interview.status = view.status;
        interview.revision = Number.isInteger(view.revision) ? view.revision : interview.revision;
        interview.report = view.report || interview.report || null;
        if (Array.isArray(view.answers)) {
          interview.answers = view.answers.map(answer => (typeof answer.text === "string" ? answer.text : ""));
          interview.answerStatuses = view.answers.map(answer => (typeof answer.grading_status === "string" ? answer.grading_status : "unanswered"));
          interview.answerGrades = view.answers.map(answer => answer.grade || null);
          interview.answerErrors = view.answers.map(answer => answer.error_code || null);
          interview.submittedTexts = interview.answers.slice();
        }
        if (Array.isArray(view.questions)) {
          interview.questions = view.questions.map(question => (typeof question === "string" ? question : (question && typeof question.text === "string" ? question.text : "")));
          interview.questionDetails = view.questions;
        }
        save();
      } catch (err) {
        console.error("Finalize failed:", err);
        window.YourinErrors?.showToast?.("Unable to finalize the interview. Please try again.", { type: "error" });
        return;
      } finally {
        if (loading) loading.hide();
      }

      go(`report.html?id=${encodeURIComponent(interview.id)}`);
    });
  }

  function starredStorageKey() {
    return `yourin:starred-questions:${USER_ID || "guest"}`;
  }
  function migrateLegacyStarredQuestions() {
    try {
      const nextKey = starredStorageKey();
      if (window.localStorage.getItem(nextKey) !== null) return;
      const legacyUser = (account && account.username) ? account.username : "guest";
      const legacyKey = `yourin:starred-questions:${legacyUser}`;
      if (legacyKey === nextKey) return;
      const raw = window.localStorage.getItem(legacyKey);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed) && parsed.length > 0) {
        window.localStorage.setItem(nextKey, JSON.stringify(parsed));
      }
      window.localStorage.removeItem(legacyKey);
    } catch (_) {}
  }
  migrateLegacyStarredQuestions();
  function getStarredQuestions() {
    try {
      const raw = window.localStorage.getItem(starredStorageKey());
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (_) { return []; }
  }
  function saveStarredQuestions(items) {
    try {
      window.localStorage.setItem(starredStorageKey(), JSON.stringify(items));
    } catch (_) {}
  }
  function makeStarId(interviewId, questionIndex) {
    return `${interviewId || "session"}:${questionIndex}`;
  }
  function isQuestionStarred(interviewId, questionIndex) {
    const id = makeStarId(interviewId, questionIndex);
    return getStarredQuestions().some(item => item && item.id === id);
  }
  function toggleStarredQuestion(entry) {
    const items = getStarredQuestions();
    const idx = items.findIndex(item => item && item.id === entry.id);
    if (idx >= 0) {
      items.splice(idx, 1);
      saveStarredQuestions(items);
      return false;
    }
    items.unshift(entry);
    saveStarredQuestions(items);
    return true;
  }
  function getStarredForInterview(interviewId) {
    if (!interviewId) return [];
    return getStarredQuestions().filter(item => item && item.interviewId === interviewId);
  }
  function getStarredIndicesForInterview(interview) {
    if (!interview?.id) return [];
    const total = Array.isArray(interview.questions) ? interview.questions.length : 0;
    const indices = getStarredForInterview(interview.id)
      .map(item => item.questionIndex)
      .filter(idx => Number.isInteger(idx) && idx >= 0 && (total === 0 || idx < total));
    return [...new Set(indices)].sort((a, b) => a - b);
  }
  function syncStarredFromReport(interview, report) {
    if (!interview?.id) return;
    const items = getStarredQuestions();
    let changed = false;
    const reportItems = Array.isArray(report?.items) ? report.items : [];
    const rootId = interview.rootInterviewId || interview.id;
    items.forEach(entry => {
      if (!entry || entry.interviewId !== interview.id) return;
      const idx = entry.questionIndex;
      const reportItem = reportItems.find(r => r && r.question_index === idx) || reportItems[idx] || null;
      const qObj = Array.isArray(interview.questions) ? interview.questions[idx] : null;
      const qText = typeof qObj === "string" ? qObj : (qObj?.text || entry.question || "");
      const ansText = (Array.isArray(interview.answers) && interview.answers[idx])
        ? interview.answers[idx]
        : (entry.answer || "No answer provided.");
      const fbText = reportItem && typeof reportItem.feedback === "string"
        ? reportItem.feedback
        : (interview.finished ? "No feedback was returned for this answer." : "This answer has not been graded yet.");
      const nextLabel = reportItem && typeof reportItem.label === "string" ? reportItem.label : "";
      const nextTip = reportItem?.improvement_tip || "";
      const nextName = interview.name || entry.interviewName || "Interview";
      if (
        entry.rootInterviewId !== rootId ||
        entry.interviewName !== nextName ||
        entry.question !== qText ||
        entry.answer !== ansText ||
        entry.feedback !== fbText ||
        entry.label !== nextLabel ||
        entry.improvementTip !== nextTip
      ) {
        entry.rootInterviewId = rootId;
        entry.interviewName = nextName;
        entry.question = qText;
        entry.answer = ansText;
        entry.feedback = fbText;
        entry.label = nextLabel;
        entry.improvementTip = nextTip;
        changed = true;
      }
    });
    if (changed) saveStarredQuestions(items);
  }
  function syncStarredRename(targetInterview, savedName) {
    if (!targetInterview?.id || !savedName) return;
    const items = getStarredQuestions();
    let changed = false;
    const childNames = new Map();
    account.interviews.forEach(item => {
      if (item && item.rootInterviewId === targetInterview.id && item.id !== targetInterview.id) {
        childNames.set(item.id, `${savedName.slice(0, 150)} (Attempt ${item.attemptNumber || 1})`);
      }
    });
    items.forEach(entry => {
      if (!entry) return;
      if (entry.interviewId === targetInterview.id && entry.interviewName !== savedName) {
        entry.interviewName = savedName;
        changed = true;
      } else if (childNames.has(entry.interviewId)) {
        const nextChildName = childNames.get(entry.interviewId);
        if (entry.interviewName !== nextChildName) {
          entry.interviewName = nextChildName;
          changed = true;
        }
      }
    });
    if (changed) saveStarredQuestions(items);
  }
  function cleanupStarredOnDelete(deletedInterview, remainingInterviews) {
    if (!deletedInterview?.id) return;
    const groupKey = deletedInterview.rootInterviewId || deletedInterview.id;
    const hasRemainingInGroup = Array.isArray(remainingInterviews) && remainingInterviews.some(item =>
      item && item.sample !== true && (item.rootInterviewId || item.id) === groupKey
    );
    if (hasRemainingInGroup) return;
    const items = getStarredQuestions();
    const kept = items.filter(entry => {
      if (!entry) return false;
      const entryGroup = entry.rootInterviewId || entry.interviewId;
      return entryGroup !== groupKey && entry.interviewId !== deletedInterview.id;
    });
    if (kept.length !== items.length) saveStarredQuestions(kept);
  }

  let retakeChoiceModalEl = null;
  let retakeChoiceReturnFocus = null;
  function closeRetakeChoiceModal() {
    if (!retakeChoiceModalEl || retakeChoiceModalEl.classList.contains("is-hidden")) return;
    retakeChoiceModalEl.classList.add("is-hidden");
    document.body.classList.remove("modal-open");
    retakeChoiceReturnFocus?.focus?.();
    retakeChoiceReturnFocus = null;
  }
  function ensureRetakeChoiceModal() {
    if (retakeChoiceModalEl) return retakeChoiceModalEl;
    const backdrop = document.createElement("div");
    backdrop.className = "retake-modal-backdrop is-hidden";
    backdrop.id = "retake-choice-modal";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");
    backdrop.setAttribute("aria-labelledby", "retake-choice-title");
    backdrop.innerHTML = `
      <div class="retake-modal retake-choice-modal">
        <div class="retake-modal-head">
          <div>
            <span class="retake-modal-eyebrow">New Attempt</span>
            <h2 id="retake-choice-title">Choose Retake Mode</h2>
          </div>
          <button type="button" class="retake-modal-close" id="retake-choice-close" aria-label="Close modal">&times;</button>
        </div>
        <div class="retake-modal-body">
          <p class="retake-choice-session" id="retake-choice-session"></p>
          <div class="retake-choice-options">
            <button type="button" class="retake-choice-card" id="retake-choice-full">
              <span class="retake-choice-title">Retake full interview</span>
              <span class="retake-choice-desc" id="retake-choice-full-desc"></span>
            </button>
            <button type="button" class="retake-choice-card retake-choice-card--starred" id="retake-choice-starred">
              <span class="retake-choice-title" id="retake-choice-starred-title"></span>
              <span class="retake-choice-desc" id="retake-choice-starred-desc"></span>
            </button>
          </div>
          <div class="retake-modal-actions">
            <button type="button" class="btn btn-secondary" id="retake-choice-cancel">Cancel</button>
          </div>
        </div>
      </div>`;
    document.body.append(backdrop);
    backdrop.querySelector("#retake-choice-close")?.addEventListener("click", closeRetakeChoiceModal);
    backdrop.querySelector("#retake-choice-cancel")?.addEventListener("click", closeRetakeChoiceModal);
    backdrop.addEventListener("click", event => {
      if (event.target === backdrop) closeRetakeChoiceModal();
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && !backdrop.classList.contains("is-hidden")) {
        closeRetakeChoiceModal();
      }
    });
    retakeChoiceModalEl = backdrop;
    return backdrop;
  }
  function openRetakeChoiceModal(interview, triggerButton = null) {
    if (!interview?.server || !interview?.finished) return;
    const modal = ensureRetakeChoiceModal();
    retakeChoiceReturnFocus = triggerButton || document.activeElement;
    const sessionEl = modal.querySelector("#retake-choice-session");
    const fullBtn = modal.querySelector("#retake-choice-full");
    const fullDesc = modal.querySelector("#retake-choice-full-desc");
    const starredBtn = modal.querySelector("#retake-choice-starred");
    const starredTitle = modal.querySelector("#retake-choice-starred-title");
    const starredDesc = modal.querySelector("#retake-choice-starred-desc");

    const totalCount = Array.isArray(interview.questions) ? interview.questions.length : 0;
    const starredIndices = getStarredIndicesForInterview(interview);
    const starredCount = starredIndices.length;

    if (sessionEl) sessionEl.textContent = interview.name || "Interview";
    if (fullDesc) {
      fullDesc.textContent = totalCount > 0
        ? `Start a new attempt with all ${totalCount} question${totalCount === 1 ? "" : "s"} and AI grading.`
        : "Start a new attempt with all questions from this interview.";
    }
    if (starredTitle) starredTitle.textContent = `★ Retake starred questions (${starredCount})`;
    if (starredDesc) {
      starredDesc.textContent = starredCount > 0
        ? `Practice only the ${starredCount} starred question${starredCount === 1 ? "" : "s"} from this attempt with AI grading.`
        : "Star at least one question in this attempt's report or during the interview first.";
    }
    if (starredBtn) starredBtn.disabled = starredCount === 0;
    if (fullBtn) {
      fullBtn.disabled = false;
      fullBtn.onclick = () => {
        closeRetakeChoiceModal();
        startRetake(interview, triggerButton, null);
      };
    }
    if (starredBtn) {
      starredBtn.onclick = () => {
        if (!starredIndices.length) return;
        closeRetakeChoiceModal();
        startRetake(interview, triggerButton, starredIndices);
      };
    }
    modal.classList.remove("is-hidden");
    document.body.classList.add("modal-open");
    fullBtn?.focus();
  }

  if (page === "storage") {
    const listContainer = $("#interview-list");
    const emptyContainer = $("#storage-empty");
    const noResultsContainer = $("#storage-no-results");
    const clearFiltersBtn = $("#storage-clear-filters");
    const searchInput = $("#interview-search");
    const filterPills = $$(".filter-pill[data-status-filter]");
    const gridHead = $(".storage-grid-head");
    let searchTerm = "";
    let statusFilter = "all";
    // Demo entries never count as cached data: if only those exist, treat the
    // page as empty so the loading overlay and error feedback stay visible.
    const hasCached = Array.isArray(account.interviews) &&
      account.interviews.some(item => item && item.sample !== true);
    let renderedHistorySignature = null;
    function historySignature(interviews) {
      return JSON.stringify(interviews.map(item => [item.id, item.updatedAt, item.revision,
        item.status, item.finished, item.name, item.date, item.attemptNumber,
        item.rootInterviewId, item.parentInterviewId, item.totalQuestions, item.progress,
        item.answers.map(text => Boolean(text?.trim()))]));
    }

    async function syncInterviewsFromServer() {
      try {
        const listResult = await api.request("/api/interviews", {
          loading: hasCached ? false : {
            title: "Loading your interviews",
            detail: "Fetching your saved sessions from the server.",
            coldStartAfter: 5000
          },
          notify: !hasCached
        });
        if (listResult.ok && Array.isArray(listResult.data)) {
          const previousById = new Map((account.interviews || []).map(item => [item.id, item]));
          const nextInterviews = listResult.data.map(view =>
            serverInterviewFromView(view, previousById.get(view.id) || null)
          );
          if (historySignature(nextInterviews) !== historySignature(account.interviews)) {
            account.interviews = nextInterviews;
            save();
            if (!listContainer.querySelector(".session-rename-editor")) {
              renderInterviews();
            }
          }
        } else if (hasCached && listResult.status !== 401) {
          window.YourinErrors?.showBanner?.(
            "Unable to refresh your full interview list from the server. Some attempts may be missing.",
            { type: "warning", actionLabel: "Retry", onAction: () => syncInterviewsFromServer() }
          );
        }
      } catch (_) {
        if (hasCached) {
          window.YourinErrors?.showBanner?.(
            "Unable to refresh your full interview list from the server. Some attempts may be missing.",
            { type: "warning", actionLabel: "Retry", onAction: () => syncInterviewsFromServer() }
          );
        }
      }
    }

    function setFilterButtons() {
      filterPills.forEach(pill => {
        const active = pill.dataset.statusFilter === statusFilter;
        pill.classList.toggle("is-active", active);
        pill.setAttribute("aria-pressed", String(active));
      });
    }

    function renderInterviews(force = false) {
      listContainer.classList.remove("is-hidden");
      const signature = `${statusFilter}::${searchTerm}::${historySignature(account.interviews)}`;
      if (!force && signature === renderedHistorySignature) return;
      renderedHistorySignature = signature;
      const openGroups = new Map([...listContainer.querySelectorAll("details[data-group-id]")]
        .map(group => [group.dataset.groupId, group.open]));
      listContainer.replaceChildren();
      const all = Array.isArray(account.interviews)
        ? account.interviews.filter(item => item && item.sample !== true)
        : [];
      const allGroups = new Map();
      for (const item of all) {
        const groupKey = item.rootInterviewId || item.id;
        if (!allGroups.has(groupKey)) allGroups.set(groupKey, []);
        allGroups.get(groupKey).push(item);
      }
      const term = searchTerm.trim().toLowerCase();
      const visible = all.filter(item => {
        const key = item.rootInterviewId || item.id;
        const groupAttempts = allGroups.get(key) || [];
        const root = groupAttempts.find(x => x.id === key) || groupAttempts[groupAttempts.length - 1];
        const attemptLabel = `attempt ${item.attemptNumber || 1}`;
        const matchesSearch = !term ||
          (typeof item.name === "string" && item.name.toLowerCase().includes(term)) ||
          (typeof root?.name === "string" && root.name.toLowerCase().includes(term)) ||
          (groupAttempts.length > 1 && attemptLabel.includes(term));
        const matchesStatus = statusFilter === "all" ||
          (statusFilter === "finished" ? item.finished === true : item.finished !== true);
        return matchesSearch && matchesStatus;
      });

      const noInterviews = all.length === 0;
      const noMatches = !noInterviews && visible.length === 0;
      if (gridHead) gridHead.classList.toggle("is-hidden", noInterviews);
      if (emptyContainer) emptyContainer.classList.toggle("is-hidden", noInterviews === false);
      if (noResultsContainer) noResultsContainer.classList.toggle("is-hidden", noMatches === false);

      const groups = new Map();
      for (const item of visible) {
        const key = item.rootInterviewId || item.id;
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(item);
      }
      const displayedItems = visible;
      function createRenameButton(label, onClick) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn-session-rename";
        btn.title = "Edit interview name";
        btn.setAttribute("aria-label", `Edit name for ${label}`);
        btn.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"></path><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"></path></svg>`;
        btn.addEventListener("click", event => {
          event.preventDefault();
          event.stopPropagation();
          onClick();
        });
        return btn;
      }

      function attachInlineRename(host, targetInterview, trailingNodes = []) {
        host.replaceChildren();
        const editor = document.createElement("div");
        editor.className = "session-rename-editor";
        editor.addEventListener("click", event => {
          event.preventDefault();
          event.stopPropagation();
        });

        const input = document.createElement("input");
        input.type = "text";
        input.className = "session-rename-input";
        input.value = targetInterview.name;
        input.maxLength = 80;
        input.setAttribute("aria-label", "Interview name");

        const saveBtn = document.createElement("button");
        saveBtn.type = "button";
        saveBtn.className = "btn-rename-confirm";
        saveBtn.title = "Save name";
        saveBtn.setAttribute("aria-label", "Save interview name");
        saveBtn.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"></polyline></svg>`;

        let closed = false;
        function applyNameToState(nameValue) {
          targetInterview.name = nameValue;
          account.interviews.forEach(item => {
            if (item && item.rootInterviewId === targetInterview.id && item.id !== targetInterview.id) {
              item.name = `${nameValue.slice(0, 150)} (Attempt ${item.attemptNumber || 1})`;
            }
          });
          syncStarredRename(targetInterview, nameValue);
        }

        async function commitRename() {
          if (closed) return;
          closed = true;
          const previousName = String(targetInterview.name || "");
          const newName = input.value.trim();
          if (!newName || newName === previousName.trim()) {
            renderInterviews(true);
            return;
          }
          // Apply optimistically so the UI updates immediately without waiting for network round-trips.
          applyNameToState(newName);
          save();
          renderInterviews(true);
          if (targetInterview.server === true && targetInterview.id) {
            const result = await api.request(`/api/interviews/${encodeURIComponent(targetInterview.id)}`, {
              method: "PATCH",
              body: JSON.stringify({ name: newName }),
              loading: false
            });
            if (!result.ok || !result.data) {
              applyNameToState(previousName);
              save();
              renderInterviews(true);
              if (!window.YourinErrors?.handleStatus) {
                window.YourinErrors?.showToast?.("Unable to rename this interview.", { type: "error" });
              }
              return;
            }
            const savedName = typeof result.data.name === "string" && result.data.name.trim()
              ? result.data.name.trim()
              : newName;
            if (savedName !== newName) {
              applyNameToState(savedName);
            }
            if (Number.isInteger(result.data.revision)) {
              targetInterview.revision = result.data.revision;
            }
            save();
            renderInterviews(true);
          }
        }

        function cancelRename() {
          if (closed) return;
          closed = true;
          renderInterviews(true);
        }

        saveBtn.addEventListener("mousedown", e => e.preventDefault());
        saveBtn.addEventListener("click", commitRename);

        input.addEventListener("keydown", e => {
          if (e.key === " ") {
            e.stopPropagation();
          } else if (e.key === "Enter") {
            e.preventDefault();
            e.stopPropagation();
            commitRename();
          } else if (e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
            cancelRename();
          }
        });

        input.addEventListener("blur", cancelRename);

        editor.append(input, saveBtn);
        host.append(editor, ...trailingNodes);
        input.focus();
        input.select();
      }

      const isFiltering = statusFilter !== "all" || term.length > 0;
      const groupContainers = new Map();
      for (const [key, attempts] of groups) {
        const allGroupAttempts = allGroups.get(key) || attempts;
        const isGroup = allGroupAttempts.length > 1;
        const container = document.createElement(isGroup ? "details" : "div");
        container.className = "interview-attempt-group";
        container.dataset.groupId = key;
        if (isGroup) {
          const summary = document.createElement("summary");
          const root = allGroupAttempts.find(x => x.id === key) || allGroupAttempts[allGroupAttempts.length - 1];
          const groupName = document.createElement("span");
          groupName.className = "attempt-group-name";
          groupName.textContent = root.name;
          const count = document.createElement("span");
          count.className = "attempt-count-badge";
          count.textContent = attempts.length === allGroupAttempts.length
            ? `${allGroupAttempts.length} attempts`
            : `${attempts.length} / ${allGroupAttempts.length} attempts`;
          const chevron = document.createElement("span");
          chevron.className = "attempt-chevron";
          chevron.setAttribute("aria-hidden", "true");
          chevron.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"></polyline></svg>';
          const groupEditBtn = createRenameButton(root.name, () => {
            attachInlineRename(summary, root, [count, chevron]);
          });
          summary.append(groupName, groupEditBtn, count, chevron);
          container.append(summary);
          container.open = openGroups.has(key)
            ? openGroups.get(key)
            : (isFiltering || allGroupAttempts.some(x => x.id === account.activeId));
        }
        groupContainers.set(key, container);
        listContainer.append(container);
      }
      displayedItems.sort((a, b) => (b.attemptNumber || 1) - (a.attemptNumber || 1)).forEach(interview => {
        const index = account.interviews.findIndex(x => x.id === interview.id);
        const key = interview.rootInterviewId || interview.id;
        const isNested = (allGroups.get(key)?.length || 0) > 1;
        const row = document.createElement("div");
        row.className = "storage-row-card";
        if (isNested) row.classList.add("is-nested");

        // Col 1: Name (inline editable for single interviews; grouped interviews rename at the group header)
        const colName = document.createElement("div");
        colName.className = "col-name-wrap";

        const title = document.createElement("span");
        title.className = "session-title" + (isNested ? " attempt-label attempt-title" : "");
        title.textContent = isNested ? `Attempt ${interview.attemptNumber || 1}` : interview.name;
        if (isNested) title.title = interview.name;

        if (!isNested) {
          const editBtn = createRenameButton(interview.name, () => {
            attachInlineRename(colName, interview);
          });
          title.title = "Click to rename";
          title.addEventListener("click", () => attachInlineRename(colName, interview));
          colName.append(title, editBtn);
        } else {
          colName.append(title);
        }

        // Col 2: Date
        const colDate = document.createElement("div");
        colDate.className = "col-date-text";
        colDate.textContent = interview.date;

        // Col 3: Progress (answered questions / total questions)
        const rawTotal = Math.max(
          Number.isInteger(interview.totalQuestions) ? interview.totalQuestions : 0,
          Array.isArray(interview.questions) ? interview.questions.length : 0,
          Array.isArray(interview.answers) ? interview.answers.length : 0
        );
        const totalQuestions = rawTotal > 0 ? rawTotal : 3;
        const answeredQuestions = interview.finished
          ? totalQuestions
          : (Array.isArray(interview.answers)
            ? interview.answers.filter(answer => typeof answer === "string" && answer.trim()).length
            : 0);
        const colProgress = document.createElement("div");
        colProgress.className = "col-progress-text";
        const progressMain = document.createElement("span");
        progressMain.className = "progress-main";
        progressMain.textContent = `${Math.min(answeredQuestions, totalQuestions)} / ${totalQuestions} Questions`;
        colProgress.append(progressMain);
        if (interview.progress?.skipped > 0) {
          const progressSkipped = document.createElement("span");
          progressSkipped.className = "progress-skipped";
          progressSkipped.textContent = `${interview.progress.skipped} skipped`;
          colProgress.append(progressSkipped);
        }

        // Col 4: Status
        const colStatus = document.createElement("div");
        colStatus.className = "col-status-wrap";

        const status = document.createElement("span");
        status.className = "status" + (interview.finished ? "" : " unfinished");
        status.textContent = interview.finished ? "Finished" : "In Progress";
        colStatus.append(status);

        // Col 5: Actions (Continue / View report + Delete)
        const colActions = document.createElement("div");
        colActions.className = "col-actions-group";

        const actionLink = document.createElement("a");
        actionLink.className = "btn btn-secondary btn-session-action btn-row-primary";
        actionLink.href = interview.finished
          ? (interview.server && interview.id ? `report.html?id=${encodeURIComponent(interview.id)}` : "report.html")
          : (interview.server && interview.id ? `interview.html?id=${encodeURIComponent(interview.id)}` : "interview.html");
        actionLink.textContent = interview.finished ? "View Report" : "Continue";
        actionLink.addEventListener("click", () => {
          account.activeId = interview.id;
          save();
        });

        const deleteBtn = document.createElement("button");
        deleteBtn.type = "button";
        deleteBtn.className = "btn btn-secondary btn-session-action btn-session-delete";
        deleteBtn.title = "Delete";
        deleteBtn.textContent = "Delete";
        deleteBtn.setAttribute("aria-label", `Delete ${interview.name}`);
        deleteBtn.addEventListener("click", deleteInterview);

        async function deleteInterview() {
          if (interview.server === true && interview.id) {
            const result = await api.request(`/api/interviews/${encodeURIComponent(interview.id)}`, {
              method: "DELETE",
              loading: false
            });
            if (!result.ok && result.status !== 404) {
              window.YourinErrors?.handleStatus?.(result.status, result.data);
              return;
            }
          }
          const currentIndex = account.interviews.indexOf(interview);
          if (currentIndex >= 0) account.interviews.splice(currentIndex, 1);
          if (account.activeId === interview.id) account.activeId = null;
          cleanupStarredOnDelete(interview, account.interviews);
          save();
          renderInterviews();
        }

        colActions.append(actionLink);
        if (interview.finished === true) {
          const retake = document.createElement("button");
          retake.type = "button";
          retake.className = "btn btn-secondary btn-session-action";
          retake.textContent = "Retake";
          retake.addEventListener("click", () => openRetakeChoiceModal(interview, retake));
          colActions.append(retake);
        }
        colActions.append(deleteBtn);

        row.append(colName, colDate, colProgress, colStatus, colActions);
        groupContainers.get(interview.rootInterviewId || interview.id).append(row);
      });
    }

    searchInput?.addEventListener("input", () => {
      searchTerm = searchInput.value;
      renderInterviews();
    });
    filterPills.forEach(pill => {
      pill.addEventListener("click", () => {
        statusFilter = pill.dataset.statusFilter || "all";
        setFilterButtons();
        renderInterviews();
      });
    });
    clearFiltersBtn?.addEventListener("click", () => {
      searchTerm = "";
      statusFilter = "all";
      if (searchInput) searchInput.value = "";
      setFilterButtons();
      renderInterviews();
      searchInput?.focus();
    });
    setFilterButtons();

    if (hasCached) {
      renderInterviews();
      syncInterviewsFromServer();
    } else {
      await syncInterviewsFromServer();
      renderInterviews();
    }
  }

  if (page === "report") {
    const loadingState = $("#report-loading");
    const contentState = $("#report-content");
    const emptyState = $("#report-empty");
    const emptyTitle = $("#report-empty-title");
    const emptyMessage = $("#report-empty-message");
    const cardsContainer = $("#report-cards");

    function showReportState(state) {
      if (loadingState) loadingState.classList.toggle("is-hidden", state !== "loading");
      if (contentState) contentState.classList.toggle("is-hidden", state !== "content");
      if (emptyState) emptyState.classList.toggle("is-hidden", state !== "empty");
    }

    function showEmptyReport(title, message) {
      if (emptyTitle) emptyTitle.textContent = title;
      if (emptyMessage) emptyMessage.textContent = message;
      showReportState("empty");
    }

    async function loadInterviewsForReport() {
      const listResult = await api.request("/api/interviews", { loading: false, notify: false });
      if (!listResult.ok || !Array.isArray(listResult.data)) {
        if (listResult.status === 401) return "unauthorized";
        return listResult.networkError ? "error" : "empty";
      }

      const previousById = new Map(account.interviews.map(item => [item.id, item]));
      account.interviews = listResult.data.map(view =>
        serverInterviewFromView(view, previousById.get(view.id) || null)
      );
      if (account.activeId && !account.interviews.some(item => item.id === account.activeId)) {
        account.activeId = null;
      }
      save();
      return "ok";
    }

    function questionTextAt(interview, index) {
      if (Array.isArray(interview.questions) && typeof interview.questions[index] === "string") {
        return interview.questions[index];
      }
      const detail = Array.isArray(interview.questionDetails) ? interview.questionDetails[index] : null;
      return detail && typeof detail.text === "string" ? detail.text : "";
    }

    function reportItemAt(report, index) {
      if (!report || !Array.isArray(report.items)) return null;
      return report.items.find(entry => entry && entry.question_index === index) || report.items[index] || null;
    }

    function updateReportStarredCount(interview = null) {
      const retakeCountEl = $("#report-retake-starred-count");
      const retakeStarredBtn = $("#retake-starred-btn");
      if (interview && (retakeCountEl || retakeStarredBtn)) {
        const indices = getStarredIndicesForInterview(interview);
        if (retakeCountEl) retakeCountEl.textContent = String(indices.length);
        if (retakeStarredBtn) {
          retakeStarredBtn.disabled = indices.length === 0;
          retakeStarredBtn.title = indices.length === 0
            ? "Star at least one question in this report to retake starred questions"
            : `Retake ${indices.length} starred question${indices.length === 1 ? "" : "s"}`;
        }
      }
    }

    function createReportCard(interview, report, index) {
      const card = document.createElement("article");
      card.className = "panel report-card";

      const question = document.createElement("div");
      question.className = "report-question";
      const questionLeft = document.createElement("div");
      questionLeft.className = "report-question-left";
      const number = document.createElement("span");
      number.className = "question-number";
      number.textContent = String(index + 1).padStart(2, "0");
      const questionBody = document.createElement("div");
      const questionTitle = document.createElement("h2");
      questionTitle.textContent = `Question ${index + 1}`;
      const questionCopy = document.createElement("p");
      const qText = questionTextAt(interview, index) || "Question details are not available.";
      questionCopy.textContent = qText;
      questionBody.append(questionTitle, questionCopy);
      questionLeft.append(number, questionBody);

      const item = reportItemAt(report, index);
      const label = item && typeof item.label === "string" ? item.label : "";
      const answerText = (Array.isArray(interview.answers) && interview.answers[index])
        ? interview.answers[index]
        : "No answer provided.";
      const feedbackText = item && typeof item.feedback === "string"
        ? item.feedback
        : (interview.finished
          ? "No feedback was returned for this answer."
          : "This answer has not been graded yet.");
      const tipText = item?.improvement_tip || "";

      const starBtn = document.createElement("button");
      starBtn.type = "button";
      starBtn.className = "btn-star-question";
      function syncStarButton(starred) {
        starBtn.classList.toggle("is-starred", starred);
        starBtn.setAttribute("aria-pressed", String(starred));
        starBtn.textContent = starred ? "★ Starred" : "☆ Star";
      }
      syncStarButton(isQuestionStarred(interview.id, index));
      starBtn.addEventListener("click", () => {
        const nowStarred = toggleStarredQuestion({
          id: makeStarId(interview.id, index),
          interviewId: interview.id,
          rootInterviewId: interview.rootInterviewId || interview.id,
          interviewName: interview.name || "Interview",
          questionIndex: index,
          question: qText,
          answer: answerText,
          feedback: feedbackText,
          label,
          improvementTip: tipText,
          savedAt: new Date().toISOString()
        });
        syncStarButton(nowStarred);
        updateReportStarredCount(interview);
      });

      question.append(questionLeft, starBtn);

      const columns = document.createElement("div");
      columns.className = "report-columns";

      const answerBlock = document.createElement("section");
      answerBlock.className = "answer-block";
      const answerHeader = document.createElement("div");
      answerHeader.className = "report-col-header";
      const answerTitle = document.createElement("h3");
      answerTitle.textContent = "Your Answer";
      answerHeader.append(answerTitle);
      const answerCopy = document.createElement("p");
      answerCopy.className = "preserve-lines";
      answerCopy.textContent = answerText;
      answerBlock.append(answerHeader, answerCopy);

      const feedbackBlock = document.createElement("section");
      feedbackBlock.className = "feedback-block";
      const feedbackHeader = document.createElement("div");
      feedbackHeader.className = "report-col-header";
      const feedbackTitle = document.createElement("h3");
      feedbackTitle.textContent = "Our Feedback";
      const badge = document.createElement("span");
      badge.className = "feedback-eval-badge";
      badge.textContent = item ? (label || "Graded") : "Not graded";
      if (label === "Good") badge.classList.add("is-good");
      else if (label === "Unanswered") badge.classList.add("is-pending");
      else if (label) badge.classList.add("is-improve");
      else badge.classList.add("is-pending");
      feedbackHeader.append(feedbackTitle, badge);
      const feedbackCopy = document.createElement("p");
      feedbackCopy.textContent = feedbackText;
      feedbackBlock.append(feedbackHeader, feedbackCopy);
      if (item?.label === "Needs Improvement" && item.improvement_tip) {
        const coaching = document.createElement("section");
        coaching.className = "improvement-tip";
        const heading = document.createElement("h3");
        heading.textContent = "How to improve";
        const text = document.createElement("p");
        text.textContent = item.improvement_tip;
        coaching.append(heading, text);
        feedbackBlock.append(coaching);
      }
      if (item?.previous_attempt) {
        // One labelled block so "last time" and "this time" can never be mixed up.
        const prior = document.createElement("section");
        prior.className = "previous-attempt";
        const heading = document.createElement("h3");
        heading.textContent = "Compared with your last attempt";
        const change = document.createElement("p");
        change.textContent = `Last attempt: ${item.previous_attempt.label} → This attempt: ${item.label}`;
        const lastTime = {
          Skipped: "You skipped this question last time.",
          Unanswered: "You did not answer this question last time.",
          Rejected: "Last time this answer could not be graded."
        }[item.previous_attempt.label];
        const detail = document.createElement("p");
        detail.textContent = lastTime
          || (item.previous_attempt.feedback_summary ? `Last time: ${item.previous_attempt.feedback_summary}` : "");
        prior.append(heading, change);
        if (detail.textContent) prior.append(detail);
        feedbackBlock.append(prior);
      }

      columns.append(answerBlock);
      const practices = report?.follow_ups?.length ? report.follow_ups : (report?.follow_up ? [report.follow_up] : []);
      for (const follow of practices.filter(f => ["answered", "skipped"].includes(f.status) && f.parent_index === index)) {
        const block = document.createElement("section");
        block.className = "report-follow-up";
        const header = document.createElement("div");
        header.className = "report-col-header";
        const title = document.createElement("h3");
        title.textContent = follow.status === "skipped" ? "Follow-up (Skipped)" : "Follow-up";
        header.append(title);
        const question = document.createElement("p");
        question.textContent = follow.question;
        const answer = document.createElement("p");
        answer.className = "preserve-lines";
        answer.textContent = follow.status === "skipped" ? "No clarification was submitted." : follow.answer;
        block.append(header, question, answer);
        answerBlock.append(block);
      }
      if (item?.includes_follow_up) {
        const note = document.createElement("p");
        note.textContent = "This feedback grades your answer together with your follow-up reply.";
        feedbackBlock.append(note);
      }
      columns.append(feedbackBlock);
      card.append(question, columns);
      return card;
    }

    function bindRetakeButton(interview) {
      const button = document.getElementById("retake-interview-btn");
      if (button) {
        button.onclick = event => { event.preventDefault(); startRetake(interview, button, null); };
      }
      const starredButton = document.getElementById("retake-starred-btn");
      if (starredButton) {
        starredButton.onclick = event => {
          event.preventDefault();
          if (starredButton.disabled) return;
          const indices = getStarredIndicesForInterview(interview);
          if (!indices.length) return;
          startRetake(interview, starredButton, indices);
        };
      }
      updateReportStarredCount(interview);
    }

    function createYoriMascotPod() {
      const pod = document.createElement("div");
      pod.className = "yori-state-pod";
      const holder = document.createElement("div");
      holder.className = "yori-state-sprite";
      const markup = window.YourinUI?.yori?.markup?.() || "";
      if (markup) {
        const template = document.createElement("template");
        template.innerHTML = markup.trim();
        const sprite = template.content.querySelector("svg");
        if (sprite) {
          // A report can show more than one state; ids belong to the live
          // interview stage only.
          sprite.querySelectorAll("[id]").forEach(element => element.removeAttribute("id"));
          holder.append(sprite);
        }
      }
      const badge = document.createElement("span");
      badge.className = "yori-mascot-name";
      badge.textContent = "YORI";
      pod.append(holder, badge);
      return pod;
    }

    function createCoachingEmptyState(message, subtext, variant = "") {
      const state = document.createElement("div");
      state.className = "yori-state-card coaching-empty-state" + (variant ? ` ${variant}` : "");
      const speech = document.createElement("div");
      speech.className = "yori-speech-card";
      const tail = document.createElement("span");
      tail.className = "yori-speech-tail";
      tail.setAttribute("aria-hidden", "true");
      const copy = document.createElement("div");
      copy.className = "coaching-empty-copy";
      const text = document.createElement("p");
      text.className = "coaching-empty-message";
      text.textContent = message;
      const sub = document.createElement("p");
      sub.className = "coaching-empty-subtext";
      sub.textContent = subtext;
      copy.append(text, sub);
      speech.append(tail, copy);
      state.append(createYoriMascotPod(), speech);
      return state;
    }

    function appendCoachingEmpty(parent, title, message, subtext, variant) {
      const section = document.createElement("section");
      const heading = document.createElement("h3");
      heading.textContent = title;
      section.append(heading, createCoachingEmptyState(message, subtext, variant));
      parent.append(section);
    }

    function appendCoaching(parent, title, rows) {
      if (!rows?.length) return;
      const section = document.createElement("section");
      const heading = document.createElement("h3");
      heading.textContent = title;
      const list = document.createElement("ul");
      for (const text of rows) {
        const row = document.createElement("li");
        row.textContent = text;
        list.append(row);
      }
      section.append(heading, list);
      parent.append(section);
    }
    function safeExternalUrl(url) {
      if (typeof url !== "string") return "";
      const trimmed = url.trim();
      return /^https?:\/\//i.test(trimmed) ? trimmed : "";
    }
    function siteSlug(site) {
      return String(site || "")
        .trim()
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-+|-+$/g, "") || "other";
    }
    function sourceHostLabel(src) {
      try {
        return new URL(src).hostname.replace(/^www\./i, "") || src;
      } catch (_) {
        return src;
      }
    }
    // One crawled link rendered as a minimal bullet row: plain title + inline pill [↗ Site].
    function createCareerLinkRow(link) {
      const safeUrl = safeExternalUrl(link?.url);
      if (!safeUrl) return null;
      const row = document.createElement("li");
      row.className = "career-link-row";
      if (link.site) {
        row.dataset.site = siteSlug(link.site);
      }
      const titleText = document.createElement("span");
      titleText.className = "career-link-title";
      titleText.textContent = link.title || safeUrl;
      row.append(titleText);

      const pill = document.createElement("a");
      pill.className = "career-link-pill";
      pill.href = safeUrl;
      pill.target = "_blank";
      pill.rel = "noopener noreferrer";
      const arrow = document.createElement("span");
      arrow.className = "career-link-arrow";
      arrow.setAttribute("aria-hidden", "true");
      arrow.textContent = "↗";
      const siteLabel = document.createElement("span");
      siteLabel.className = "career-link-site";
      siteLabel.textContent = link.site || sourceHostLabel(safeUrl);
      pill.append(arrow, siteLabel);
      row.append(pill);
      return row;
    }
    // Crawled pay/job/practice material embedded inside Next Practice Steps.
    // Mutually exclusive:
    // - hasGaps === true  -> practice roadmap only (no salary or apply links)
    // - hasGaps === false -> pay range + where to apply only (no roadmap)
    function appendCareerNextSteps(parentSection, career, options = {}) {
      if (!career || typeof career !== "object") return;
      const hasGaps = options.hasGaps !== false;
      const salary = !hasGaps && career.salary_insight && typeof career.salary_insight === "object"
        ? career.salary_insight
        : null;
      const jobLinks = !hasGaps
        ? (Array.isArray(career.job_links) ? career.job_links : []).filter(link => safeExternalUrl(link?.url))
        : [];
      const learningPath = hasGaps
        ? (Array.isArray(career.learning_path) ? career.learning_path : []).filter(Boolean)
        : [];

      if (!salary && !jobLinks.length && !learningPath.length) {
        return;
      }

      const wrapper = document.createElement("div");
      wrapper.className = "career-next-steps";

      if (salary) {
        const block = document.createElement("div");
        block.className = "career-subblock career-salary-bar";
        const top = document.createElement("div");
        top.className = "career-salary-top";
        const title = document.createElement("span");
        title.className = "career-subblock-label";
        title.textContent = "Pay range:";
        const range = document.createElement("span");
        range.className = salary.range_text ? "career-range" : "career-range career-range--empty muted";
        range.textContent = salary.range_text
          || "No published pay range found for this role.";
        top.append(title, range);

        const sources = Array.isArray(salary.sources) ? salary.sources.filter(Boolean) : [];
        for (const src of sources) {
          const safeSrc = safeExternalUrl(src);
          if (safeSrc) {
            const pill = document.createElement("a");
            pill.className = "career-link-pill career-link-pill--source";
            pill.href = safeSrc;
            pill.target = "_blank";
            pill.rel = "noopener noreferrer";
            const arrow = document.createElement("span");
            arrow.className = "career-link-arrow";
            arrow.setAttribute("aria-hidden", "true");
            arrow.textContent = "↗";
            const label = document.createElement("span");
            label.className = "career-link-title";
            label.textContent = sourceHostLabel(safeSrc);
            pill.append(arrow, label);
            top.append(pill);
          }
        }
        block.append(top);

        if (salary.basis) {
          const basis = document.createElement("p");
          basis.className = "career-basis muted";
          basis.textContent = salary.basis;
          block.append(basis);
        }
        if (salary.disclaimer) {
          const disclaimer = document.createElement("p");
          disclaimer.className = "career-disclaimer muted";
          disclaimer.textContent = salary.disclaimer;
          block.append(disclaimer);
        }
        wrapper.append(block);
      }

      if (jobLinks.length) {
        const block = document.createElement("div");
        block.className = "career-subblock career-jobs-block";
        const header = document.createElement("div");
        header.className = "career-subblock-header";
        const heading = document.createElement("span");
        heading.className = "career-subblock-label";
        heading.textContent = "Where to apply";
        header.append(heading);
        block.append(header);

        const sites = [...new Set(jobLinks.map(l => l.site).filter(Boolean))];
        const list = document.createElement("ul");
        list.className = "career-link-list";
        for (const link of jobLinks) {
          const row = createCareerLinkRow(link);
          if (row) list.append(row);
        }

        if (sites.length >= 2) {
          const filters = document.createElement("div");
          filters.className = "career-site-filters";
          filters.setAttribute("role", "group");
          filters.setAttribute("aria-label", "Filter job links by site");
          const makeFilterBtn = (label, slug, active = false) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "career-filter-pill" + (active ? " is-active" : "");
            btn.textContent = label;
            btn.addEventListener("click", () => {
              filters.querySelectorAll(".career-filter-pill").forEach(b => b.classList.remove("is-active"));
              btn.classList.add("is-active");
              list.querySelectorAll(".career-link-row").forEach(row => {
                row.classList.toggle("is-hidden", slug !== "all" && row.dataset.site !== slug);
              });
            });
            return btn;
          };
          filters.append(makeFilterBtn("All", "all", true));
          for (const site of sites) {
            filters.append(makeFilterBtn(site, siteSlug(site), false));
          }
          block.append(filters);
        }

        if (list.childElementCount) {
          block.append(list);
          wrapper.append(block);
        }
      }

      if (learningPath.length) {
        const block = document.createElement("div");
        block.className = "career-subblock career-roadmap-block";
        const header = document.createElement("div");
        header.className = "career-subblock-header";
        const heading = document.createElement("span");
        heading.className = "career-subblock-label";
        heading.textContent = "Recommended materials";
        header.append(heading);
        block.append(header);

        const list = document.createElement("ol");
        list.className = "career-roadmap-list";
        const INITIAL_RESOURCES = 4;
        learningPath.forEach((step, idx) => {
          if (!step || typeof step !== "object") return;
          const item = document.createElement("li");
          item.className = "career-step-row";

          const stepLine = document.createElement("p");
          stepLine.className = "career-step-line";
          const stepNum = document.createElement("span");
          stepNum.className = "career-step-num";
          stepNum.textContent = `Step ${idx + 1}. `;
          stepLine.append(stepNum, document.createTextNode(step.goal || ""));
          item.append(stepLine);

          const rawResources = (Array.isArray(step.resources) ? step.resources : []).filter(r => safeExternalUrl(r?.url));
          if (rawResources.length) {
            const resources = document.createElement("ul");
            resources.className = "career-link-list";
            rawResources.forEach((link, rIdx) => {
              const row = createCareerLinkRow(link);
              if (!row) return;
              if (rIdx >= INITIAL_RESOURCES) row.classList.add("is-hidden", "career-resource-extra");
              resources.append(row);
            });
            item.append(resources);

            const extraCount = resources.querySelectorAll(".career-resource-extra").length;
            if (extraCount > 0) {
              const toggleBtn = document.createElement("button");
              toggleBtn.type = "button";
              toggleBtn.className = "career-resources-toggle";
              let expanded = false;
              const updateLabel = () => {
                toggleBtn.textContent = expanded
                  ? "Show less"
                  : `Show ${extraCount} more`;
              };
              updateLabel();
              toggleBtn.addEventListener("click", () => {
                expanded = !expanded;
                resources.querySelectorAll(".career-resource-extra").forEach(el => {
                  el.classList.toggle("is-hidden", !expanded);
                });
                updateLabel();
              });
              item.append(toggleBtn);
            }
          }

          if (item.textContent.trim()) list.append(item);
        });

        if (list.childElementCount) {
          block.append(list);
          wrapper.append(block);
        }
      }

      if (wrapper.childElementCount) {
        parentSection.append(wrapper);
      }
    }
    function renderCoaching(report, interview = null) {
      document.getElementById("coaching-report")?.remove();
      const items = Array.isArray(report?.items) ? report.items : [];
      const unassessedCount = items.filter(item => !item || !["Good", "Needs Improvement"].includes(item.label)).length;
      const allGood = items.length > 0 && items.every(item => item?.label === "Good") && !report.unassessed_note;
      const allSkipped = items.length > 0 && items.every(item => item && item.label === "Skipped");
      const itemAnsweredCount = items.filter(item => item && !["Skipped", "Unanswered"].includes(item.label)).length;
      const answeredCount = Math.max(
        Number.isInteger(interview?.progress?.answered) ? interview.progress.answered : 0,
        itemAnsweredCount
      );
      const hasAnswered = answeredCount > 0;
      if (!report?.jd_alignment && !report?.strengths?.length && !report?.retake_comparison &&
          !report?.career_next_steps && !allSkipped) return;
      const box = document.createElement("section");
      box.id = "coaching-report";
      box.className = "panel coaching-report";
      const title = document.createElement("h2");
      title.textContent = "Coaching Summary";
      box.append(title);
      if (report.overall_comment) {
        const overview = document.createElement("p");
        overview.textContent = report.overall_comment;
        box.append(overview);
      }
      document.getElementById("report-summary")?.classList.add("is-hidden");
      const alignmentTitle = document.createElement("h3");
      alignmentTitle.textContent = "JD Alignment";
      box.append(alignmentTitle);
      const met = Array.isArray(report.jd_alignment?.met) ? report.jd_alignment.met : [];
      const gaps = Array.isArray(report.jd_alignment?.gaps) ? report.jd_alignment.gaps : [];
      if (allSkipped) {
        box.append(createCoachingEmptyState(
          "You haven't answered any questions.",
          "Complete at least one question to receive personalized JD alignment feedback.",
          "coaching-empty-state--all-skipped"
        ));
      } else {
        const alignment = document.createElement("div");
        alignment.className = "coaching-grid";
        if (hasAnswered && !met.length) {
          appendCoachingEmpty(
            alignment,
            "Demonstrated vs. JD",
            "Please practice more!",
            "Review the gaps on the right and try again with specific examples.",
            "coaching-empty-state--practice"
          );
        } else {
          appendCoaching(alignment, "Demonstrated vs. JD", met.length ? met.map(x => `${x.requirement} - ${x.basis}`) : ["No demonstrated criterion was recorded for the assessed answers."]);
        }
        if (!gaps.length && allGood) {
          appendCoachingEmpty(
            alignment,
            "Gaps vs. JD",
            "You aced the interview!",
            "You demonstrated all assessed criteria for this role.",
            "coaching-empty-state--aced"
          );
        } else if (!gaps.length && unassessedCount > 0) {
          appendCoaching(alignment, "Gaps vs. JD", [
            `No weaknesses recorded on answered questions, but ${unassessedCount} question(s) were not assessed.`
          ]);
        } else {
          appendCoaching(alignment, "Gaps vs. JD", gaps.length ? gaps.map(x => `${x.requirement} - ${x.gap_detail}`) : ["No assessed gap was recorded. Unassessed questions are listed separately."]);
        }
        box.append(alignment);
      }
      if (!allSkipped) {
        const noGaps = allGood && !gaps.length;
        appendCoaching(box, "Strengths", report.strengths?.length ? report.strengths : ["No assessed strength was recorded in this attempt."]);
        appendCoaching(
          box,
          "Areas to Improve",
          report.weaknesses?.length
            ? report.weaknesses
            : (noGaps
              ? ["No major gaps detected — you demonstrated all assessed criteria and are ready to apply for this role."]
              : ["No assessed improvement item was recorded. Review any unassessed questions before drawing conclusions."])
        );
        const nextSection = document.createElement("section");
        nextSection.className = "coaching-next-section";
        const nextHeading = document.createElement("h3");
        nextHeading.textContent = "Next Practice Steps";
        nextSection.append(nextHeading);
        if (Array.isArray(report.practice_plan) && report.practice_plan.length) {
          const planList = document.createElement("ul");
          for (const stepText of report.practice_plan) {
            const row = document.createElement("li");
            row.textContent = stepText;
            planList.append(row);
          }
          nextSection.append(planList);
        }
        appendCareerNextSteps(nextSection, report.career_next_steps, { hasGaps: !noGaps });
        if (nextSection.childElementCount > 1) {
          box.append(nextSection);
        }
      }
      if (report.unassessed_note) {
        const note = document.createElement("p");
        note.textContent = report.unassessed_note;
        box.append(note);
      }
      const comparison = report.retake_comparison;
      if (comparison) {
        const compSummary = typeof comparison.summary === "string"
          && !/only assessed answers are compared|changed assessment is not proof/i.test(comparison.summary)
          ? comparison.summary.trim()
          : "";
        if (compSummary) {
          const heading = document.createElement("h3");
          heading.textContent = `Progress vs. Previous Attempt (Attempt ${comparison.compared_to_attempt})`;
          box.append(heading);
          const text = document.createElement("p");
          text.textContent = compSummary;
          box.append(text);
        }
      }
      cardsContainer.before(box);
    }

    function renderReport(interview) {
      const report = interview.report || null;
      const questionCount = Math.max(
        Array.isArray(interview.questions) ? interview.questions.length : 0,
        Array.isArray(interview.answers) ? interview.answers.length : 0,
        report && Array.isArray(report.items) ? report.items.length : 0
      );

      if (!cardsContainer || questionCount === 0) {
        showEmptyReport("Report not ready", "This interview does not have any questions or answers yet.");
        return;
      }

      syncStarredFromReport(interview, report);
      cardsContainer.replaceChildren();
      for (let index = 0; index < questionCount; index += 1) {
        cardsContainer.append(createReportCard(interview, report, index));
      }
      updateReportStarredCount(interview);

      const nameElement = $("#report-name");
      if (nameElement) nameElement.textContent = interview.name || "Interview report";
      const dateElement = $("#report-date");
      if (dateElement) dateElement.textContent = interview.date || "—";

      const overallItem = $("#report-overall-item");
      const overallValue = $("#report-overall");
      if (report && overallItem && overallValue) {
        const label = typeof report.label === "string" ? report.label : "";
        overallValue.textContent = label || "—";
        overallItem.classList.remove("is-hidden");
      } else if (overallItem) {
        overallItem.classList.add("is-hidden");
      }

      const summary = $("#report-summary");
      const summaryText = $("#report-summary-text");
      if (summary && summaryText) {
        const summaryValue = report && typeof report.overall_comment === "string" ? report.overall_comment : "";
        summaryText.textContent = summaryValue;
        summary.classList.toggle("is-hidden", !summaryValue.trim());
      }

      renderCoaching(report, interview);
      bindRetakeButton(interview);
      showReportState("content");
    }

    try {
      const requestedId = new URLSearchParams(window.location.search).get("id");
      let interview = requestedId ? account.interviews.find(item => item.id === requestedId) : reportInterview();
      let interviewId = requestedId || interview?.id || account.activeId;
      let listState = "ok";
      if (!interviewId) {
        listState = await loadInterviewsForReport();
        interview = reportInterview();
        interviewId = interview?.id;
      }

      if (!interviewId) {
        if (listState === "error") {
          showEmptyReport("Unable to load interviews", "We couldn't reach the server. Please refresh the page or try again later.");
        } else if (listState === "unauthorized") {
          showEmptyReport("Session expired", "Please sign in again to view your reports.");
        } else {
          showEmptyReport("No report yet", "Finish an interview first, then come back here to review your feedback.");
        }
        return;
      }

      if (interview && interview.server !== true) {
        showEmptyReport("No report yet", "Finish an interview first, then come back here to review your feedback.");
        return;
      }

      const viewResult = await api.request(`/api/interviews/${encodeURIComponent(interviewId)}`, {
        loading: false,
        notify: false
      });
      if (!viewResult.ok || !viewResult.data) {
        if (viewResult.status === 401) {
          showEmptyReport("Session expired", "Please sign in again to view this report.");
        } else {
          showEmptyReport("Unable to load report", "We couldn't load this interview report. Please try again from Your Interviews.");
        }
        return;
      }

      const refreshed = serverInterviewFromView(viewResult.data, interview);
      const existingIndex = account.interviews.findIndex(item => item.id === refreshed.id);
      if (existingIndex >= 0) account.interviews[existingIndex] = refreshed;
      else account.interviews.unshift(refreshed);
      account.activeId = refreshed.id;
      save();
      renderReport(refreshed);
    } catch (err) {
      console.error("Report load failed:", err);
      showEmptyReport("Unable to load report", "Something went wrong while loading this report. Please try again.");
    }
  }
  if (page === "system-feedback") {
    function radioValue(name) {
      const checked = document.querySelector('input[name="' + name + '"]:checked');
      return checked ? checked.value : null;
    }

    const feedbackForm = $("#feedback-form");
    const commentsInput = $("#feedback-comments");
    const confusingInput = $("#feedback-confusing");
    const weeklyDriverInput = $("#feedback-weekly-driver");
    const charCountEl = $("#feedback-char-count");
    const tagChips = $$("[data-feedback-tag]");
    const stuckChips = $$("[data-stuck-step]");
    const timeSavedPreview = $("#time-saved-preview");
    const susMatrixBody = $("#sus-matrix-body");
    const susProgressPill = $("#sus-progress-pill");
    const thankYouOverlay = $("#feedback-thankyou-overlay");
    const thankYouHomeBtn = $("#feedback-thankyou-home");
    const thankYouCloseBtn = $("#feedback-thankyou-close");
    const yoriCheerBtn = $("#yori-thankyou-cheer");
    const yoriCheerBubble = $("#yori-cheer-bubble");
    let formOpenedAt = Date.now();
    const cheerMessages = [
      "Thank you! \u2705",
      "You're awesome!",
      "High five! \uD83D\uDE4C",
      "Thanks for helping me grow!"
    ];
    let cheerIndex = 0;
    let cheerTimer = null;

    if (yoriCheerBtn) {
      yoriCheerBtn.addEventListener("click", () => {
        cheerIndex = (cheerIndex + 1) % cheerMessages.length;
        if (yoriCheerBubble) yoriCheerBubble.textContent = cheerMessages[cheerIndex];
        yoriCheerBtn.classList.remove("is-cheering");
        void yoriCheerBtn.offsetWidth;
        yoriCheerBtn.classList.add("is-cheering");
        clearTimeout(cheerTimer);
        cheerTimer = setTimeout(() => yoriCheerBtn.classList.remove("is-cheering"), 950);
      });
    }

    /* Session context panel removed — single-column layout */

    function updateCharCount() {
      if (!commentsInput || !charCountEl) return;
      const maxLen = commentsInput.maxLength > 0 ? commentsInput.maxLength : 2000;
      charCountEl.textContent = `${commentsInput.value.length} / ${maxLen}`;
    }

    function syncChipsFromTextarea() {
      if (!commentsInput) return;
      const lower = commentsInput.value.toLowerCase();
      tagChips.forEach(chip => {
        const tag = chip.dataset.feedbackTag || "";
        const active = tag ? lower.includes(tag.toLowerCase()) : false;
        chip.classList.toggle("is-active", active);
        chip.setAttribute("aria-pressed", active ? "true" : "false");
      });
    }

    function escapeRegExp(text) {
      return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    }

    function toggleFeedbackTag(chip) {
      if (!commentsInput) return;
      const tag = chip.dataset.feedbackTag || "";
      if (!tag) return;
      const isActive = chip.classList.contains("is-active");
      let value = commentsInput.value;

      if (isActive) {
        const pattern = new RegExp(`(?:^|,\\s*|\\n)${escapeRegExp(tag)}(?=,|\\s*$|\\n)`, "gi");
        value = value
          .replace(pattern, "")
          .replace(/^[,\s]+|[,\s]+$/g, "")
          .replace(/,\s*,+/g, ", ");
      } else if (!value.toLowerCase().includes(tag.toLowerCase())) {
        const trimmed = value.trim();
        const next = trimmed ? `${trimmed}, ${tag}` : tag;
        const maxLen = commentsInput.maxLength > 0 ? commentsInput.maxLength : 2000;
        if (next.length <= maxLen) {
          value = next;
        } else {
          window.YourinErrors?.showToast?.("Comment limit reached (2000 characters).", { type: "warning" });
        }
      }

      commentsInput.value = value;
      syncChipsFromTextarea();
      updateCharCount();
    }

    tagChips.forEach(chip => {
      chip.addEventListener("click", () => toggleFeedbackTag(chip));
    });

    function updateTimeSavedPreview() {
      if (!timeSavedPreview) return;
      const manualVal = Number(radioValue("manual_prep_minutes") || 0);
      const appVal = Number(radioValue("app_session_minutes") || 0);
      if (!manualVal || !appVal) {
        timeSavedPreview.classList.add("is-hidden");
        timeSavedPreview.classList.remove("is-negative");
        timeSavedPreview.textContent = "";
        return;
      }
      const saved = manualVal - appVal;
      const pct = Math.round((saved / manualVal) * 100);
      timeSavedPreview.classList.remove("is-hidden");
      if (saved > 0) {
        timeSavedPreview.classList.remove("is-negative");
        timeSavedPreview.textContent = `Estimated time saved: ~${saved} min (${pct}% faster than manual prep)`;
      } else if (saved === 0) {
        timeSavedPreview.classList.remove("is-negative");
        timeSavedPreview.textContent = `Same duration as manual prep (~${appVal} min)`;
      } else {
        timeSavedPreview.classList.add("is-negative");
        timeSavedPreview.textContent = `Took ~${Math.abs(saved)} min longer than manual prep — let us know what slowed you down below.`;
      }
    }

    $$('input[name="manual_prep_minutes"], input[name="app_session_minutes"]').forEach(input => {
      input.addEventListener("change", updateTimeSavedPreview);
    });

    function getSelectedStuckSteps() {
      return stuckChips
        .filter(chip => chip.classList.contains("is-active"))
        .map(chip => chip.dataset.stuckStep || "")
        .filter(Boolean);
    }

    function resetStuckChips() {
      stuckChips.forEach(chip => {
        chip.classList.remove("is-active");
        chip.setAttribute("aria-pressed", "false");
      });
    }

    stuckChips.forEach(chip => {
      chip.addEventListener("click", () => {
        const step = chip.dataset.stuckStep || "";
        const nextActive = !chip.classList.contains("is-active");
        if (nextActive && step === "Nowhere — smooth!") {
          resetStuckChips();
        } else if (nextActive) {
          const smoothChip = stuckChips.find(c => c.dataset.stuckStep === "Nowhere — smooth!");
          if (smoothChip) {
            smoothChip.classList.remove("is-active");
            smoothChip.setAttribute("aria-pressed", "false");
          }
        }
        chip.classList.toggle("is-active", nextActive);
        chip.setAttribute("aria-pressed", nextActive ? "true" : "false");
      });
    });

    function getSusAnswers() {
      const answers = [];
      for (let i = 1; i <= 10; i += 1) {
        const val = radioValue(`sus_q${i}`);
        answers.push(val ? Number(val) : null);
      }
      return answers;
    }

    function updateSusProgress() {
      if (!susProgressPill) return;
      const count = getSusAnswers().filter(v => v !== null).length;
      susProgressPill.textContent = `${count} / 10`;
      susProgressPill.classList.toggle("is-complete", count === 10);
    }

    if (susMatrixBody) {
      susMatrixBody.addEventListener("change", updateSusProgress);
      susMatrixBody.addEventListener("input", updateSusProgress);
      updateSusProgress();
    }
    if (commentsInput) {
      commentsInput.addEventListener("input", () => {
        syncChipsFromTextarea();
        updateCharCount();
      });
      updateCharCount();
    }

    function showThankYouOverlay() {
      if (!thankYouOverlay) return;
      thankYouOverlay.classList.remove("is-hidden");
      (thankYouHomeBtn || thankYouCloseBtn)?.focus();
    }

    function hideThankYouOverlay() {
      if (!thankYouOverlay) return;
      thankYouOverlay.classList.add("is-hidden");
    }

    try {
      if (new URLSearchParams(window.location.search).get("demo") === "thankyou") {
        showThankYouOverlay();
      }
    } catch (_) { /* Ignore URL parsing issues. */ }

    if (thankYouCloseBtn) {
      thankYouCloseBtn.addEventListener("click", hideThankYouOverlay);
    }
    if (thankYouOverlay) {
      thankYouOverlay.addEventListener("click", event => {
        if (event.target === thankYouOverlay) hideThankYouOverlay();
      });
      document.addEventListener("keydown", event => {
        if (event.key === "Escape" && !thankYouOverlay.classList.contains("is-hidden")) {
          hideThankYouOverlay();
        }
      });
    }

    if (feedbackForm) {
      feedbackForm.addEventListener("submit", async event => {
        event.preventDefault();

        const requiredFields = [
          ["grade_rating", "AI feedback accuracy"],
          ["quality_rating", "question relevance"],
          ["usefulness_rating", "usefulness"],
          ["convenience_rating", "convenience"],
          ["manual_prep_minutes", "manual prep time"],
          ["app_session_minutes", "Yourin session time"]
        ];
        const values = {};
        for (const [name, label] of requiredFields) {
          values[name] = radioValue(name);
          if (!values[name]) {
            window.YourinErrors?.showToast?.(`Please select a rating for ${label}.`, { type: "error" });
            feedbackForm.querySelector(`input[name="${name}"]`)?.focus();
            return;
          }
        }

        const susRaw = getSusAnswers();
        const susAnswered = susRaw.filter(v => v !== null).length;
        if (susAnswered > 0 && susAnswered < 10) {
          window.YourinErrors?.showToast?.("Please complete all 10 usability statements (or leave them all blank).", { type: "warning" });
          const firstMissingIdx = susRaw.findIndex(v => v === null);
          feedbackForm.querySelector(`input[name="sus_q${firstMissingIdx + 1}"]`)?.focus();
          return;
        }

        const difficulty = radioValue("difficulty");
        const recommend = radioValue("would_recommend");
        const taskCompleted = radioValue("task_completed");
        const stuckSteps = getSelectedStuckSteps();
        let sessionId = null;
        try {
          sessionId = new URLSearchParams(window.location.search).get("session_id") || null;
        } catch (_) { /* Ignore URL parsing issues. */ }

        const payload = {
          grade_rating: Number(values.grade_rating),
          quality_rating: Number(values.quality_rating),
          usefulness_rating: Number(values.usefulness_rating),
          convenience_rating: Number(values.convenience_rating),
          manual_prep_minutes: Number(values.manual_prep_minutes),
          app_session_minutes: Number(values.app_session_minutes),
          difficulty: difficulty || null,
          comments: commentsInput?.value?.trim() || "",
          would_recommend: recommend === null ? null : recommend === "true",
          task_completed: taskCompleted || null,
          stuck_steps: stuckSteps.length ? stuckSteps : null,
          sus_answers: susAnswered === 10 ? susRaw : null,
          confusing_moment: confusingInput?.value?.trim() || "",
          weekly_driver: weeklyDriverInput?.value?.trim() || "",
          meta: {
            app_version: "0.4.0-pilot",
            device_type: window.innerWidth <= 720 ? "mobile" : "desktop",
            form_duration_sec: Math.max(0, Math.round((Date.now() - formOpenedAt) / 1000)),
            session_id: sessionId
          }
        };

        const submitBtn = feedbackForm.querySelector('button[type="submit"]');
        if (submitBtn) submitBtn.disabled = true;
        const loading = window.YourinUI?.loading?.show ? window.YourinUI.loading.show({
          title: "Submitting feedback",
          detail: "Sending your responses to the server.",
          coldStartAfter: 5000
        }) : null;

        try {
          const result = await api.submitFeedback(payload, { loading: false, notify: false });
          if (!result || !result.ok) {
            if (window.YourinErrors && typeof window.YourinErrors.handleStatus === "function" && result) {
              window.YourinErrors.handleStatus(result.status, result.data);
            }
            return;
          }
          feedbackForm.reset();
          syncChipsFromTextarea();
          resetStuckChips();
          updateTimeSavedPreview();
          updateSusProgress();
          updateCharCount();
          formOpenedAt = Date.now();
          window.YourinErrors?.showToast?.("Feedback submitted — thank you!", { type: "success" });
          showThankYouOverlay();
        } catch (err) {
          window.YourinErrors?.showToast?.(err?.message || "Could not submit feedback.", { type: "error" });
        } finally {
          if (submitBtn) submitBtn.disabled = false;
          if (loading) loading.hide();
        }
      });
    }
  }
  if (page === "dashboard") {
    const cards = $$(".reveal-on-scroll");
    if (cards.length > 0) {
      document.body.classList.add("js-scroll-ready");
      if ("IntersectionObserver" in window) {
        const observer = new IntersectionObserver((entries, obs) => {
          entries.forEach(entry => {
            if (entry.isIntersecting) {
              entry.target.classList.add("is-visible");
              obs.unobserve(entry.target);
            }
          });
        }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
        cards.forEach(card => observer.observe(card));
      } else {
        const checkScroll = () => {
          const triggerBottom = window.innerHeight * 0.92;
          cards.forEach(card => {
            if (card.getBoundingClientRect().top < triggerBottom) {
              card.classList.add("is-visible");
            }
          });
        };
        window.addEventListener("scroll", checkScroll, { passive: true });
        checkScroll();
      }
    }

    const recentSection = $("#dashboard-recent");
    const recentStats = $("#recent-stats");
    const recentList = $("#recent-list");
    const howSection = $("#how-it-works");

    function dashboardQuestionTotal(interview) {
      return Math.max(
        Number.isInteger(interview.totalQuestions) ? interview.totalQuestions : 0,
        Array.isArray(interview.questions) ? interview.questions.length : 0,
        Array.isArray(interview.answers) ? interview.answers.length : 0,
        3
      );
    }

    function dashboardAnsweredCount(interview) {
      const total = dashboardQuestionTotal(interview);
      if (interview.finished) return total;
      return Array.isArray(interview.answers)
        ? interview.answers.filter(answer => typeof answer === "string" && answer.trim()).length
        : 0;
    }

    function createRecentStat(label, value) {
      const card = document.createElement("div");
      card.className = "recent-stat";
      const labelElement = document.createElement("span");
      labelElement.textContent = label;
      const valueElement = document.createElement("strong");
      valueElement.textContent = value;
      card.append(labelElement, valueElement);
      return card;
    }

    function renderDashboardRecent(options = {}) {
      if (!recentSection || !recentStats || !recentList) return;
      const isLoading = options.loading === true;
      // A lightweight snapshot: newest three only. The full, filterable list
      // lives on storage.html via the "View all interviews" link.
      const allInterviews = (account.interviews || []).filter(item => item && item.sample !== true);
      const interviews = allInterviews
        .slice()
        .sort((a, b) => interviewSortTime(b) - interviewSortTime(a))
        .slice(0, 3);

      if (allInterviews.length === 0) {
        if (isLoading) {
          // Keep the instant skeleton from the HTML visible until the first
          // server sync settles, instead of hiding the whole section.
          recentSection.classList.remove("is-hidden");
          recentSection.setAttribute("aria-busy", "true");
          if (howSection) howSection.classList.add("is-hidden");
          return;
        }
        recentSection.classList.add("is-hidden");
        recentSection.removeAttribute("aria-busy");
        if (howSection) howSection.classList.remove("is-hidden");
        return;
      }

      recentSection.classList.remove("is-hidden");
      recentSection.removeAttribute("aria-busy");
      if (howSection) howSection.classList.add("is-hidden");

      const finished = allInterviews.filter(interview => interview.finished).length;
      recentStats.replaceChildren(
        createRecentStat("Total interviews", allInterviews.length),
        createRecentStat("Finished", finished),
        createRecentStat("In progress", allInterviews.length - finished)
      );

      recentList.replaceChildren();
      interviews.slice(0, 3).forEach(interview => {
        const row = document.createElement("div");
        row.className = "recent-item";

        const main = document.createElement("div");
        main.className = "recent-item-main";
        const name = document.createElement("strong");
        name.textContent = interview.name || "Interview";
        const meta = document.createElement("small");
        meta.textContent = interviewDateLabel(interview) || "Saved interview";
        main.append(name, meta);

        const progress = document.createElement("div");
        progress.className = "recent-item-progress";
        progress.textContent = `${Math.min(dashboardAnsweredCount(interview), dashboardQuestionTotal(interview))} / ${dashboardQuestionTotal(interview)} questions`;

        const statusWrap = document.createElement("div");
        statusWrap.className = "recent-item-status";
        const status = document.createElement("span");
        status.className = "status" + (interview.finished ? "" : " unfinished");
        status.textContent = interview.finished ? "Finished" : "In Progress";
        statusWrap.append(status);

        const actions = document.createElement("div");
        actions.className = "recent-item-actions";
        const actionLink = document.createElement("a");
        actionLink.className = "btn btn-secondary btn-session-action";
        actionLink.href = interview.finished
          ? (interview.server && interview.id ? `report.html?id=${encodeURIComponent(interview.id)}` : "report.html")
          : (interview.server && interview.id ? `interview.html?id=${encodeURIComponent(interview.id)}` : "interview.html");
        actionLink.textContent = interview.finished ? "View Report" : "Continue";
        actionLink.addEventListener("click", () => {
          account.activeId = interview.id;
          save();
        });

        // Destructive actions live only on the full management page. Retake
        // follows the same group eligibility rule as Your Interviews.
        actions.append(actionLink);
        if (interview.finished === true) {
          const retake = document.createElement("button");
          retake.type = "button";
          retake.className = "btn btn-secondary btn-session-action";
          retake.textContent = "Retake";
          retake.addEventListener("click", () => openRetakeChoiceModal(interview, retake));
          actions.append(retake);
        }
        row.append(main, progress, statusWrap, actions);
        recentList.append(row);
      });
    }

    async function syncDashboardRecent() {
      try {
        const result = await api.request("/api/interviews", { loading: false, notify: false });
        if (result.ok && Array.isArray(result.data)) {
          const previousById = new Map((account.interviews || []).map(item => [item.id, item]));
          account.interviews = result.data.map(view =>
            serverInterviewFromView(view, previousById.get(view.id) || null)
          );
          if (account.activeId && !account.interviews.some(item => item.id === account.activeId)) {
            account.activeId = null;
          }
          save();
        }
      } catch (_) {
        /* Keep the cached recent list when the API is unavailable. */
      } finally {
        renderDashboardRecent();
      }
    }

    renderDashboardRecent({ loading: true });
    syncDashboardRecent();
  }

  // Preserve state between separate file:// documents in the same tab.
  window.addEventListener("pagehide", save);
})().catch(error => {
  console.error("Application initialization failed:", error);
  const main = document.querySelector("main") || document.body;
  main.textContent = "Unable to start the application. Please refresh the page.";
});
