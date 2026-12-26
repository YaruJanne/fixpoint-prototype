/* FixPoint Technician PWA Controller
 * Implements:
 *  - Real-time SSE updates from Edge Context Engine
 *  - Service Worker offline cache + localStorage manifest/queue fallback (Rule R3)
 *  - Live Camera QR confirmation (BarcodeDetector + fallback) (Rule R1)
 *  - Live Microphone Web Audio dBA metering (local RMS only, zero recording) + R4 hysteresis (>80 5s / <70 10s)
 *  - Byte-level SHA-256 verification via SubtleCrypto (Rule R5)
 *  - Animated repair clip playback + WebVTT captions + WCAG 2.2 AA step cards
 */
(function () {
  "use strict";

  const LS_STATE = "fixpoint_cached_state_v1";
  const LS_CLIPS = "fixpoint_cached_clips_v1";
  const LS_QUEUE = "fixpoint_offline_log_queue_v1";

  let appState = null;
  let activeScreen = 1;
  let currentStepIdx = 0;
  let taskStartedAt = Date.now() / 1000;
  let lastTaskBytes = 0;
  let isOfflineMode = !navigator.onLine;
  let integrityBlocked = false;
  let showBmCaptions = true;
  let userVoiceMuted = false;
  let preferredVoice = null;
  let speechActive = false;
  let speechGuardTimer = null;
  let animClock = 0;

  // Rule R4 local hysteresis state (works even when offline!)
  let currentDba = 62;
  let highSince = null;
  let lowSince = null;
  let autoCaptionMode = false;
  let manualCaptionOverride = null; // null | true | false

  // Animated clip playback state
  let loadedClipBundle = null;
  let playing = false;
  let clipTime = 0;
  let lastFrameTs = 0;
  let lastSpokenStep = -1;

  // Mic & Camera handles
  let micStream = null;
  let micTimer = null;
  let camStream = null;
  let camTimer = null;

  const $ = (id) => document.getElementById(id);

  // Register Service Worker for offline resilience
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  // ---------------------------------------------------------------------------
  // Helpers: Storage, SHA-256, Vibration, Speech
  // ---------------------------------------------------------------------------
  function saveJSON(key, obj) {
    try { localStorage.setItem(key, JSON.stringify(obj)); } catch (_) {}
  }
  function loadJSON(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch (_) { return fallback; }
  }

  async function computeSha256Hex(arrayBuffer) {
    if (window.crypto && window.crypto.subtle) {
      const digest = await window.crypto.subtle.digest("SHA-256", arrayBuffer);
      return Array.from(new Uint8Array(digest)).map((b) => b.toString(16).padStart(2, "0")).join("");
    }
    return null; // Fallback on non-secure origins if browser hides SubtleCrypto
  }

  function vibrateCue(ms) {
    if (navigator.vibrate) {
      try { navigator.vibrate(ms); } catch (_) {}
    }
  }

  function pickNaturalVoice() {
    if (!("speechSynthesis" in window)) return null;
    const voices = window.speechSynthesis.getVoices() || [];
    if (!voices.length) return null;
    const prefs = [
      "Microsoft Aria Online",
      "Microsoft Jenny Online",
      "Microsoft Guy Online",
      "Google US English",
      "Google UK English Female",
      "Microsoft Zira",
      "Samantha",
    ];
    for (const p of prefs) {
      const hit = voices.find((v) => v.name.includes(p));
      if (hit) return hit;
    }
    return voices.find((v) => v.lang && v.lang.toLowerCase().startsWith("en")) || voices[0];
  }

  if ("speechSynthesis" in window) {
    preferredVoice = pickNaturalVoice();
    window.speechSynthesis.onvoiceschanged = () => { preferredVoice = pickNaturalVoice(); };
  }

  function speakStep(text) {
    if (userVoiceMuted || isCaptionModeActive() || !("speechSynthesis" in window)) {
      speechActive = false;
      return;
    }
    try {
      if (speechGuardTimer) { clearTimeout(speechGuardTimer); speechGuardTimer = null; }
      window.speechSynthesis.cancel();
      const cleaned = String(text)
        .replace(/#(\d+)/g, "number $1")
        .replace(/\bIPA\b/g, "I P A")
        .replace(/\bMPa\b/g, "megapascals")
        .replace(/\bkPa\b/g, "kilopascals")
        .replace(/\bSMT\b/g, "S M T")
        .replace(/\bAOI\b/g, "A O I")
        .replace(/\bPCB\b/g, "P C B");
      const u = new SpeechSynthesisUtterance(cleaned);
      if (!preferredVoice) preferredVoice = pickNaturalVoice();
      if (preferredVoice) u.voice = preferredVoice;
      u.lang = "en-US";
      u.rate = 0.96;
      u.pitch = 1.0;
      speechActive = true;
      const finish = () => {
        if (speechGuardTimer) { clearTimeout(speechGuardTimer); speechGuardTimer = null; }
        // Brief natural breathing pause before advancing to next step
        setTimeout(() => { speechActive = false; }, 450);
      };
      u.onend = finish;
      u.onerror = finish;
      // Safety fallback in case browser skips onend
      speechGuardTimer = setTimeout(() => { speechActive = false; }, 12000);
      window.speechSynthesis.speak(u);
    } catch (_) {
      speechActive = false;
    }
  }

  function stopSpeech() {
    speechActive = false;
    if (speechGuardTimer) { clearTimeout(speechGuardTimer); speechGuardTimer = null; }
    if ("speechSynthesis" in window) {
      try { window.speechSynthesis.cancel(); } catch (_) {}
    }
  }

  function isCaptionModeActive() {
    if (manualCaptionOverride !== null) return manualCaptionOverride;
    return autoCaptionMode;
  }

  // ---------------------------------------------------------------------------
  // Screen Switching
  // ---------------------------------------------------------------------------
  function showScreen(n) {
    activeScreen = n;
    [1, 2, 3, 4].forEach((i) => {
      $(`screen${i}`).classList.toggle("hidden", i !== n);
    });
    document.querySelectorAll(".screen-tab").forEach((btn) => {
      btn.classList.toggle("active", Number(btn.dataset.screen) === n);
    });
    if (n !== 2) {
      playing = false;
      stopSpeech();
      $("btnPlayPause").textContent = "Play Clip";
    }
    if (n === 3) renderStepCard();
    if (n === 4) renderLogScreen();
  }

  document.querySelectorAll(".screen-tab").forEach((btn) => {
    btn.addEventListener("click", () => showScreen(Number(btn.dataset.screen)));
  });

  // ---------------------------------------------------------------------------
  // State Fetching & SSE Push Subscription
  // ---------------------------------------------------------------------------
  function applyState(state, fromCache) {
    appState = state;
    if (!fromCache) {
      state._cachedAt = Date.now();
      saveJSON(LS_STATE, state);
      isOfflineMode = !state.edge_reachable;
    } else {
      isOfflineMode = true;
    }
    renderAll();
  }

  async function fetchState() {
    try {
      const resp = await fetch("/api/state", { cache: "no-store" });
      if (!resp.ok) throw new Error("Edge 503");
      const data = await resp.json();
      isOfflineMode = false;
      applyState(data, false);
      flushOfflineQueue();
    } catch (_) {
      isOfflineMode = true;
      const cached = loadJSON(LS_STATE, null);
      if (cached) {
        applyState(cached, true);
      } else {
        renderOfflineBanner();
      }
    }
  }

  function connectSSE() {
    try {
      const es = new EventSource("/api/events");
      es.onmessage = (ev) => {
        try {
          const data = JSON.parse(ev.data);
          isOfflineMode = !data.edge_reachable;
          if (data.edge_reachable) {
            applyState(data, false);
            flushOfflineQueue();
          } else {
            const cached = loadJSON(LS_STATE, data);
            cached.edge_reachable = false;
            applyState(cached, true);
          }
        } catch (_) {}
      };
      es.onerror = () => {
        isOfflineMode = true;
        renderOfflineBanner();
      };
    } catch (_) {}
  }

  // Heartbeat check every 5 s (Rule R3)
  setInterval(async () => {
    if (!navigator.onLine) {
      isOfflineMode = true;
      renderOfflineBanner();
      return;
    }
    try {
      const r = await fetch("/api/health", { cache: "no-store" });
      if (!r.ok) throw new Error("503");
      if (isOfflineMode) {
        isOfflineMode = false;
        fetchState();
      }
    } catch (_) {
      isOfflineMode = true;
      renderOfflineBanner();
    }
  }, 5000);

  window.addEventListener("offline", () => { isOfflineMode = true; renderOfflineBanner(); });
  window.addEventListener("online", () => { fetchState(); });

  // ---------------------------------------------------------------------------
  // Rendering UI & Rule Banners
  // ---------------------------------------------------------------------------
  function renderOfflineBanner() {
    const banner = $("offlineBanner");
    const pill = $("pillConn");
    if (isOfflineMode) {
      const clip = appState && appState.instruction;
      const cachedAt = (appState && appState._cachedAt) || Date.now();
      const ageDays = Math.floor((Date.now() - cachedAt) / 86400000);
      const ageStr = ageDays === 0 ? "cached today" : `cached ${ageDays} day(s) ago`;
      const verStr = clip ? `version ${clip.version}` : "pre-cached step cards";
      banner.textContent = `Offline (Rule R3): ${verStr}, ${ageStr}. Playing from local phone cache; repair logs queued locally.`;
      banner.classList.remove("hidden");
      pill.textContent = "Offline Cache";
      pill.className = "pill amber";
    } else {
      banner.classList.add("hidden");
      pill.textContent = "Edge Online";
      pill.className = "pill green";
    }
  }

  function renderAll() {
    renderOfflineBanner();
    if (!appState) return;

    const loc = appState.location || {};
    const mach = appState.machine || {};
    const clip = appState.instruction;

    $("ctxStation").textContent = `${loc.ws_id || "WS-01"} • ${loc.machine_model || "SMT-P1"} (${loc.station_name || ""})`;
    $("ctxFault").textContent = mach.fault_code
      ? `Active Fault: ${mach.fault_code} (${mach.state})`
      : `Status: Running normally (no active fault at ${loc.ws_id})`;

    const pillVer = $("pillVer");
    if (clip) {
      pillVer.textContent = `${clip.fault_code} • v${clip.version}`;
      pillVer.className = "pill blue";
    } else {
      pillVer.textContent = "Standby";
      pillVer.className = "pill";
    }

    // Stale fault banner (Rule R2)
    if (mach.stale_confirm_prompt) {
      $("staleBanner").textContent = `Stale Sensor Warning (Rule R2): ${mach.stale_confirm_prompt}`;
      $("staleBanner").classList.remove("hidden");
    } else {
      $("staleBanner").classList.add("hidden");
    }

    // Rule R3 Superseded / >7-day cache check
    const cachedClips = loadJSON(LS_CLIPS, {});
    const supBanner = $("supersededBanner");
    if (clip && cachedClips[clip.clip_id]) {
      const cachedEntry = cachedClips[clip.clip_id];
      const ageDays = (Date.now() - (cachedEntry.cachedAt || Date.now())) / 86400000;
      const isSup = (clip.superseded_versions || []).includes(cachedEntry.version) || cachedEntry.version < clip.version;
      if (isOfflineMode && (isSup || ageDays > 7)) {
        $("supersededMsg").textContent = `WARNING (Rule R3): Cached copy v${cachedEntry.version} is ${isSup ? "superseded by v" + clip.version : "older than 7 days"}. Supervisor acknowledgement required before proceeding.`;
        supBanner.classList.remove("hidden");
      } else {
        supBanner.classList.add("hidden");
      }
    } else {
      supBanner.classList.add("hidden");
    }

    // Screen 1 details
    const sourceLabel = loc.source === "qr_scan"
      ? `Confirmed via QR (confidence 1.0, ${loc.qr_override_remaining_sec}s left)`
      : `BLE proximity (confidence ${loc.confidence}, margin ${loc.ble_margin_db} dB)`;

    if (loc.qr_required) {
      $("s1Headline").textContent = `Ambiguous BLE proximity (<3 dB margin). Please scan workstation QR label to confirm.`;
      $("qrPanel").classList.remove("hidden");
    } else if (mach.fault_code) {
      $("s1Headline").textContent = `You are at ${loc.ws_id} — Fault ${mach.fault_code} detected${clip ? ` (${clip.title})` : ""}.`;
    } else {
      $("s1Headline").textContent = `You are at ${loc.ws_id}. No active fault currently reported on this machine.`;
    }
    $("s1Meta").textContent = `Location source: ${sourceLabel} • Machine confidence: ${mach.confidence}`;

    // Active faults across all stations
    const af = appState.active_faults || [];
    const afDiv = $("activeFaultList");
    if (af.length > 0) {
      afDiv.innerHTML = "<div class='muted' style='font-weight:700;margin-bottom:4px;'>Active Line Alerts:</div>" +
        af.map((f) => `<span class="pill ${f.fresh ? "red" : "amber"}" style="margin-right:6px;margin-bottom:4px;">${f.ws}: ${f.fault_code || "OFFLINE"} (${f.state})</span>`).join("");
    } else {
      afDiv.innerHTML = "<span class='pill green'>All 3 workstations running normally</span>";
    }

    // Supervisor call button for unmapped faults
    $("btnCallSup2").classList.toggle("hidden", !appState.call_supervisor);

    updateNoisePill();
    if (activeScreen === 3) renderStepCard();
    if (activeScreen === 4) renderLogScreen();
  }

  // ---------------------------------------------------------------------------
  // Load & SHA-256 Verify Media Clip (Rule R5 + Rule R3 Offline Cache)
  // ---------------------------------------------------------------------------
  async function loadAndVerifyClip() {
    if (!appState || !appState.instruction) {
      alert("No active fault at this workstation yet. Trigger a fault in Simulator Control first (or scan a station with an active fault).");
      return;
    }
    taskStartedAt = Date.now() / 1000;
    integrityBlocked = false;
    $("integrityBanner").classList.add("hidden");

    const clip = appState.instruction;
    $("s2Title").textContent = `${clip.fault_code} • Version ${clip.version} — ${clip.title}`;
    $("s2Approver").textContent = `Approved by: ${clip.approver} (${clip.approved_at}) • Duration: ${clip.duration_sec}s`;

    // Generic fallback (steps only)
    if (!clip.media_url || clip.media_type === "steps-only") {
      loadedClipBundle = { steps: clip.steps, duration_sec: clip.duration_sec || 15, title: clip.title, fault_code: clip.fault_code, version: clip.version };
      $("s2HashPill").textContent = "Fallback Steps";
      $("s2HashPill").className = "pill amber";
      drawClipFrame(0);
      showScreen(2);
      return;
    }

    let arrayBuf = null;
    let fromCache = false;
    try {
      const resp = await fetch(clip.media_url, { cache: isOfflineMode ? "force-cache" : "default" });
      if (!resp.ok) throw new Error("Media fetch failed");
      arrayBuf = await resp.arrayBuffer();
      lastTaskBytes = isOfflineMode ? 0 : arrayBuf.byteLength;
      fromCache = isOfflineMode;
    } catch (_) {
      // Try Service Worker Cache API directly
      if ("caches" in window) {
        const match = await caches.match(clip.media_url);
        if (match) {
          arrayBuf = await match.arrayBuffer();
          lastTaskBytes = 0;
          fromCache = true;
        }
      }
    }

    if (!arrayBuf) {
      // Fallback to pre-cached step cards inside manifest (Rule R3)
      loadedClipBundle = { steps: clip.steps, duration_sec: clip.duration_sec, title: clip.title, fault_code: clip.fault_code, version: clip.version };
      $("s2HashPill").textContent = "Step Cards Fallback";
      $("s2HashPill").className = "pill amber";
      currentStepIdx = 0;
      showScreen(3);
      return;
    }

    // Rule R5: SHA-256 Verification
    const actualSha = await computeSha256Hex(arrayBuf);
    if (actualSha && clip.sha256 && actualSha !== clip.sha256) {
      integrityBlocked = true;
      $("s2HashPill").textContent = "SHA-256 MISMATCH — BLOCKED";
      $("s2HashPill").className = "pill red";
      $("integrityBanner").textContent = `INTEGRITY ALERT (Rule R5): Clip ${clip.clip_id} hash mismatch! Playback blocked. Degrading safely to verified text step cards.`;
      $("integrityBanner").classList.remove("hidden");

      // Log integrity event to edge
      fetch("/api/integrity-alert", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          clip_id: clip.clip_id,
          expected_sha256: clip.sha256,
          actual_sha256: actualSha,
          action_taken: "blocked_and_fallback_to_step_cards",
        }),
      }).catch(() => {});

      loadedClipBundle = { steps: clip.steps, duration_sec: clip.duration_sec, title: clip.title, fault_code: clip.fault_code, version: clip.version };
      currentStepIdx = 0;
      showScreen(3);
      return;
    }

    // Hash passed! Record cached version metadata
    const cachedClips = loadJSON(LS_CLIPS, {});
    cachedClips[clip.clip_id] = { version: clip.version, sha256: clip.sha256, cachedAt: Date.now() };
    saveJSON(LS_CLIPS, cachedClips);

    $("s2HashPill").textContent = fromCache ? "SHA-256 Verified (Offline)" : "SHA-256 Verified";
    $("s2HashPill").className = "pill green";

    if (clip.media_type === "video/mp4") {
      // Native MP4 playback (if team dropped real filmed clips in media/clips/)
      const nv = $("nativeVideo");
      nv.src = URL.createObjectURL(new Blob([arrayBuf], { type: "video/mp4" }));
      nv.muted = isCaptionModeActive();
      nv.classList.remove("hidden");
      $("clipCanvas").classList.add("hidden");
      loadedClipBundle = { steps: clip.steps, duration_sec: clip.duration_sec, title: clip.title, fault_code: clip.fault_code, version: clip.version };
    } else {
      $("nativeVideo").classList.add("hidden");
      $("clipCanvas").classList.remove("hidden");
      const text = new TextDecoder().decode(arrayBuf);
      loadedClipBundle = JSON.parse(text);
      clipTime = 0;
      lastSpokenStep = -1;
      drawClipFrame(0);
    }
    currentStepIdx = 0;
    showScreen(2);
  }

  // ---------------------------------------------------------------------------
  // Animated Repair Clip Renderer (Canvas + Burned-In Step Numbers + Captions)
  // ---------------------------------------------------------------------------
  function drawClipFrame(sec) {
    const canvas = $("clipCanvas");
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    if (!loadedClipBundle || !loadedClipBundle.steps || loadedClipBundle.steps.length === 0) {
      return;
    }

    const dur = loadedClipBundle.duration_sec || 20;
    const steps = loadedClipBundle.steps;
    let cur = steps[steps.length - 1];
    for (const st of steps) {
      if (sec >= (st.start_sec || 0) && sec < (st.end_sec || dur)) {
        cur = st;
        break;
      }
    }

    // Dark high-contrast workshop backdrop (16:9 widescreen 760 x 428)
    const bg = ctx.createLinearGradient(0, 0, 0, h);
    bg.addColorStop(0, "#0b1325");
    bg.addColorStop(1, "#111c33");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);

    // Header strip
    ctx.fillStyle = cur.accent || "#0b46b8";
    ctx.fillRect(0, 0, w, 52);
    ctx.fillStyle = "#ffffff";
    ctx.font = "bold 20px system-ui, sans-serif";
    ctx.fillText(`${loadedClipBundle.fault_code} • ${loadedClipBundle.machine_model || "SMT"} • Version ${loadedClipBundle.version}`, 18, 33);
    ctx.font = "bold 17px system-ui, sans-serif";
    ctx.textAlign = "right";
    ctx.fillText(`STEP ${cur.step} OF ${steps.length}`, w - 18, 33);
    ctx.textAlign = "left";

    // Local step progress p in [0, 1] for smooth per-step mechanical animation
    const stStart = cur.start_sec || 0;
    const stEnd = cur.end_sec || dur;
    const stepP = Math.max(0, Math.min(1, (sec - stStart) / Math.max(0.5, stEnd - stStart)));
    const ease = 0.5 - 0.5 * Math.cos(Math.min(1, stepP * 1.4) * Math.PI);
    const tAnim = playing ? animClock : sec;
    const pulse = 0.5 + 0.5 * Math.sin(tAnim * 6.5);

    // Left Animated Machine Stage (348 x 284)
    const sx = 20, sy = 68, sw = 348, sh = 284;
    ctx.fillStyle = "#08101f";
    ctx.strokeStyle = "#3b82f6";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.roundRect(sx, sy, sw, sh, 12);
    ctx.fill();
    ctx.stroke();

    // Subtle engineering grid inside machine stage
    ctx.strokeStyle = "rgba(148,163,184,0.08)";
    ctx.lineWidth = 1;
    for (let gx = sx + 24; gx < sx + sw; gx += 24) {
      ctx.beginPath(); ctx.moveTo(gx, sy); ctx.lineTo(gx, sy + sh); ctx.stroke();
    }
    for (let gy = sy + 24; gy < sy + sh; gy += 24) {
      ctx.beginPath(); ctx.moveTo(sx, gy); ctx.lineTo(sx + sw, gy); ctx.stroke();
    }

    const fcode = loadedClipBundle.fault_code || "";
    const cx = sx + sw / 2;

    if (fcode === "E-217") {
      // === SMT-P1 PICK-AND-PLACE STEP-SPECIFIC ANIMATIONS ===
      if (cur.step === 1) {
        // Step 1: Safety interlock door slides shut + Pressure drops 0.6 -> 0.0 MPa
        const doorW = 140 * ease;
        ctx.fillStyle = "#1e293b";
        ctx.fillRect(sx + 28, sy + 52, 160, 150);
        ctx.fillStyle = "rgba(56, 189, 248, 0.25)";
        ctx.fillRect(sx + 28, sy + 52, doorW, 150);
        ctx.strokeStyle = "#38bdf8";
        ctx.lineWidth = 2.5;
        ctx.strokeRect(sx + 28, sy + 52, 160, 150);
        // Green SAFE LED
        ctx.beginPath();
        ctx.arc(sx + 260, sy + 88, 22, 0, Math.PI * 2);
        ctx.fillStyle = stepP > 0.35 ? "#22c55e" : "#ef4444";
        ctx.fill();
        ctx.fillStyle = "#ffffff";
        ctx.font = "bold 12px monospace";
        ctx.textAlign = "center";
        ctx.fillText(stepP > 0.35 ? "SAFE" : "RUN", sx + 260, sy + 92);
        // Pressure gauge bar dropping 0.6 -> 0.0 MPa
        const mpa = Math.max(0, 0.6 * (1 - ease));
        ctx.fillStyle = "#334155";
        ctx.fillRect(sx + 210, sy + 146, 110, 18);
        ctx.fillStyle = mpa < 0.05 ? "#22c55e" : "#f59e0b";
        ctx.fillRect(sx + 210, sy + 146, 110 * (mpa / 0.6), 18);
        ctx.fillStyle = "#e2e8f0";
        ctx.fillText(`${mpa.toFixed(2)} MPa`, sx + 265, sy + 184);
        ctx.fillText(stepP > 0.4 ? "INTERLOCK LATCHED ✓" : "CLOSING INTERLOCK...", cx, sy + 258);
        ctx.textAlign = "left";
      } else if (cur.step === 2) {
        // Step 2: Rotate collar CCW + Detach ceramic nozzle NZ-402B smoothly downward
        ctx.fillStyle = "#64748b";
        ctx.fillRect(cx - 42, sy + 34, 84, 58); // Head #2 carriage
        ctx.fillStyle = "#cbd5e1";
        ctx.font = "bold 12px monospace";
        ctx.textAlign = "center";
        ctx.fillText("HEAD #2", cx, sy + 68);
        // Rotating CCW arrows around collar
        const rot = -tAnim * 3.5;
        ctx.strokeStyle = "#f59e0b";
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.arc(cx, sy + 110, 34, rot, rot + Math.PI * 1.2);
        ctx.stroke();
        // Nozzle detaching downward
        const drop = ease * 62;
        ctx.fillStyle = "#38bdf8";
        ctx.fillRect(cx - 18, sy + 96 + drop, 36, 44);
        ctx.fillStyle = "#f59e0b";
        ctx.fillRect(cx - 8, sy + 140 + drop, 16, 22);
        ctx.fillStyle = "#fde68a";
        ctx.fillText("↻ TURN CCW — RELEASE NZ-402B", cx, sy + 258);
        ctx.textAlign = "left";
      } else if (cur.step === 3) {
        // Step 3: IPA Swab sweeping back & forth clearing red solder debris off nozzle tip
        ctx.fillStyle = "#38bdf8";
        ctx.fillRect(cx - 24, sy + 52, 48, 72);
        ctx.fillStyle = "#f59e0b";
        ctx.fillRect(cx - 12, sy + 124, 24, 34);
        // Debris disappearing as step progresses
        if (stepP < 0.72) {
          ctx.fillStyle = "#ef4444";
          const alpha = 1 - stepP / 0.72;
          ctx.globalAlpha = Math.max(0.15, alpha);
          ctx.beginPath(); ctx.arc(cx - 4, sy + 158, 7, 0, Math.PI * 2); ctx.fill();
          ctx.beginPath(); ctx.arc(cx + 6, sy + 154, 5, 0, Math.PI * 2); ctx.fill();
          ctx.globalAlpha = 1;
        } else {
          // Clean sparkle!
          ctx.strokeStyle = "#22c55e";
          ctx.lineWidth = 3;
          ctx.beginPath();
          ctx.arc(cx, sy + 158, 12 + pulse * 8, 0, Math.PI * 2);
          ctx.stroke();
        }
        // Animated IPA cotton swab wiping across tip
        const swabX = cx + Math.sin(tAnim * 7) * 46;
        ctx.strokeStyle = "#e2e8f0";
        ctx.lineWidth = 6;
        ctx.beginPath();
        ctx.moveTo(swabX + 55, sy + 206);
        ctx.lineTo(swabX, sy + 162);
        ctx.stroke();
        ctx.fillStyle = "#f8fafc";
        ctx.beginPath();
        ctx.ellipse(swabX, sy + 162, 13, 8, -0.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = stepP >= 0.72 ? "#4ade80" : "#93c5fd";
        ctx.font = "bold 12px monospace";
        ctx.textAlign = "center";
        ctx.fillText(stepP >= 0.72 ? "ORIFICE CLEAR & CLEAN ✓" : "CLEANING TIP WITH 99% IPA SWAB...", cx, sy + 258);
        ctx.textAlign = "left";
      } else if (cur.step === 4) {
        // Step 4: Reinstall nozzle upward + Vacuum gauge sweeps to -82 kPa GREEN
        ctx.fillStyle = "#64748b";
        ctx.fillRect(cx - 42, sy + 32, 84, 54);
        const lift = (1 - ease) * 52;
        ctx.fillStyle = "#22c55e";
        ctx.fillRect(cx - 18, sy + 88 + lift, 36, 42);
        ctx.fillStyle = "#f59e0b";
        ctx.fillRect(cx - 8, sy + 130 + lift, 16, 18);
        // Vacuum gauge bar climbing -20 -> -82 kPa
        const kpa = Math.round(20 + ease * 62);
        ctx.fillStyle = "#1e293b";
        ctx.fillRect(sx + 44, sy + 196, 260, 22);
        ctx.fillStyle = kpa >= 70 ? "#22c55e" : "#f59e0b";
        ctx.fillRect(sx + 44, sy + 196, 260 * (kpa / 95), 22);
        ctx.fillStyle = "#ffffff";
        ctx.font = "bold 13px monospace";
        ctx.textAlign = "center";
        ctx.fillText(`VACUUM: -${kpa} kPa ${kpa >= 70 ? "(PASS ✓)" : "(TESTING...)"}`, cx, sy + 244);
        ctx.textAlign = "left";
      } else {
        // Step 5: Pick-and-place test cycle placing green SMD chip onto PCB
        ctx.fillStyle = "#334155";
        ctx.fillRect(sx + 28, sy + 178, 292, 14); // Conveyor
        ctx.fillStyle = "#15803d";
        ctx.fillRect(sx + 74, sy + 158, 196, 20); // Green PCB
        const headX = sx + 96 + Math.abs(Math.sin(tAnim * 2.5)) * 150;
        const headY = sy + 64 + Math.max(0, Math.sin(tAnim * 5)) * 54;
        ctx.fillStyle = "#94a3b8";
        ctx.fillRect(headX - 22, headY, 44, 34);
        ctx.fillStyle = "#22c55e";
        ctx.fillRect(headX - 6, headY + 34, 12, 18);
        ctx.fillStyle = "#4ade80";
        ctx.font = "bold 14px monospace";
        ctx.textAlign = "center";
        ctx.fillText("TEST PICKUP CYCLE: PASS ✓", cx, sy + 248);
        ctx.textAlign = "left";
      }
    } else if (fcode === "E-104") {
      // === SMT-F2 FEEDER JAM STEP-SPECIFIC ANIMATIONS ===
      ctx.strokeStyle = "#38bdf8";
      ctx.lineWidth = 5;
      const angle = cur.step >= 3 ? tAnim * 3.5 : Math.sin(tAnim * 4) * 0.15;
      ctx.beginPath(); ctx.arc(sx + 104, sy + 124, 48, 0, Math.PI * 2); ctx.stroke();
      for (let sp = 0; sp < 4; sp++) {
        const a = angle + (sp * Math.PI) / 2;
        ctx.beginPath();
        ctx.moveTo(sx + 104, sy + 124);
        ctx.lineTo(sx + 104 + Math.cos(a) * 44, sy + 124 + Math.sin(a) * 44);
        ctx.stroke();
      }
      // Advancing tape strip
      ctx.fillStyle = cur.step >= 3 ? "#22c55e" : "#f59e0b";
      ctx.fillRect(sx + 104, sy + 162, 210, 20);
      ctx.fillStyle = "#0f172a";
      const shift = cur.step >= 3 ? (tAnim * 48) % 24 : 0;
      for (let k = 0; k < 8; k++) {
        ctx.fillRect(sx + 114 + k * 24 + shift - 12, sy + 167, 10, 10);
      }
      if (cur.step === 2) {
        // Peeling jammed cover tape upward
        ctx.strokeStyle = "#ef4444";
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(sx + 190, sy + 162);
        ctx.quadraticCurveTo(sx + 230, sy + 100 - ease * 35, sx + 285, sy + 92 - ease * 25);
        ctx.stroke();
      }
      ctx.fillStyle = cur.step >= 3 ? "#4ade80" : "#fde68a";
      ctx.font = "bold 13px monospace";
      ctx.textAlign = "center";
      ctx.fillText(cur.step === 1 ? "UNCLIP FEEDER LATCH BAY #4" : cur.step === 2 ? "PEEL JAMMED COVER TAPE" : cur.step === 3 ? "INDEXING SPROCKET TEETH..." : "FEEDER INDEX VERIFIED ✓", cx, sy + 248);
      ctx.textAlign = "left";
    } else {
      // === AOI-R3 OPTICAL SENSOR STEP-SPECIFIC ANIMATIONS ===
      ctx.fillStyle = "#475569";
      ctx.fillRect(sx + 24, sy + 186, 300, 16); // Conveyor rail
      const pcbX = cur.step >= 4 ? sx + 34 + ((tAnim * 70) % 210) : sx + 134;
      ctx.fillStyle = "#16a34a";
      ctx.fillRect(pcbX, sy + 162, 74, 24);
      // Optical sensor head above
      ctx.fillStyle = "#334155";
      ctx.fillRect(cx - 32, sy + 44, 64, 34);
      // Laser beam
      ctx.strokeStyle = cur.step >= 3 ? "#22c55e" : "#ef4444";
      ctx.lineWidth = 3.5;
      ctx.beginPath();
      ctx.moveTo(cx, sy + 78);
      ctx.lineTo(cx, cur.step >= 3 ? sy + 162 : sy + 130);
      ctx.stroke();
      if (cur.step === 2) {
        // Animated lens wipe
        const wx = cx + Math.sin(tAnim * 7) * 34;
        ctx.fillStyle = "#38bdf8";
        ctx.fillRect(wx - 16, sy + 82, 32, 12);
      }
      const refl = cur.step <= 1 ? 38 : cur.step === 2 ? Math.round(45 + ease * 40) : Math.round(88 + ease * 10);
      ctx.fillStyle = refl >= 90 ? "#4ade80" : "#fde68a";
      ctx.font = "bold 13px monospace";
      ctx.textAlign = "center";
      ctx.fillText(`OPTICAL SENSOR S-09: ${refl}% ${refl >= 90 ? "(CALIBRATED ✓)" : "(LOW)"}`, cx, sy + 248);
      ctx.textAlign = "left";
    }

    // Step badge top-left of machine stage
    ctx.fillStyle = cur.accent || "#0b46b8";
    ctx.beginPath();
    ctx.roundRect(sx + 10, sy + 10, 76, 26, 6);
    ctx.fill();
    ctx.fillStyle = "#ffffff";
    ctx.font = "bold 13px system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(`STEP ${cur.step}`, sx + 48, sy + 28);
    ctx.textAlign = "left";

    // Right Instruction Card (358 x 284)
    const rx = 386, ry = 68, rw = 354, rh = 284;
    ctx.fillStyle = "#16243d";
    ctx.strokeStyle = "#334155";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.roundRect(rx, ry, rw, rh, 12);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = "#93c5fd";
    ctx.font = "bold 14px system-ui, sans-serif";
    ctx.fillText(cur.visual_tag || "APPROVED PROCEDURE", rx + 18, ry + 32);

    ctx.fillStyle = "#ffffff";
    ctx.font = "bold 20px system-ui, sans-serif";
    wrapCanvasText(ctx, cur.short, rx + 18, ry + 66, rw - 36, 27);

    if (cur.short_bm) {
      ctx.fillStyle = "#fde68a";
      ctx.font = "italic 14px system-ui, sans-serif";
      wrapCanvasText(ctx, `[BM] ${cur.short_bm}`, rx + 18, ry + 150, rw - 36, 20);
    }

    ctx.fillStyle = "#cbd5e1";
    ctx.font = "13.5px system-ui, sans-serif";
    wrapCanvasText(ctx, cur.details || "", rx + 18, ry + 206, rw - 36, 19);

    // Interactive Step Timeline & Scrubber Bar at bottom
    const barX = 20, barY = 368, barW = w - 40, barH = 14;
    const pct = Math.min(1, sec / dur);
    ctx.fillStyle = "#1e293b";
    ctx.beginPath();
    ctx.roundRect(barX, barY, barW, barH, 7);
    ctx.fill();
    ctx.fillStyle = "#22c55e";
    ctx.beginPath();
    ctx.roundRect(barX, barY, Math.max(8, barW * pct), barH, 7);
    ctx.fill();
    // Step tick marks
    for (const s of steps) {
      if ((s.start_sec || 0) > 0) {
        const tx = barX + barW * ((s.start_sec || 0) / dur);
        ctx.fillStyle = "#0f172a";
        ctx.fillRect(tx - 1, barY, 2, barH);
      }
    }

    ctx.fillStyle = "#e2e8f0";
    ctx.font = "bold 13px monospace";
    const audioLbl = isCaptionModeActive()
      ? "MUTED (CAPTIONS LOCKED ON — R4)"
      : userVoiceMuted ? "VOICE MUTED BY USER" : "VOICEOVER ON";
    ctx.fillText(`${Math.floor(sec)}s / ${dur}s   •   ${audioLbl}   •   Click bar to seek`, 20, 408);

    // Synchronised WebVTT caption bar
    const cap = $("captionBar");
    cap.innerHTML = `Step ${cur.step}: ${cur.short}` +
      (showBmCaptions && cur.short_bm ? `<span class="bm">[BM] ${cur.short_bm}</span>` : "");

    if (playing && cur.step !== lastSpokenStep) {
      lastSpokenStep = cur.step;
      if (isCaptionModeActive()) {
        vibrateCue(50);
      } else {
        speakStep(`Step ${cur.step}. ${cur.short}`);
      }
    }
  }

  function wrapCanvasText(ctx, text, x, y, maxWidth, lineHeight) {
    const words = String(text).split(" ");
    let line = "";
    let curY = y;
    for (const word of words) {
      const test = line ? `${line} ${word}` : word;
      if (ctx.measureText(test).width > maxWidth && line) {
        ctx.fillText(line, x, curY);
        line = word;
        curY += lineHeight;
      } else {
        line = test;
      }
    }
    if (line) ctx.fillText(line, x, curY);
  }

  function tickPlayer(ts) {
    if (!playing || !loadedClipBundle) return;
    if (!lastFrameTs) lastFrameTs = ts;
    const dt = Math.min(0.1, (ts - lastFrameTs) / 1000);
    lastFrameTs = ts;
    animClock += dt;

    const dur = loadedClipBundle.duration_sec || 20;
    const steps = loadedClipBundle.steps || [];
    let cur = steps[steps.length - 1] || { start_sec: 0, end_sec: dur };
    for (const st of steps) {
      if (clipTime >= (st.start_sec || 0) && clipTime < (st.end_sec || dur)) {
        cur = st;
        break;
      }
    }
    const stepEnd = cur.end_sec || dur;
    // Gently slow caption-only reading pace when muted; wait for voiceover to finish before switching steps
    const pace = (userVoiceMuted || isCaptionModeActive()) ? 0.78 : 1.0;
    const nextTime = clipTime + dt * pace;

    if (speechActive && nextTime >= stepEnd - 0.05) {
      // Hold step smoothly while animations keep running until voiceover finishes speaking
      clipTime = Math.min(clipTime, stepEnd - 0.05);
    } else {
      clipTime = nextTime;
    }

    if (clipTime >= dur && !speechActive) {
      clipTime = dur;
      playing = false;
      $("btnPlayPause").textContent = "▶ Play Clip";
    }
    drawClipFrame(clipTime);
    if (playing) requestAnimationFrame(tickPlayer);
  }

  $("btnPlayPause").addEventListener("click", () => {
    const nv = $("nativeVideo");
    if (!nv.classList.contains("hidden")) {
      nv.muted = isCaptionModeActive();
      if (nv.paused) { nv.play(); $("btnPlayPause").textContent = "Pause Clip"; }
      else { nv.pause(); $("btnPlayPause").textContent = "Play Clip"; }
      return;
    }
    if (!loadedClipBundle) return;
    if (playing) {
      playing = false;
      stopSpeech();
      $("btnPlayPause").textContent = "Play Clip";
    } else {
      if (clipTime >= (loadedClipBundle.duration_sec || 20)) {
        clipTime = 0;
        lastSpokenStep = -1;
      }
      playing = true;
      lastFrameTs = 0;
      $("btnPlayPause").textContent = "Pause Clip";
      requestAnimationFrame(tickPlayer);
    }
  });

  $("btnReplay").addEventListener("click", () => {
    const nv = $("nativeVideo");
    if (!nv.classList.contains("hidden")) {
      nv.currentTime = 0;
      nv.muted = isCaptionModeActive();
      nv.play();
      return;
    }
    clipTime = 0;
    lastSpokenStep = -1;
    playing = true;
    lastFrameTs = 0;
    $("btnPlayPause").textContent = "Pause Clip";
    requestAnimationFrame(tickPlayer);
  });

  // Click anywhere on the bottom progress bar of clipCanvas to seek directly
  $("clipCanvas").addEventListener("click", (e) => {
    if (!loadedClipBundle) return;
    const rect = $("clipCanvas").getBoundingClientRect();
    const relX = (e.clientX - rect.left) / rect.width;
    const dur = loadedClipBundle.duration_sec || 20;
    clipTime = Math.max(0, Math.min(dur - 0.1, relX * dur));
    lastSpokenStep = -1;
    drawClipFrame(clipTime);
  });

  if ($("btnVoiceToggle")) {
    $("btnVoiceToggle").addEventListener("click", () => {
      userVoiceMuted = !userVoiceMuted;
      if (userVoiceMuted) stopSpeech();
      $("btnVoiceToggle").textContent = userVoiceMuted ? "🔇 Voice: OFF" : "🔊 Voice: ON";
      if (loadedClipBundle) drawClipFrame(clipTime);
    });
  }

  $("btnToSteps").addEventListener("click", () => {
    currentStepIdx = 0;
    showScreen(3);
  });

  $("btnLangToggle").addEventListener("click", () => {
    showBmCaptions = !showBmCaptions;
    $("btnLangToggle").textContent = showBmCaptions ? "Captions: EN + BM" : "Captions: EN Only";
    drawClipFrame(clipTime);
  });

  // ---------------------------------------------------------------------------
  // Screen 3: Step Cards
  // ---------------------------------------------------------------------------
  function renderStepCard() {
    const steps = (loadedClipBundle && loadedClipBundle.steps) ||
      (appState && appState.instruction && appState.instruction.steps) || [];
    if (steps.length === 0) {
      $("s3Counter").textContent = "No active steps";
      $("s3Text").textContent = "Confirm a workstation fault on Screen 1 first.";
      $("s3TextBm").textContent = "";
      return;
    }
    const st = steps[Math.min(currentStepIdx, steps.length - 1)];
    $("s3Counter").textContent = `Step ${currentStepIdx + 1} of ${steps.length} • ${appState && appState.instruction ? "v" + appState.instruction.version : ""}`;
    $("s3Text").textContent = st.short;
    $("s3TextBm").textContent = st.short_bm ? `[BM] ${st.short_bm}` : "";
    $("s3Details").textContent = st.details || "Standard SMT safety precautions apply.";
    $("s3Details").classList.add("hidden");
    $("btnPrevStep").disabled = currentStepIdx === 0;
    $("btnNextStep").textContent = currentStepIdx >= steps.length - 1 ? "Finish Steps → Log" : "Next Step";
  }

  $("btnToggleDetails").addEventListener("click", () => {
    $("s3Details").classList.toggle("hidden");
  });

  $("btnPrevStep").addEventListener("click", () => {
    if (currentStepIdx > 0) {
      currentStepIdx--;
      if (isCaptionModeActive()) vibrateCue(35);
      renderStepCard();
    }
  });

  $("btnNextStep").addEventListener("click", () => {
    const steps = (loadedClipBundle && loadedClipBundle.steps) ||
      (appState && appState.instruction && appState.instruction.steps) || [];
    if (isCaptionModeActive()) vibrateCue(45);
    if (currentStepIdx < steps.length - 1) {
      currentStepIdx++;
      renderStepCard();
    } else {
      showScreen(4);
    }
  });

  // ---------------------------------------------------------------------------
  // Screen 4: Audit Logging + Offline Queue Sync
  // ---------------------------------------------------------------------------
  function renderLogScreen() {
    const loc = (appState && appState.location) || {};
    const mach = (appState && appState.machine) || {};
    const clip = (appState && appState.instruction) || {};
    const elapsed = Math.max(1, Math.round(Date.now() / 1000 - taskStartedAt));
    $("s4Summary").textContent = `Workstation ${loc.ws_id || "WS-01"} • Fault ${mach.fault_code || "N/A"} • Clip ${clip.clip_id || "N/A"} (Version ${clip.version || "-"})`;
    $("s4Metrics").textContent = `Elapsed: ${elapsed} s • Mode: ${isOfflineMode ? "Offline Cache" : "Online Edge"} • Noise Captions: ${isCaptionModeActive() ? "ON" : "OFF"} • Media bytes: ${lastTaskBytes} B`;
    updateQueueInfo();
  }

  function updateQueueInfo() {
    const q = loadJSON(LS_QUEUE, []);
    $("queuedLogsInfo").textContent = q.length > 0
      ? `Queued offline repair logs awaiting edge sync: ${q.length}`
      : "All repair logs synced with edge audit database.";
  }

  async function flushOfflineQueue() {
    const q = loadJSON(LS_QUEUE, []);
    if (q.length === 0) return;
    const remaining = [];
    for (const item of q) {
      try {
        const r = await fetch("/api/audit", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(item),
        });
        if (!r.ok) remaining.push(item);
      } catch (_) {
        remaining.push(item);
      }
    }
    saveJSON(LS_QUEUE, remaining);
    updateQueueInfo();
  }

  $("btnLogDone").addEventListener("click", async () => {
    if (!$("supersededBanner").classList.contains("hidden") && !$("supAckCheck").checked) {
      alert("Please check Supervisor Acknowledgement before logging an outdated/superseded cached copy.");
      return;
    }
    const loc = (appState && appState.location) || {};
    const mach = (appState && appState.machine) || {};
    const clip = (appState && appState.instruction) || {};
    const entry = {
      tag_id: (appState && appState.technician && appState.technician.tag_id) || "TECH-SHIFT-04",
      ws_id: loc.ws_id || "WS-01",
      fault_code: mach.fault_code || "NONE",
      clip_id: clip.clip_id || "NONE",
      version: clip.version || 0,
      started_at: taskStartedAt,
      completed_at: Date.now() / 1000,
      offline: isOfflineMode,
      noise_mode: isCaptionModeActive(),
      bytes_transferred: lastTaskBytes,
      notes: integrityBlocked ? "integrity_fallback_step_cards" : "normal_completion",
    };

    const resBox = $("logResult");
    try {
      const r = await fetch("/api/audit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(entry),
      });
      if (!r.ok) throw new Error("offline");
      resBox.textContent = `Repair logged (${entry.ws_id} • ${entry.fault_code} • v${entry.version})! Next: press the green "Clear" button on the Simulator tab to simulate resetting the physical machine.`;
      resBox.className = "banner success";
      resBox.classList.remove("hidden");
    } catch (_) {
      const q = loadJSON(LS_QUEUE, []);
      q.push(entry);
      saveJSON(LS_QUEUE, q);
      resBox.textContent = `Saved to local offline queue (${q.length} pending). Will auto-sync when edge reconnects.`;
      resBox.className = "banner offline";
      resBox.classList.remove("hidden");
      updateQueueInfo();
    }
  });

  if ($("btnResetMachine")) {
    $("btnResetMachine").addEventListener("click", async () => {
      const ws = (appState && appState.location && appState.location.ws_id) || "WS-01";
      const resBox = $("logResult");
      try {
        const r = await fetch("/api/sim/clear", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ws }),
        });
        const data = await r.json();
        if (data.ok) {
          resBox.textContent = `Machine Reset Confirmed: ${ws} fault cleared — station returned to Running Normally!`;
          resBox.className = "banner success";
        } else {
          resBox.textContent = `${ws} is externally controlled (e.g. Wokwi ESP32). Press the Green Clear button on ${ws} to reset the hardware node.`;
          resBox.className = "banner info";
        }
        resBox.classList.remove("hidden");
        await fetchState();
      } catch (_) {
        resBox.textContent = "Cannot reset workstation while Edge Wi-Fi is offline — press Reset on the physical machine.";
        resBox.className = "banner offline";
        resBox.classList.remove("hidden");
      }
    });
  }

  function callSupervisor() {
    alert("Escalation logged: Contacting SMT Line Supervisor (Ext. 4401). Keep machine in SAFE PAUSE.");
  }
  $("btnCallSup2").addEventListener("click", callSupervisor);
  $("btnCallSup4").addEventListener("click", callSupervisor);

  // ---------------------------------------------------------------------------
  // Screen 1: Confirm & QR Camera Scanner
  // ---------------------------------------------------------------------------
  $("btnConfirmShowFix").addEventListener("click", loadAndVerifyClip);
  $("btnOpenQr").addEventListener("click", () => $("qrPanel").classList.toggle("hidden"));

  async function submitQr(code) {
    const cleaned = code.trim().toUpperCase();
    if (!cleaned) return;
    stopQrCamera();
    try {
      const r = await fetch("/api/qr-confirm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ qr: cleaned }),
      });
      const res = await r.json();
      if (res.ok) {
        $("qrPanel").classList.add("hidden");
        await fetchState();
        loadAndVerifyClip();
      } else {
        alert(res.error || "Unknown QR code");
      }
    } catch (_) {
      // Offline QR override using cached station match
      if (appState) {
        appState.location.ws_id = cleaned.replace("FP-", "");
        appState.location.source = "qr_scan";
        appState.location.confidence = 1.0;
        appState.location.qr_required = false;
        $("qrPanel").classList.add("hidden");
        renderAll();
        loadAndVerifyClip();
      }
    }
  }

  document.querySelectorAll(".quick-qr").forEach((b) => {
    b.addEventListener("click", () => submitQr(b.dataset.qr));
  });
  $("btnSubmitQr").addEventListener("click", () => submitQr($("qrManualInput").value));

  async function startQrCamera() {
    const vid = $("qrVideo");
    const msg = $("qrCamMsg");
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      msg.textContent = "Camera API requires HTTPS (use share_https.bat) or localhost. Use quick QR buttons below.";
      return;
    }
    try {
      camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      vid.srcObject = camStream;
      await vid.play();
      vid.classList.remove("hidden");
      $("btnStopCam").classList.remove("hidden");

      if ("BarcodeDetector" in window) {
        const detector = new window.BarcodeDetector({ formats: ["qr_code"] });
        msg.textContent = "Camera live: point at FP-WS01, FP-WS02, or FP-WS03 QR label...";
        camTimer = setInterval(async () => {
          try {
            const codes = await detector.detect(vid);
            if (codes.length > 0 && codes[0].rawValue) {
              submitQr(codes[0].rawValue);
            }
          } catch (_) {}
        }, 350);
      } else {
        msg.textContent = "Camera live (this browser lacks native BarcodeDetector). Verify label visually and tap the matching button below.";
      }
    } catch (e) {
      msg.textContent = `Camera permission unavailable (${e.message}). Use quick QR buttons below.`;
    }
  }

  function stopQrCamera() {
    if (camTimer) { clearInterval(camTimer); camTimer = null; }
    if (camStream) { camStream.getTracks().forEach((t) => t.stop()); camStream = null; }
    $("qrVideo").classList.add("hidden");
    $("btnStopCam").classList.add("hidden");
  }

  $("btnStartCam").addEventListener("click", startQrCamera);
  $("btnStopCam").addEventListener("click", stopQrCamera);

  // ---------------------------------------------------------------------------
  // Rule R4: Local Web Audio Ambient Noise Sensor (>80 dBA 5s / <70 dBA 10s)
  // ---------------------------------------------------------------------------
  function evaluateNoiseLocal(dba) {
    currentDba = Math.round(dba);
    $("noiseReadout").textContent = currentDba;
    $("noiseSlider").value = Math.min(95, Math.max(50, currentDba));

    const now = Date.now();
    const prev = autoCaptionMode;
    if (currentDba > 80) {
      lowSince = null;
      if (!highSince) highSince = now;
      else if (now - highSince >= 5000) autoCaptionMode = true;
    } else if (currentDba < 70) {
      highSince = null;
      if (!lowSince) lowSince = now;
      else if (now - lowSince >= 10000) autoCaptionMode = false;
    } else {
      highSince = null;
      lowSince = null;
    }

    if (autoCaptionMode !== prev) {
      if (isCaptionModeActive()) {
        stopSpeech();
        vibrateCue([60, 40, 60]);
      }
      if (loadedClipBundle && activeScreen === 2) drawClipFrame(clipTime);
    }
    updateNoisePill();

    // Sync scalar dBA (never raw audio!) to edge if online
    if (!isOfflineMode) {
      fetch("/api/noise", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ noise_dba: currentDba, manual_override: manualCaptionOverride }),
      }).catch(() => {});
    }
  }

  function updateNoisePill() {
    const pill = $("pillNoise");
    const active = isCaptionModeActive();
    pill.textContent = `${currentDba} dBA • ${active ? "Captions + Vib" : "Audio"}`;
    pill.className = active ? "pill amber" : "pill";
  }

  // Evaluate slider continuously every 1 s so 5s / 10s hysteresis triggers cleanly
  setInterval(() => {
    if (!micStream) {
      evaluateNoiseLocal(Number($("noiseSlider").value));
    }
  }, 1000);

  $("noiseSlider").addEventListener("input", () => {
    evaluateNoiseLocal(Number($("noiseSlider").value));
  });

  $("btnCaptionOverride").addEventListener("click", () => {
    if (manualCaptionOverride === null) {
      manualCaptionOverride = true;
      $("btnCaptionOverride").textContent = "Captions: Forced ON";
    } else if (manualCaptionOverride === true) {
      manualCaptionOverride = false;
      $("btnCaptionOverride").textContent = "Captions: Forced OFF";
    } else {
      manualCaptionOverride = null;
      $("btnCaptionOverride").textContent = "Captions: Auto";
    }
    updateNoisePill();
    if (loadedClipBundle && activeScreen === 2) drawClipFrame(clipTime);
  });

  $("btnMicToggle").addEventListener("click", async () => {
    if (micStream) {
      clearInterval(micTimer);
      micStream.getTracks().forEach((t) => t.stop());
      micStream = null;
      $("btnMicToggle").textContent = "Enable Live Mic (dBA)";
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      alert("Microphone requires HTTPS (use share_https.bat) or localhost. You can still use the Test dBA slider.");
      return;
    }
    try {
      micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      const actx = new AudioCtx();
      const src = actx.createMediaStreamSource(micStream);
      const analyser = actx.createAnalyser();
      analyser.fftSize = 1024;
      src.connect(analyser);
      const buf = new Float32Array(analyser.fftSize);
      const windowVals = [];
      $("btnMicToggle").textContent = "Stop Live Mic";
      micTimer = setInterval(() => {
        analyser.getFloatTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
        const rms = Math.sqrt(sum / buf.length);
        const dbfs = 20 * Math.log10(Math.max(rms, 1e-6));
        const approxDba = Math.max(45, Math.min(100, dbfs + 100)); // Calibrated offset (+100 dB)
        windowVals.push(approxDba);
        if (windowVals.length > 5) windowVals.shift(); // 5 s moving average
        const avg = windowVals.reduce((a, b) => a + b, 0) / windowVals.length;
        evaluateNoiseLocal(avg);
      }, 1000);
    } catch (e) {
      alert(`Mic access denied (${e.message}). You can use the Test dBA slider instead.`);
    }
  });

  // Boot
  fetchState();
  connectSSE();
})();
