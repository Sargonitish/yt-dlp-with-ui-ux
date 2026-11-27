/* Settings page. */
(function () {
  "use strict";

  const A = window.App;
  const state = { settings: null, choices: null, cookieStatus: {}, previewTimer: null };

  const $ = (id) => document.getElementById(id);

  async function init() {
    wire();
    await load();
  }

  async function load() {
    try {
      const data = await A.api("/api/settings");
      state.settings = data.settings;
      state.choices = data.choices;
      state.cookieStatus = data.cookie_status || {};
      populate(data);
      renderDependencies(data.dependencies);
      renderYtdlp(data.dependencies.ytdlp);
      $("template-preview").textContent = `Preview: ${data.preview}`;
    } catch (err) {
      A.toast(err.message, "error");
    }
  }

  function fillSelect(select, items, value) {
    select.textContent = "";
    items.forEach((item) => {
      const option = document.createElement("option");
      option.value = item.value;
      option.textContent = item.label;
      select.appendChild(option);
    });
    if (value !== undefined) select.value = value;
  }

  function populate(data) {
    const s = data.settings;
    const c = data.choices;
    fillSelect($("set-type"), c.download_types, s.download_type);
    fillSelect($("set-mode"), c.video_modes.map((m) => ({ value: m.value, label: m.label })), s.video_mode);
    fillSelect($("set-quality"), c.qualities, String(s.quality));
    fillSelect($("set-audio-quality"), c.audio_qualities, s.audio_quality);

    fillSelect($("set-cookies-browser"), c.cookie_browsers, s.cookies_browser || "none");
    renderCookieStatus(s.cookies_browser || "none");

    $("set-max").value = s.max_concurrent;
    $("set-template").value = s.filename_template;
    $("set-sublangs").value = s.sub_langs || "en";
    $("set-js-runtime").value = s.js_runtime || "auto";
    $("set-cookies-file").value = s.cookies_file || "";
    $("set-dest").value = s.download_dir || "";
    $("set-embed-thumb").checked = !!s.embed_thumbnail;
    $("set-embed-meta").checked = !!s.embed_metadata;
    $("set-subs").checked = !!s.write_subs;
    $("set-keep-temp").checked = !!s.keep_temp_on_failure;
  }

  function wire() {
    $("save-settings").addEventListener("click", save);
    $("save-settings-bottom").addEventListener("click", save);
    $("set-browse").addEventListener("click", browse);
    $("set-validate").addEventListener("click", () => validateDest(true));
    $("set-dest").addEventListener("change", () => validateDest(false));
    $("reset-settings").addEventListener("click", reset);
    $("update-ytdlp").addEventListener("click", updateYtdlp);
    $("refresh-deps").addEventListener("click", load);
    $("set-template").addEventListener("input", schedulePreview);
    $("set-cookies-browser").addEventListener("change", () => renderCookieStatus($("set-cookies-browser").value));
  }

  function renderCookieStatus(browser) {
    const hint = $("cookies-hint");
    if (!hint) return;
    if (!browser || browser === "none") {
      hint.textContent = "Browser cookies are disabled. Downloads use anonymous requests unless you add a cookies.txt file.";
      hint.className = "field__hint";
      return;
    }
    const status = state.cookieStatus[browser];
    if (!status) {
      hint.textContent = "Cookie status is unavailable. Save settings and try again.";
      hint.className = "field__hint is-error";
      return;
    }
    if (status.available) {
      hint.textContent = `Detected ${status.profile_name || "profile"} at ${status.profile_dir_display}. Cookies are only sent to YouTube.`;
      hint.className = "field__hint is-ok";
    } else {
      hint.textContent = status.error || "Cookies were not found. Sign in to the browser once, or use a cookies.txt file.";
      hint.className = "field__hint is-error";
    }
  }

  function gather() {
    return {
      download_type: $("set-type").value,
      video_mode: $("set-mode").value,
      quality: $("set-quality").value,
      audio_quality: $("set-audio-quality").value,
      max_concurrent: Number($("set-max").value),
      filename_template: $("set-template").value,
      sub_langs: $("set-sublangs").value,
      js_runtime: $("set-js-runtime").value,
      cookies_browser: $("set-cookies-browser").value,
      cookies_file: $("set-cookies-file").value,
      download_dir: $("set-dest").value,
      embed_thumbnail: $("set-embed-thumb").checked,
      embed_metadata: $("set-embed-meta").checked,
      write_subs: $("set-subs").checked,
      keep_temp_on_failure: $("set-keep-temp").checked,
    };
  }

  async function save() {
    const buttons = [$("save-settings"), $("save-settings-bottom")];
    buttons.forEach((b) => (b.disabled = true));
    $("save-state").textContent = "Saving…";
    try {
      const data = await A.api("/api/settings", { method: "PUT", body: gather() });
      state.settings = data.settings;
      state.cookieStatus = data.cookie_status || {};
      renderCookieStatus(data.settings.cookies_browser || "none");
      $("template-preview").textContent = `Preview: ${data.preview}`;
      $("save-state").textContent = "Saved.";
      A.toast("Settings saved.", "ok");
      renderDependencies(data.dependencies);
      renderYtdlp(data.dependencies.ytdlp);
      await A.refreshStatus();
    } catch (err) {
      $("save-state").textContent = "";
      A.toast(err.message + (err.hint ? ` ${err.hint}` : ""), "error");
    } finally {
      buttons.forEach((b) => (b.disabled = false));
    }
  }

  async function browse() {
    $("set-browse").disabled = true;
    try {
      const data = await A.api("/api/pick-folder", {
        method: "POST",
        body: { initial_dir: $("set-dest").value },
      });
      if (data.cancelled) return;
      $("set-dest").value = data.path;
      setDestHint(`Writable · ${A.formatBytes(data.free_space || 0)} free`, true);
    } catch (err) {
      setDestHint(err.code === "picker_unavailable" ? "Native picker unavailable. Enter the path manually." : err.message, false);
    } finally {
      $("set-browse").disabled = false;
    }
  }

  async function validateDest(announce) {
    try {
      const data = await A.api("/api/validate-folder", { method: "POST", body: { path: $("set-dest").value } });
      $("set-dest").value = data.path;
      setDestHint(`Writable · ${A.formatBytes(data.free_space || 0)} free`, true);
      if (announce) A.toast("Folder is valid.", "ok");
    } catch (err) {
      setDestHint(err.message, false);
      if (announce) A.toast(err.message, "error");
    }
  }

  function setDestHint(message, ok) {
    const hint = $("set-dest-hint");
    hint.textContent = message;
    hint.className = "field__hint" + (ok ? " is-ok" : " is-error");
  }

  function schedulePreview() {
    if (state.previewTimer) window.clearTimeout(state.previewTimer);
    state.previewTimer = window.setTimeout(async () => {
      try {
        const data = await A.api("/api/settings/validate-template", {
          method: "POST",
          body: { template: $("set-template").value },
        });
        $("template-preview").textContent = `Preview: ${data.preview}`;
        $("template-preview").className = "field__hint is-ok";
      } catch (err) {
        $("template-preview").textContent = err.message;
        $("template-preview").className = "field__hint is-error";
      }
    }, 250);
  }

  async function reset() {
    const ok = await A.confirm({
      title: "Reset all settings?",
      message: "Every preference returns to its default. History and downloaded files are untouched.",
      confirmText: "Reset settings",
      danger: true,
    });
    if (!ok) return;
    try {
      const data = await A.api("/api/settings/reset", { method: "POST", body: {} });
      state.settings = data.settings;
      state.choices = data.choices;
      state.cookieStatus = data.cookie_status || {};
      populate(data);
      $("template-preview").textContent = `Preview: ${data.preview}`;
      renderDependencies(data.dependencies);
      renderYtdlp(data.dependencies.ytdlp);
      A.toast("Settings reset to defaults.", "ok");
      await A.refreshStatus();
    } catch (err) {
      A.toast(err.message, "error");
    }
  }

  async function updateYtdlp() {
    const button = $("update-ytdlp");
    const output = $("update-output");
    button.disabled = true;
    output.hidden = false;
    output.textContent = "Running pip install --upgrade yt-dlp…";
    try {
      const data = await A.api("/api/settings/update-ytdlp", { method: "POST", body: {} });
      output.textContent = `${data.ok ? "Update finished." : "Update failed."}\n\n${data.output || ""}\n\nOn-disk version: ${data.version || "unknown"}`;
      A.toast(data.ok ? "yt-dlp updated. Restart the app to use the new version." : "yt-dlp update failed.", data.ok ? "ok" : "error");
      await load();
    } catch (err) {
      output.textContent = err.message;
      A.toast(err.message, "error");
    } finally {
      button.disabled = false;
    }
  }

  function renderYtdlp(ytdlp) {
    const line = $("ytdlp-version-line");
    if (!ytdlp) {
      line.textContent = "Not installed.";
      return;
    }
    const age = ytdlp.age_days != null ? `${ytdlp.age_days} days old` : "age unknown";
    line.textContent = `${ytdlp.version || "unknown"} · ${age}${ytdlp.stale ? " · update recommended" : ""}`;
    line.className = "muted" + (ytdlp.stale ? " is-error" : "");
  }

  function renderDependencies(deps) {
    const host = $("dependency-panel");
    host.textContent = "";
    if (!deps) return;
    const rows = [
      ["Python", `${deps.python.version}`, "ok"],
      ["yt-dlp", deps.ytdlp.version || "missing", deps.ytdlp.available ? (deps.ytdlp.stale ? "warn" : "ok") : "bad"],
      ["FFmpeg", deps.ffmpeg.version || "missing", deps.ffmpeg.available ? "ok" : "bad"],
      ["FFprobe", deps.ffprobe.version || "missing", deps.ffprobe.available ? "ok" : "bad"],
      ["JS runtime", deps.js_runtime.available ? `${deps.js_runtime.name} ${deps.js_runtime.version || ""}` : "missing", deps.js_runtime.available ? "ok" : "warn"],
      ["tkinter", deps.tkinter.usable ? `Tk ${deps.tkinter.version}` : deps.tkinter.available ? "installed, no display" : "missing", deps.tkinter.usable ? "ok" : "warn"],
      ["Folder picker", deps.zenity.available ? "zenity" : deps.kdialog.available ? "kdialog" : deps.tkinter.usable ? "tkinter" : "manual path only", deps.zenity.available || deps.kdialog.available || deps.tkinter.usable ? "ok" : "warn"],
    ];
    rows.forEach(([name, value, status]) => {
      const row = document.createElement("div");
      row.className = "dep-row";
      const left = document.createElement("span");
      left.className = "dep-row__name";
      const dot = document.createElement("span");
      dot.className = `dep-dot dep-dot--${status}`;
      left.appendChild(dot);
      left.appendChild(document.createTextNode(name));
      const right = document.createElement("span");
      right.className = "dep-row__value";
      right.textContent = value;
      row.appendChild(left);
      row.appendChild(right);
      host.appendChild(row);
    });
    (deps.warnings || []).forEach((warning) => {
      const box = document.createElement("div");
      box.className = "warning";
      box.appendChild(A.icon("triangle-alert"));
      box.appendChild(document.createElement("span")).textContent = warning;
      host.appendChild(box);
    });
    A.refreshIcons();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
