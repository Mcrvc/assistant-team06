/**
 * voice.js — Edge TTS (/api/tts, default backend voice: en-US-AvaNeural) with Web Speech API fallback
 * + STT (SpeechRecognition).
 *
 * Exposes window.Voice so app.js drives YORI's lip-sync (.is-miming),
 * #mime-audio-bars, #voice-waveform (.is-active), and #answer without
 * duplicating click listeners or running mock timers alongside real speech.
 */
(function () {
  "use strict";

  const SpeechRecognition =
    window.SpeechRecognition || window.webkitSpeechRecognition || null;

  const TTS_TIMEOUT_MS = 8000;
  const TTS_COOLDOWN_MS = 60000;
  let ttsCooldownUntil = 0;

  function resolveTtsEndpoint(params) {
    const base =
      window.YourinAPI && typeof window.YourinAPI.getBaseUrl === "function"
        ? String(window.YourinAPI.getBaseUrl() || "").replace(/\/+$/, "")
        : "";
    return `${base}/api/tts?${params.toString()}`;
  }

  let currentUtterance = null;
  let currentAudio = null;
  let currentAudioUrl = null;
  let currentAbort = null;
  let speakToken = 0;
  let recognition = null;
  let isListening = false;
  let retryTimer = null;
  // Bug log: let the candidate pick a microphone. The choice is per browser.
  const MIC_KEY = "yourin-mic-device";
  let micStream = null;

  function micPickerSupported() {
    return Boolean(navigator.mediaDevices
      && typeof navigator.mediaDevices.enumerateDevices === "function"
      && typeof navigator.mediaDevices.getUserMedia === "function");
  }

  function getMicrophone() {
    try { return localStorage.getItem(MIC_KEY) || ""; } catch (_) { return ""; }
  }

  function setMicrophone(deviceId) {
    try {
      if (deviceId) localStorage.setItem(MIC_KEY, deviceId);
      else localStorage.removeItem(MIC_KEY);
    } catch (_) { /* Storage may be disabled; the default mic is used. */ }
  }

  /** Audio inputs as [{id, label}]. Labels are empty until mic permission is granted. */
  async function listMicrophones(options = {}) {
    if (!micPickerSupported()) return [];
    if (options.askPermission) {
      try {
        const probe = await navigator.mediaDevices.getUserMedia({ audio: true });
        probe.getTracks().forEach(track => track.stop());
      } catch (_) { /* Denied: list what the browser still exposes. */ }
    }
    const devices = await navigator.mediaDevices.enumerateDevices();
    const seen = new Set();
    const mics = [];
    devices.forEach(device => {
      if (device.kind !== "audioinput" || !device.deviceId || seen.has(device.deviceId)) return;
      seen.add(device.deviceId);
      mics.push({ id: device.deviceId, label: device.label || "" });
    });
    return mics;
  }

  function releaseMicrophone() {
    if (micStream) {
      micStream.getTracks().forEach(track => track.stop());
      micStream = null;
    }
  }

  function micErrorCode(error) {
    const name = error && error.name;
    if (name === "NotAllowedError" || name === "SecurityError") return "not-allowed";
    return "audio-capture"; // NotFoundError, OverconstrainedError, NotReadableError, ...
  }

  function speechSynthesisSupported() {
    return Boolean(
      window.speechSynthesis && typeof window.SpeechSynthesisUtterance === "function"
    );
  }

  function audioTtsSupported() {
    return typeof window.Audio === "function" && typeof window.fetch === "function";
  }

  function ttsSupported() {
    return audioTtsSupported() || speechSynthesisSupported();
  }

  function sttSupported() {
    return Boolean(SpeechRecognition);
  }

  function cleanupAudio() {
    if (currentAbort) {
      try {
        currentAbort.abort();
      } catch (_) { /* Ignore abort errors. */ }
      currentAbort = null;
    }
    if (currentAudio) {
      try {
        currentAudio.onplay = null;
        currentAudio.onended = null;
        currentAudio.onerror = null;
        currentAudio.pause();
        currentAudio.removeAttribute("src");
      } catch (_) { /* Ignore audio cleanup errors. */ }
      currentAudio = null;
    }
    if (currentAudioUrl) {
      try {
        URL.revokeObjectURL(currentAudioUrl);
      } catch (_) { /* Ignore object URL errors. */ }
      currentAudioUrl = null;
    }
  }

  function stopSpeaking() {
    speakToken += 1;
    cleanupAudio();
    if (speechSynthesisSupported()) {
      try {
        window.speechSynthesis.cancel();
      } catch (_) { /* Ignore synthesis cancel errors. */ }
    }
    currentUtterance = null;
  }

  function speakWithSpeechSynthesis(clean, callbacks, token) {
    if (token !== speakToken || !speechSynthesisSupported()) {
      if (typeof callbacks.onEnd === "function") callbacks.onEnd();
      return false;
    }

    const utterance = new window.SpeechSynthesisUtterance(clean);
    utterance.lang = callbacks.lang || "en-US";
    utterance.rate = 1;
    currentUtterance = utterance;

    let finished = false;
    const finish = () => {
      if (finished || token !== speakToken || currentUtterance !== utterance) return;
      finished = true;
      if (currentUtterance === utterance) currentUtterance = null;
      if (typeof callbacks.onEnd === "function") callbacks.onEnd();
    };

    utterance.onstart = () => {
      if (token !== speakToken || currentUtterance !== utterance) return;
      if (typeof callbacks.onStart === "function") callbacks.onStart();
    };
    utterance.onend = finish;
    utterance.onerror = finish;

    try {
      window.speechSynthesis.speak(utterance);
      return true;
    } catch (_) {
      finish();
      return false;
    }
  }

  function speak(text, callbacks = {}) {
    const clean = String(text || "").trim();
    if (!clean || !ttsSupported()) return false;

    stopSpeaking();
    const token = speakToken;

    if (!audioTtsSupported() || (Date.now() < ttsCooldownUntil && speechSynthesisSupported())) {
      return speakWithSpeechSynthesis(clean, callbacks, token);
    }

    const controller = typeof AbortController === "function" ? new AbortController() : null;
    currentAbort = controller;
    let timeoutId;
    const deadline = new Promise((_, reject) => {
      timeoutId = setTimeout(() => {
        controller?.abort();
        reject(new Error("TTS download timed out"));
      }, TTS_TIMEOUT_MS);
    });

    const params = new URLSearchParams({
      text: clean.slice(0, 2000),
      rate: callbacks.rate || "+0%",
    });
    if (callbacks.voice) {
      params.set("voice", callbacks.voice);
    }

    const download = async () => {
      const res = await fetch(resolveTtsEndpoint(params), controller ? { signal: controller.signal } : {});
      if (!res.ok) {
        if (token === speakToken && [502, 503].includes(res.status)) ttsCooldownUntil = Date.now() + TTS_COOLDOWN_MS;
        throw new Error(`HTTP ${res.status}`);
      }
      return await res.blob();
    };
    Promise.race([download(), deadline])
      .finally(() => clearTimeout(timeoutId))
      .then((blob) => {
        if (token !== speakToken) return;
        currentAbort = null;
        const url = URL.createObjectURL(blob);
        const audio = new window.Audio(url);
        currentAudio = audio;
        currentAudioUrl = url;

        let finished = false;
        const finish = () => {
          if (finished || token !== speakToken || currentAudio !== audio) return;
          finished = true;
          if (currentAudio === audio) cleanupAudio();
          if (typeof callbacks.onEnd === "function") callbacks.onEnd();
        };

        audio.onplay = () => {
          if (token !== speakToken || currentAudio !== audio) return;
          if (typeof callbacks.onStart === "function") callbacks.onStart();
        };
        audio.onended = finish;
        audio.onerror = finish;

        return audio.play().catch((err) => {
          if (token !== speakToken) return;
          cleanupAudio();
          throw err;
        });
      })
      .catch(() => {
        if (timeoutId) clearTimeout(timeoutId);
        if (token !== speakToken) return;
        cleanupAudio();
        speakWithSpeechSynthesis(clean, callbacks, token);
      });

    return true;
  }

  function clearRetryTimer() {
    if (retryTimer) {
      clearTimeout(retryTimer);
      retryTimer = null;
    }
  }

  function stopListening() {
    isListening = false;
    clearRetryTimer();
    if (recognition) {
      const active = recognition;
      recognition = null;
      try {
        active.stop();
      } catch (_) { /* Ignore recognition stop errors. */ }
    }
    releaseMicrophone();
  }

  // Chrome with MediaStreamTrack input listens to the chosen mic; other engines
  // ignore the extra argument and use the system default microphone.
  function startRecognition(rec) {
    const track = micStream && micStream.getAudioTracks()[0];
    if (track && track.readyState === "live") rec.start(track);
    else rec.start();
  }

  function startListening(callbacks = {}) {
    if (!sttSupported()) return false;
    if (isListening) return true;

    stopSpeaking();
    clearRetryTimer();

    const rec = new SpeechRecognition();
    rec.lang = callbacks.lang || "en-US";
    rec.interimResults = true;
    rec.continuous = true;
    rec.maxAlternatives = 1;

    const baseText = String(
      typeof callbacks.getText === "function" ? callbacks.getText() : ""
    ).trim();
    let finalTranscript = "";
    let usingTrack = false;
    let lastNetworkNotifyAt = 0;
    let pendingNetworkRetry = false;

    rec.onresult = (event) => {
      if (recognition !== rec) return;
      pendingNetworkRetry = false;
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const transcript = event.results[i][0]?.transcript || "";
        if (event.results[i].isFinal) {
          finalTranscript += transcript + " ";
        } else {
          interim += transcript;
        }
      }
      const spoken = (finalTranscript + interim).trim();
      const combined = baseText
        ? (spoken ? `${baseText} ${spoken}` : baseText)
        : spoken;
      if (typeof callbacks.onText === "function") callbacks.onText(combined);
    };

    rec.onerror = (event) => {
      if (recognition !== rec) return;
      if (event.error === "no-speech" && isListening) return;
      if (event.error === "network" && isListening) {
        if (usingTrack) {
          usingTrack = false;
          releaseMicrophone();
        }
        pendingNetworkRetry = true;
        const now = Date.now();
        if (now - lastNetworkNotifyAt >= 8000) {
          lastNetworkNotifyAt = now;
          if (typeof callbacks.onError === "function") callbacks.onError("network");
        }
        return;
      }
      isListening = false;
      clearRetryTimer();
      recognition = null;
      releaseMicrophone();
      if (typeof callbacks.onError === "function") callbacks.onError(event.error);
    };

    rec.onend = () => {
      if (recognition !== rec) return;
      if (isListening) {
        if (pendingNetworkRetry) {
          pendingNetworkRetry = false;
          clearRetryTimer();
          retryTimer = setTimeout(() => {
            retryTimer = null;
            if (!isListening || recognition !== rec) return;
            try {
              startRecognition(rec);
            } catch (_) { /* Keep UI state until the user stops recording. */ }
          }, 1500);
          return;
        }
        try {
          startRecognition(rec);
          return;
        } catch (_) { /* Fall through to end state if restart fails. */ }
      }
      isListening = false;
      clearRetryTimer();
      recognition = null;
      releaseMicrophone();
      if (typeof callbacks.onEnd === "function") callbacks.onEnd();
    };

    recognition = rec;
    isListening = true;
    const deviceId = getMicrophone();
    const needsCustomTrack = Boolean(deviceId && deviceId !== "default" && micPickerSupported());
    if (needsCustomTrack) {
      // Open the chosen microphone first; fall back to default rec.start() if track start fails.
      navigator.mediaDevices.getUserMedia({ audio: { deviceId: { exact: deviceId } } })
        .then(stream => {
          if (recognition !== rec) {
            stream.getTracks().forEach(track => track.stop());
            return;
          }
          micStream = stream;
          usingTrack = true;
          try {
            startRecognition(rec);
          } catch (_) {
            usingTrack = false;
            releaseMicrophone();
            try {
              rec.start();
            } catch (_) {
              isListening = false;
              recognition = null;
              if (typeof callbacks.onError === "function") callbacks.onError("start-failed");
            }
          }
        })
        .catch(error => {
          if (recognition !== rec) return;
          isListening = false;
          recognition = null;
          releaseMicrophone();
          if (error && error.name === "OverconstrainedError") setMicrophone(""); // saved mic is gone
          if (typeof callbacks.onError === "function") callbacks.onError(micErrorCode(error));
        });
      return true;
    }

    try {
      rec.start();
      return true;
    } catch (_) {
      isListening = false;
      recognition = null;
      return false;
    }
  }

  window.addEventListener("pagehide", () => {
    stopSpeaking();
    stopListening();
  });

  window.Voice = {
    ttsSupported,
    sttSupported,
    speak,
    stopSpeaking,
    startListening,
    stopListening,
    micPickerSupported,
    listMicrophones,
    getMicrophone,
    setMicrophone,
  };
})();
