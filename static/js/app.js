/* Dashboard: metadata, plan preview, downloads and live SSE progress. */
(function () {
  "use strict";

  const A = window.App;
  const state = {
    settings: null,
    choices: null,
    metadata: null,
    plan: null,
    filename: null,
    destDir: "",
    planTimer: null,
    planSeq: 0,
    tasks: new Map(),
    order: [],
    sources: new Map(),
    busy: false,
  };

  const $ = (id) => document.getElementById(id);

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  /* ------------------------------------------------------------------ init */
  async function init() {
    wireEvents();
    try {
      const data = await A.api("/api/settings");
      state.settings = data.settings;
      state.choices = data.choices;
      populateStaticSelects();
      applyDefaults();
      const dest = state.settings.download_dir || "";
      $("dest-input").value = dest;
      state.destDir = dest;
      checkFolder(dest, false);
    } catch (err) {
      showAlert(err.message, "error", err.hint);
    }

    try {
      const data = await A.api("/api/downloads");
      (data.tasks || []).forEach((task) => {
        state.tasks.set(task.id, task);
        state.order.push(task.id);
        renderTask(task);
        if (!isTerminal(task.status)) subscribe(task.id);
      });
      updateTaskCount();
    } catch (_err) {
      /* ignore */
    }

    const params = new URLSearchParams(window.location.search);
    if (params.get("url")) {
      $("url-input").value = params.get("url");
      validateUrlInput();
      fetchMetadata();
    }
  }

  function populateStaticSelects() {
    const type = $("opt-type");
    type.textContent = "";
    state.choices.download_types.forEach((choice) => {
      const option = el("option", null, choice.label);
      option.value = choice.value;
      type.appendChild(option);
    });

    const mode = $("opt-mode");
    mode.textContent = "";
    state.choices.video_modes.forEach((choice) => {
      const option = el("option", null, choice.label);
      option.value = choice.value;
      mode.appendChild(option);
    });

    const audio = $("opt-audio-quality");
    audio.textContent = "";
    state.choices.audio_qualities.forEach((choice) => {
      const option = el("option", null, choice.label);
      option.value = choice.value;
      audio.appendChild(option);
    });

    setQualityOptions(null);
    $("opt-subs").textContent = "";
    const none = el("option", null, "No subtitles available");
    none.value = "";
    $("opt-subs").appendChild(none);
  }

  function setQualityOptions(resolutions) {
    const select = $("opt-quality");
    const previous = select.value;
    select.textContent = "";
    const best = el("option", null, "Best Available (recommended)");
    best.value = "best";
    select.appendChild(best);
    (resolutions || []).forEach((res) => {
      const fps = res.fps && res.fps.length ? ` · ${res.fps[0]}fps` : "";
      const codecs = res.codecs && res.codecs.length ? ` · ${res.codecs.join("/")}` : "";
      const size = res.est_size ? ` · ~${A.formatBytes(res.est_size)}` : "";
      const option = el("option", null, `${res.height}p${fps}${codecs}${size}`);
      option.value = String(res.height);
      select.appendChild(option);
    });
    if (previous && [...select.options].some((o) => o.value === previous)) select.value = previous;
  }

  function applyDefaults() {
    const s = state.settings;
    if (!s) return;
    $("opt-type").value = s.download_type || "video";
    $("opt-mode").value = s.video_mode || "best";
    $("opt-audio-quality").value = s.audio_quality || "best";
    if ([...$("opt-quality").options].some((o) => o.value === String(s.quality))) {
      $("opt-quality").value = String(s.quality);
    }
    $("opt-thumb").checked = !!s.embed_thumbnail;
    $("opt-meta").checked = !!s.embed_metadata;
    $("opt-subs-enable").checked = !!s.write_subs;
    updateModeHint();
    updateTypeVisibility();
  }

  /* ----------------------------------------------------------------- wiring */
  function wireEvents() {
    $("url-input").addEventListener("input", validateUrlInput);
    $("url-input").addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        fetchMetadata();
      }
    });
    $("fetch-btn").addEventListener("click", fetchMetadata);
    $("paste-btn").addEventListener("click", pasteUrl);
    $("clear-btn").addEventListener("click", clearAll);
    $("download-btn").addEventListener("click", startDownload);
    $("browse-btn").addEventListener("click", browseFolder);
    $("validate-folder-btn").addEventListener("click", () => checkFolder($("dest-input").value, true));
    $("dest-input").addEventListener("change", () => checkFolder($("dest-input").value, true));
    $("toggle-formats").addEventListener("click", toggleFormats);

    ["opt-type", "opt-quality", "opt-mode", "opt-audio-quality"].forEach((id) => {
      $(id).addEventListener("change", () => {
        if (id === "opt-type") updateTypeVisibility();
        if (id === "opt-mode") updateModeHint();
        schedulePlan();
      });
    });
    ["opt-thumb", "opt-meta", "opt-subs-enable", "opt-subs"].forEach((id) => {
      $(id).addEventListener("change", schedulePlan);
    });

    $("tasks").addEventListener("click", onTaskAction);
  }

  function validateUrlInput() {
    const value = $("url-input").value.trim();
    const hint = $("url-hint");
    if (!value) {
      hint.textContent = "Supports youtube.com and youtu.be single-video links.";
      hint.className = "hint";
      return;
    }
    let ok = false;
    try {
      const url = new URL(value.includes("://") ? value : `https://${value}`);
      const host = url.hostname.replace(/^www\./, "");
      ok = ["youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"].includes(host);
    } catch (_err) {
      ok = false;
    }
    hint.textContent = ok ? "Looks like a valid YouTube link." : "That does not look like a YouTube video link.";
    hint.className = "hint" + (ok ? " is-ok" : " is-error");
  }

  async function pasteUrl() {
    try {
      const text = await navigator.clipboard.readText();
      $("url-input").value = text.trim();
      validateUrlInput();
      if (text.trim()) fetchMetadata();
    } catch (_err) {
      A.toast("Clipboard access was blocked. Paste the link manually.", "warn");
      $("url-input").focus();
    }
  }

  function clearAll() {
    $("url-input").value = "";
    validateUrlInput();
    state.metadata = null;
    state.plan = null;
    state.filename = null;
    $("video-section").hidden = true;
    $("details-panel").hidden = true;
    $("alert-slot").textContent = "";
    $("download-btn").disabled = true;
    $("plan-body").textContent = "";
    $("plan-body").appendChild(el("p", "muted", "Fetch a video to see the exact formats."));
    $("plan-warnings").textContent = "";
    $("url-input").focus();
  }

  /* ------------------------------------------------------------- metadata */
  async function fetchMetadata() {
    const url = $("url-input").value.trim();
    if (!url) {
      A.toast("Paste a YouTube URL first.", "warn");
      return;
    }
    const button = $("fetch-btn");
    button.disabled = true;
    $("alert-slot").textContent = "";
    button.innerHTML = "";
    button.appendChild(A.icon("loader-circle"));
    button.appendChild(document.createTextNode(" Fetching…"));
    A.refreshIcons();
    try {
      const data = await A.api("/api/metadata", { method: "POST", body: { url } });
      state.metadata = data.metadata;
      renderMetadata(data.metadata);
      $("video-section").hidden = false;
      $("details-panel").hidden = false;
      renderFormats(data.metadata);
      updateTypeVisibility();
      await requestPlan(true);
    } catch (err) {
      showAlert(err.message, "error", err.hint, err.details);
      $("video-section").hidden = true;
      $("details-panel").hidden = true;
    } finally {
      button.disabled = false;
      button.textContent = "";
      button.appendChild(document.createTextNode("Fetch video "));
      button.appendChild(A.icon("arrow-right"));
      A.refreshIcons();
    }
  }

  function renderMetadata(meta) {
    $("video-title").textContent = meta.title || "Untitled";
    $("video-channel").textContent = meta.channel || meta.uploader || "Unknown channel";
    $("video-date").textContent = meta.upload_date || "—";
    $("video-views").textContent = A.formatViews(meta.view_count) || "—";
    $("video-duration").textContent = A.formatDuration(meta.duration);
    const thumb = $("video-thumb");
    thumb.src = A.thumbUrl(meta.id);
    thumb.alt = meta.title || "Video thumbnail";

    const strip = $("resolution-strip");
    strip.textContent = "";
    (meta.resolutions || []).slice(0, 12).forEach((res) => {
      const fps = res.fps && res.fps.length ? ` · ${res.fps[0]}fps` : "";
      strip.appendChild(el("span", "chip", `${res.height}p${fps}`));
    });
    if (!(meta.resolutions || []).length) strip.appendChild(el("span", "chip chip--soft", "No video streams"));

    setQualityOptions(meta.resolutions);
    if ([...$("opt-quality").options].some((o) => o.value === String(state.settings.quality))) {
      $("opt-quality").value = String(state.settings.quality);
    } else {
      $("opt-quality").value = "best";
    }

    const subs = $("opt-subs");
    subs.textContent = "";
    if ((meta.subtitles || []).length) {
      meta.subtitles.forEach((track) => {
        const option = el("option", null, `${track.name || track.lang}${track.automatic ? " (auto)" : ""}`);
        option.value = track.lang;
        subs.appendChild(option);
      });
      const preferred = (state.settings.sub_langs || "en").split(",")[0].trim();
      if ([...subs.options].some((o) => o.value === preferred)) subs.value = preferred;
    } else {
      const option = el("option", null, "No subtitles available");
      option.value = "";
      subs.appendChild(option);
      $("opt-subs-enable").checked = false;
    }
  }

  function renderFormats(meta) {
    const host = $("formats-body");
    host.textContent = "";
    host.appendChild(formatTable("Video streams", meta.video_formats || [], true));
    host.appendChild(formatTable("Audio streams", meta.audio_formats || [], false));
  }

  function formatTable(title, formats, isVideo) {
    const wrap = document.createElement("div");
    wrap.appendChild(el("h4", "muted", title));
    if (!formats.length) {
      wrap.appendChild(el("p", "muted", "None available."));
      return wrap;
    }
    const table = el("table", "format-table");
    const thead = document.createElement("thead");
    const headRow = document.createElement("tr");
    ["ID", isVideo ? "Resolution" : "Bitrate", "FPS", "Codec", "Container", "Size"].forEach((label, index) => {
      const th = el("th", index === 0 ? "mono" : null, label);
      headRow.appendChild(th);
    });
    thead.appendChild(headRow);
    table.appendChild(thead);
    const tbody = document.createElement("tbody");
    formats.forEach((fmt) => {
      const row = document.createElement("tr");
      row.appendChild(el("td", "mono", fmt.format_id || "—"));
      row.appendChild(el("td", null, isVideo ? `${fmt.height || "?"}p` : `${fmt.abr || fmt.tbr || "?"} kbps`));
      row.appendChild(el("td", null, fmt.fps || "—"));
      row.appendChild(el("td", null, (isVideo ? fmt.vcodec : fmt.acodec) || "—"));
      row.appendChild(el("td", null, fmt.ext || "—"));
      row.appendChild(el("td", null, fmt.filesize ? A.formatBytes(fmt.filesize) : "—"));
      tbody.appendChild(row);
    });
    table.appendChild(tbody);
    wrap.appendChild(table);
    return wrap;
  }

  function toggleFormats() {
    const body = $("formats-body");
    body.hidden = !body.hidden;
    $("toggle-formats").textContent = body.hidden ? "Show" : "Hide";
  }

  /* ------------------------------------------------------------ options UI */
  function updateTypeVisibility() {
    const type = $("opt-type").value;
    const isVideo = type === "video";
    $("opt-quality").closest(".field").hidden = !isVideo;
    $("opt-mode").closest(".field").hidden = !isVideo;
    $("audio-quality-field").hidden = isVideo;
    $("subs-field").hidden = !isVideo || !(state.metadata && (state.metadata.subtitles || []).length);
    $("opt-subs").disabled = !isVideo || !(state.metadata && (state.metadata.subtitles || []).length);
    updateAudioHint();
  }

  function updateAudioHint() {
    const type = $("opt-type").value;
    const quality = $("opt-audio-quality").value;
    const hint = $("audio-hint");
    if (type === "mp3") {
      const map = { best: "MP3 320 kbps", high: "MP3 320 kbps", medium: "MP3 192 kbps", low: "MP3 128 kbps" };
      hint.textContent = map[quality] || "";
    } else if (type === "m4a") {
      const map = { best: "Stream copy when possible, otherwise AAC", high: "AAC 256 kbps", medium: "AAC 160 kbps", low: "AAC 128 kbps" };
      hint.textContent = map[quality] || "";
    } else {
      hint.textContent = "";
    }
  }

  function updateModeHint() {
    const mode = $("opt-mode").value;
    const choice = (state.choices?.video_modes || []).find((item) => item.value === mode);
    $("mode-hint").textContent = choice ? choice.description : "";
  }

  /* ---------------------------------------------------------------- plan */
  function gatherOptions() {
    return {
      download_type: $("opt-type").value,
      quality: $("opt-quality").value,
      video_mode: $("opt-mode").value,
      audio_quality: $("opt-audio-quality").value,
      embed_thumbnail: $("opt-thumb").checked,
      embed_metadata: $("opt-meta").checked,
      write_subs: $("opt-subs-enable").checked && $("opt-type").value === "video",
      sub_langs: $("opt-subs").value || "en",
    };
  }

  function schedulePlan() {
    if (!state.metadata) return;
    if (state.planTimer) window.clearTimeout(state.planTimer);
    state.planTimer = window.setTimeout(() => requestPlan(false), 220);
  }

  async function requestPlan(immediate) {
    if (!state.metadata) return;
    const seq = ++state.planSeq;
    if (immediate && state.planTimer) window.clearTimeout(state.planTimer);
    try {
      const data = await A.api("/api/plan", {
        method: "POST",
        body: {
          url: $("url-input").value.trim(),
          dest_dir: $("dest-input").value.trim(),
          ...gatherOptions(),
        },
      });
      if (seq !== state.planSeq) return;
      state.plan = data.plan;
      state.filename = data.filename;
      state.destDir = data.dest_dir;
      renderPlan(data);
      $("download-btn").disabled = false;
    } catch (err) {
      if (seq !== state.planSeq) return;
      state.plan = null;
      $("download-btn").disabled = true;
      renderPlanError(err);
    }
  }

  function planRow(label, value, mono) {
    const row = el("div", "plan-row");
    row.appendChild(el("dt", null, label));
    const dd = el("dd", mono ? "mono" : null, value);
    row.appendChild(dd);
    return row;
  }

  function renderPlan(data) {
    const plan = data.plan;
    const body = $("plan-body");
    body.textContent = "";

    body.appendChild(planRow("Type", plan.download_type === "video" ? "Video + Audio" : plan.download_type.toUpperCase()));
    if (plan.download_type === "video") {
      body.appendChild(planRow("Mode", plan.mode_label || plan.mode));
      const video = plan.video_format || {};
      const fps = video.fps ? ` · ${video.fps}fps` : "";
      body.appendChild(planRow("Video", `${video.height || "?"}p${fps} · ${video.vcodec || "?"} · ${video.format_id || "?"}`, true));
      const audio = plan.audio_format || {};
      const audioText = audio.format_id
        ? `${audio.acodec || "?"} · ${audio.format_id}`
        : plan.combined && video.acodec
          ? `${video.acodec} · in video stream`
          : "No separate audio";
      body.appendChild(planRow("Audio", audioText, true));
      if (plan.postprocess && plan.postprocess !== "none") {
        const conversion = { copy: "Remux only", audio: "Re-encode audio", transcode: "Re-encode video + audio" };
        body.appendChild(planRow("MP4 conversion", conversion[plan.postprocess] || plan.postprocess));
      }
    } else {
      body.appendChild(planRow("Audio quality", plan.audio_quality_label || ""));
      const audio = plan.audio_format || {};
      body.appendChild(planRow("Audio stream", `${audio.acodec || "?"} · ${audio.format_id || "?"}`, true));
    }
    body.appendChild(planRow("Container", (plan.container || "").toUpperCase()));
    body.appendChild(planRow("Estimated size", plan.estimated_size ? A.formatBytes(plan.estimated_size) : "Unknown"));
    body.appendChild(planRow("Filename", data.filename || "—", true));
    body.appendChild(planRow("Folder", data.dest_dir || "—", true));
    const badge = el("div", "plan-badge");
    badge.appendChild(A.icon("shield-check"));
    badge.appendChild(document.createTextNode("Verified with FFprobe before saving"));
    body.appendChild(badge);

    const warnings = $("plan-warnings");
    warnings.textContent = "";
    const messages = [...(plan.warnings || [])];
    if (plan.playability_note) messages.push(plan.playability_note);
    if (data.conflict) messages.push("A file with this name already exists. You will be asked to overwrite or keep both.");
    if (A.status && A.status.dependencies && A.status.dependencies.ytdlp && A.status.dependencies.ytdlp.stale) {
      messages.push(`yt-dlp is ${A.status.dependencies.ytdlp.age_days} days old. Update it in Settings if downloads fail.`);
    }
    messages.forEach((message) => warnings.appendChild(warningBox(message)));
    A.refreshIcons();
  }

  function renderPlanError(err) {
    const body = $("plan-body");
    body.textContent = "";
    body.appendChild(el("p", "muted", "Could not build a download plan."));
    const warnings = $("plan-warnings");
    warnings.textContent = "";
    warnings.appendChild(warningBox(err.hint ? `${err.message} ${err.hint}` : err.message));
    if (err.details) {
      const details = document.createElement("details");
      details.className = "warning-details";
      details.appendChild(el("summary", null, "Technical details"));
      details.appendChild(el("pre", null, err.details));
      warnings.appendChild(details);
    }
    A.refreshIcons();
  }

  function warningBox(message) {
    const box = el("div", "warning");
    box.appendChild(A.icon("triangle-alert"));
    box.appendChild(el("span", null, message));
    return box;
  }

  function showAlert(message, type, hint, details) {
    const slot = $("alert-slot");
    slot.textContent = "";
    const alert = el("div", `alert alert--${type === "error" ? "error" : type === "warn" ? "warn" : "ok"}`);
    alert.appendChild(A.icon(type === "error" ? "circle-alert" : type === "warn" ? "triangle-alert" : "circle-check"));
    const body = el("div", "alert__body");
    body.appendChild(el("strong", null, message));
    if (hint) body.appendChild(el("small", null, hint));
    if (details) {
      const detailsEl = document.createElement("details");
      detailsEl.appendChild(el("summary", null, "Technical details"));
      const pre = document.createElement("pre");
      pre.textContent = details;
      detailsEl.appendChild(pre);
      body.appendChild(detailsEl);
    }
    alert.appendChild(body);
    const actions = el("div", "alert__actions");
    const close = el("button", "icon-btn");
    close.type = "button";
    close.setAttribute("aria-label", "Dismiss");
    close.appendChild(A.icon("x"));
    close.addEventListener("click", () => alert.remove());
    actions.appendChild(close);
    alert.appendChild(actions);
    slot.appendChild(alert);
    A.refreshIcons();
  }

  /* -------------------------------------------------------------- folder */
  async function browseFolder() {
    const button = $("browse-btn");
    button.disabled = true;
    try {
      const data = await A.api("/api/pick-folder", {
        method: "POST",
        body: { initial_dir: $("dest-input").value.trim() },
      });
      if (data.cancelled) return;
      $("dest-input").value = data.path;
      state.destDir = data.path;
      setFolderHint(`Ready · ${A.formatBytes(data.free_space || 0)} free`, true);
      schedulePlan();
    } catch (err) {
      if (err.code === "picker_unavailable") {
        setFolderHint("Native picker unavailable. Enter the path manually.", false);
        $("dest-input").focus();
      } else {
        setFolderHint(err.message, false);
      }
    } finally {
      button.disabled = false;
    }
  }

  async function checkFolder(value, announce) {
    const path = (value || "").trim();
    if (!path) {
      setFolderHint("Choose a destination folder.", false);
      return;
    }
    try {
      const data = await A.api("/api/validate-folder", { method: "POST", body: { path } });
      state.destDir = data.path;
      $("dest-input").value = data.path;
      setFolderHint(`Writable · ${A.formatBytes(data.free_space || 0)} free`, true);
      if (announce) A.toast("Folder is valid.", "ok");
      if (state.metadata) schedulePlan();
    } catch (err) {
      setFolderHint(err.message, false);
      if (announce) A.toast(err.message, "error");
    }
  }

  function setFolderHint(message, ok) {
    const hint = $("dest-hint");
    hint.textContent = message;
    hint.className = "field__hint" + (ok ? " is-ok" : " is-error");
  }

  /* -------------------------------------------------------------- download */
  async function startDownload() {
    if (!state.plan || state.busy) return;
    state.busy = true;
    const button = $("download-btn");
    button.disabled = true;
    try {
      let payload = {
        url: $("url-input").value.trim(),
        dest_dir: state.destDir || $("dest-input").value.trim(),
        ...gatherOptions(),
      };
      let data;
      try {
        data = await A.api("/api/downloads", { method: "POST", body: payload });
      } catch (err) {
        if (err.status === 409 && err.payload && err.payload.conflict) {
          const choice = await A.choice({
            title: "File already exists",
            message: `"${err.payload.conflict}" already exists in the destination folder. What should happen?`,
            options: [
              { label: "Cancel", value: null, variant: "ghost" },
              { label: "Keep both", value: "rename", variant: "ghost" },
              { label: "Overwrite", value: "overwrite", variant: "danger" },
            ],
          });
          if (!choice) return;
          payload = { ...payload, overwrite_policy: choice };
          data = await A.api("/api/downloads", { method: "POST", body: payload });
        } else {
          throw err;
        }
      }
      const task = data.task;
      state.tasks.set(task.id, task);
      state.order.unshift(task.id);
      renderTask(task);
      subscribe(task.id);
      updateTaskCount();
      A.toast("Download started.", "ok");
      A.api("/api/settings", { method: "PUT", body: { download_dir: state.destDir } }).catch(() => {});
      const card = document.getElementById(`task-${task.id}`);
      if (card) card.scrollIntoView({ behavior: "smooth", block: "center" });
    } catch (err) {
      showAlert(err.message, "error", err.hint, err.details);
      A.toast(err.message, "error");
    } finally {
      state.busy = false;
      button.disabled = false;
    }
  }

  /* ---------------------------------------------------------------- tasks */
  function isTerminal(status) {
    return ["completed", "failed", "cancelled"].includes(status);
  }

  function subscribe(taskId) {
    if (state.sources.has(taskId)) return;
    const source = new EventSource(`/api/downloads/${taskId}/events?token=${encodeURIComponent(A.token)}`);
    const handler = (event) => {
      try {
        const data = JSON.parse(event.data);
        state.tasks.set(data.id || taskId, data);
        renderTask(data);
        if (isTerminal(data.status)) {
          source.close();
          state.sources.delete(taskId);
          updateTaskCount();
        }
      } catch (_err) {
        /* ignore malformed event */
      }
    };
    source.addEventListener("progress", handler);
    source.addEventListener("snapshot", handler);
    source.addEventListener("final", handler);
    source.onerror = () => {
      const task = state.tasks.get(taskId);
      if (task && isTerminal(task.status)) {
        source.close();
        state.sources.delete(taskId);
      }
    };
    state.sources.set(taskId, source);
  }

  function renderTask(task) {
    let card = document.getElementById(`task-${task.id}`);
    if (!card) {
      card = document.createElement("article");
      card.className = "task";
      card.id = `task-${task.id}`;
      card.dataset.taskId = task.id;
      card.dataset.status = "";
      $("tasks").prepend(card);
      $("tasks-empty").hidden = true;
    }
    const statusChanged = card.dataset.status !== task.status;

    if (!card.dataset.built) {
      buildTaskCard(card, task);
      card.dataset.built = "1";
    }

    const title = card.querySelector('[data-role="title"]');
    if (title) title.textContent = task.title || task.plan?.title || "Downloading…";
    const sub = card.querySelector('[data-role="sub"]');
    if (sub) {
      const bits = [task.plan?.mode_label || (task.plan?.download_type === "video" ? "Video" : (task.plan?.download_type || "").toUpperCase())];
      if (task.dest_dir) bits.push(task.dest_dir);
      sub.textContent = bits.filter(Boolean).join(" · ");
    }

    const statusEl = card.querySelector('[data-role="status"]');
    if (statusEl) {
      statusEl.className = `task__status task__status--${task.status}`;
      statusEl.textContent = task.status === "running" ? "Downloading" : task.status;
    }

    const progress = card.querySelector('[data-role="progress"]');
    const bar = card.querySelector('[data-role="bar"]');
    const percent = card.querySelector('[data-role="percent"]');
    const phase = card.querySelector('[data-role="phase"]');
    const bytes = card.querySelector('[data-role="bytes"]');
    const indeterminate = !task.total && task.status === "running" && !isTerminal(task.status);
    if (progress) progress.classList.toggle("progress--indeterminate", !!indeterminate);
    if (bar && !indeterminate) bar.style.width = `${Math.max(0, Math.min(100, task.percent || 0))}%`;
    if (percent) percent.textContent = indeterminate ? "" : `${Math.round(task.percent || 0)}%`;
    if (phase) phase.textContent = task.phase || task.status;
    if (bytes) {
      const parts = [];
      if (task.downloaded) parts.push(`${A.formatBytes(task.downloaded)}${task.total ? ` / ${A.formatBytes(task.total)}` : ""}`);
      if (task.speed) parts.push(A.formatSpeed(task.speed));
      if (task.eta && task.status === "running") parts.push(`${A.formatEta(task.eta)} left`);
      bytes.textContent = parts.join(" · ");
    }

    if (statusChanged) {
      card.dataset.status = task.status;
      const actions = card.querySelector('[data-role="actions"]');
      actions.textContent = "";
      buildActions(actions, task);
      const errorHost = card.querySelector('[data-role="error"]');
      errorHost.textContent = "";
      if (task.status === "failed" && task.error) {
        const alert = el("div", "alert alert--error task__error");
        alert.appendChild(A.icon("circle-alert"));
        const body = el("div", "alert__body");
        body.appendChild(el("strong", null, task.error.message || "Download failed"));
        if (task.error.hint) body.appendChild(el("small", null, task.error.hint));
        if (task.error.details) {
          const details = document.createElement("details");
          details.appendChild(el("summary", null, "Technical details"));
          const pre = el("pre", null, task.error.details);
          details.appendChild(pre);
          body.appendChild(details);
        }
        alert.appendChild(body);
        errorHost.appendChild(alert);
      }
      A.refreshIcons();
    }

    if (isTerminal(task.status) && task.status === "completed") {
      const titleEl = card.querySelector('[data-role="title"]');
      if (titleEl && task.output_path) titleEl.title = task.output_path;
    }
    updateTaskCount();
  }

  function buildTaskCard(card, task) {
    const top = el("div", "task__top");
    if (task.video_id) {
      const img = el("img", "task__thumb");
      img.src = A.thumbUrl(task.video_id);
      img.alt = "";
      img.loading = "lazy";
      top.appendChild(img);
    }
    const info = el("div", "task__info");
    info.appendChild(el("div", "task__title", ""));
    info.querySelector(".task__title").setAttribute("data-role", "title");
    const sub = el("div", "task__sub", "");
    sub.setAttribute("data-role", "sub");
    info.appendChild(sub);
    top.appendChild(info);

    const status = el("span", "task__status", "Queued");
    status.setAttribute("data-role", "status");
    top.appendChild(status);

    const actions = el("div", "task__actions");
    actions.setAttribute("data-role", "actions");
    top.appendChild(actions);
    card.appendChild(top);

    const progress = el("div", "progress");
    progress.setAttribute("data-role", "progress");
    const meta = el("div", "progress__meta");
    const left = el("span", "progress__left");
    const phase = el("strong", null, "Queued");
    phase.setAttribute("data-role", "phase");
    left.appendChild(phase);
    const bytes = el("span", null, "");
    bytes.setAttribute("data-role", "bytes");
    left.appendChild(bytes);
    meta.appendChild(left);
    const pct = el("span", null, "0%");
    pct.setAttribute("data-role", "percent");
    meta.appendChild(pct);
    progress.appendChild(meta);
    const track = el("div", "progress__track");
    const bar = el("div", "progress__bar");
    bar.setAttribute("data-role", "bar");
    track.appendChild(bar);
    progress.appendChild(track);
    card.appendChild(progress);

    const errorHost = el("div", "");
    errorHost.setAttribute("data-role", "error");
    card.appendChild(errorHost);
  }

  function buildActions(host, task) {
    if (task.status === "queued" || task.status === "running") {
      host.appendChild(actionButton("cancel", "Cancel", "x", "ghost"));
      return;
    }
    if (task.status === "completed") {
      host.appendChild(actionButton("open-file", "Open File", "file-play", "ghost"));
      host.appendChild(actionButton("open-folder", "Open Folder", "folder-open", "ghost"));
      host.appendChild(actionButton("again", "Download Again", "rotate-ccw", "ghost"));
      host.appendChild(actionButton("remove", "", "x", "ghost", true));
      return;
    }
    if (task.status === "failed" && task.error && task.error.code === "file_exists") {
      host.appendChild(actionButton("resolve-rename", "Keep both", "copy-plus", "ghost"));
      host.appendChild(actionButton("resolve-overwrite", "Overwrite", "replace", "danger"));
      host.appendChild(actionButton("remove", "Cancel", "x", "ghost"));
      return;
    }
    if (task.status === "failed") {
      const retryable = ["merge_failed", "verification_failed", "reencode_failed"];
      if (task.temp_dir && task.error && retryable.includes(task.error.code)) {
        host.appendChild(actionButton("retry-merge", "Retry merge", "refresh-cw", "ghost"));
      }
      if (task.temp_dir) host.appendChild(actionButton("cleanup", "Clean up", "trash-2", "ghost"));
      host.appendChild(actionButton("again", "Download Again", "rotate-ccw", "ghost"));
      host.appendChild(actionButton("remove", "", "x", "ghost", true));
      return;
    }
    if (task.status === "cancelled") {
      if (task.temp_dir) host.appendChild(actionButton("cleanup", "Clean up", "trash-2", "ghost"));
      host.appendChild(actionButton("again", "Download Again", "rotate-ccw", "ghost"));
      host.appendChild(actionButton("remove", "", "x", "ghost", true));
    }
  }

  function actionButton(action, label, iconName, variant, iconOnly) {
    const button = el("button", `btn btn--${variant || "ghost"} btn--sm`);
    button.type = "button";
    button.dataset.action = action;
    if (iconOnly) button.setAttribute("aria-label", "Remove from list");
    button.appendChild(A.icon(iconName));
    if (label) button.appendChild(document.createTextNode(` ${label}`));
    return button;
  }

  async function onTaskAction(event) {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const card = button.closest(".task");
    if (!card) return;
    const taskId = card.dataset.taskId;
    const task = state.tasks.get(taskId);
    if (!task) return;
    const action = button.dataset.action;

    if (action === "cancel") {
      try {
        await A.api(`/api/downloads/${taskId}/cancel`, { method: "POST", body: {} });
      } catch (err) {
        A.toast(err.message, "error");
      }
    } else if (action === "open-file" || action === "open-folder") {
      try {
        await A.api("/api/open", { method: "POST", body: { task_id: taskId, target: action === "open-file" ? "file" : "folder" } });
      } catch (err) {
        A.toast(err.message, "error");
      }
    } else if (action === "resolve-rename" || action === "resolve-overwrite") {
      try {
        const policy = action === "resolve-rename" ? "rename" : "overwrite";
        const data = await A.api(`/api/downloads/${taskId}/resolve`, { method: "POST", body: { policy } });
        state.tasks.set(taskId, data.task);
        renderTask(data.task);
        subscribe(taskId);
        A.toast("Finishing the download…", "ok");
      } catch (err) {
        A.toast(err.message, "error");
      }
    } else if (action === "retry-merge") {
      try {
        const data = await A.api(`/api/downloads/${taskId}/retry-merge`, { method: "POST", body: {} });
        state.tasks.set(taskId, data.task);
        renderTask(data.task);
        subscribe(taskId);
        A.toast("Re-verifying and moving the file…", "ok");
      } catch (err) {
        A.toast(err.message, "error");
      }
    } else if (action === "cleanup") {
      try {
        await A.api(`/api/downloads/${taskId}/cleanup`, { method: "POST", body: {} });
        A.toast("Temporary files removed.", "ok");
      } catch (err) {
        A.toast(err.message, "error");
      }
    } else if (action === "remove") {
      try {
        await A.api(`/api/downloads/${taskId}`, { method: "DELETE" });
        card.remove();
        state.tasks.delete(taskId);
        const source = state.sources.get(taskId);
        if (source) source.close();
        state.sources.delete(taskId);
        state.order = state.order.filter((id) => id !== taskId);
        updateTaskCount();
      } catch (err) {
        A.toast(err.message, "error");
      }
    } else if (action === "again") {
      try {
        const data = await A.api("/api/downloads", {
          method: "POST",
          body: {
            url: task.url,
            dest_dir: task.dest_dir || state.destDir,
            ...(task.options || {}),
            overwrite_policy: "rename",
          },
        });
        state.tasks.set(data.task.id, data.task);
        state.order.unshift(data.task.id);
        renderTask(data.task);
        subscribe(data.task.id);
        A.toast("Download restarted.", "ok");
      } catch (err) {
        A.toast(err.message, "error");
      }
    }
  }

  function updateTaskCount() {
    const tasks = [...state.tasks.values()];
    const active = tasks.filter((task) => !isTerminal(task.status)).length;
    $("task-count").textContent = active ? `${active} active · ${tasks.length} total` : `${tasks.length} task${tasks.length === 1 ? "" : "s"}`;
    $("tasks-empty").hidden = tasks.length > 0;
  }

  document.addEventListener("DOMContentLoaded", init);
})();
