/* Shared helpers: API client, toasts, modals, formatting, status. */
(function () {
  "use strict";

  const token = document.querySelector('meta[name="session-token"]')?.content || "";
  const appVersion = document.querySelector('meta[name="app-version"]')?.content || "";

  async function api(path, options = {}) {
    const { method = "GET", body, headers = {}, signal } = options;
    const opts = {
      method,
      headers: { "X-Session-Token": token, ...headers },
      cache: "no-store",
      signal,
    };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(path, opts);
    let data = null;
    try {
      data = await res.json();
    } catch (_err) {
      data = null;
    }
    if (!res.ok || (data && data.ok === false)) {
      const info = (data && data.error) || {};
      const error = new Error(info.message || `Request failed (HTTP ${res.status})`);
      error.status = res.status;
      error.code = info.code || "http_error";
      error.hint = info.hint || "";
      error.details = info.details || "";
      error.payload = data;
      throw error;
    }
    return data;
  }

  function icon(name, cls) {
    const i = document.createElement("i");
    i.setAttribute("data-lucide", name);
    if (cls) i.className = cls;
    return i;
  }

  function refreshIcons() {
    if (window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
  }

  function toast(message, type = "ok", timeout = 5200) {
    const host = document.getElementById("toasts");
    if (!host) return;
    const el = document.createElement("div");
    el.className = `toast toast--${type}`;
    const iconName = type === "error" ? "circle-alert" : type === "warn" ? "triangle-alert" : "circle-check";
    el.appendChild(icon(iconName));
    const text = document.createElement("div");
    text.textContent = message;
    el.appendChild(text);
    host.appendChild(el);
    refreshIcons();
    window.setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateX(12px)";
      window.setTimeout(() => el.remove(), 220);
    }, timeout);
  }

  /* ---------------------------------------------------------------- modals */
  function buildModal({ title, message, body, actions, wide }) {
    const backdrop = document.createElement("div");
    backdrop.className = "modal-backdrop";
    const modal = document.createElement("div");
    modal.className = "modal" + (wide ? " modal--wide" : "");
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");

    const heading = document.createElement("h2");
    heading.textContent = title;
    modal.appendChild(heading);

    if (message) {
      const p = document.createElement("p");
      p.textContent = message;
      modal.appendChild(p);
    }
    if (body) modal.appendChild(body);

    const footer = document.createElement("div");
    footer.className = "modal__actions";
    modal.appendChild(footer);
    backdrop.appendChild(modal);
    document.getElementById("modal-root").appendChild(backdrop);

    return new Promise((resolve) => {
      function close(value) {
        backdrop.remove();
        resolve(value);
      }
      (actions || [{ label: "Close", value: null, variant: "ghost" }]).forEach((action) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `btn btn--${action.variant || "ghost"}`;
        btn.textContent = action.label;
        btn.addEventListener("click", () => close(action.value));
        footer.appendChild(btn);
      });
      backdrop.addEventListener("click", (event) => {
        if (event.target === backdrop) close(null);
      });
      document.addEventListener(
        "keydown",
        function onKey(event) {
          if (event.key === "Escape") {
            document.removeEventListener("keydown", onKey);
            close(null);
          }
        },
        { once: true }
      );
      const first = footer.querySelector("button");
      if (first) first.focus();
    });
  }

  async function confirmDialog({ title, message, confirmText = "Confirm", cancelText = "Cancel", danger = false }) {
    const result = await buildModal({
      title,
      message,
      actions: [
        { label: cancelText, value: false, variant: "ghost" },
        { label: confirmText, value: true, variant: danger ? "danger" : "primary" },
      ],
    });
    return result === true;
  }

  async function choiceDialog({ title, message, options }) {
    return buildModal({
      title,
      message,
      actions: options.map((option) => ({
        label: option.label,
        value: option.value,
        variant: option.variant || "ghost",
      })),
    });
  }

  /* ------------------------------------------------------------ formatting */
  function formatBytes(bytes) {
    const value = Number(bytes);
    if (!Number.isFinite(value) || value <= 0) return "—";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let size = value;
    let index = 0;
    while (size >= 1024 && index < units.length - 1) {
      size /= 1024;
      index += 1;
    }
    return `${size.toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
  }

  function formatDuration(seconds) {
    const total = Math.round(Number(seconds));
    if (!Number.isFinite(total) || total < 0) return "—";
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function formatEta(seconds) {
    if (!seconds && seconds !== 0) return "—";
    if (seconds <= 0) return "now";
    if (seconds < 60) return `${Math.round(seconds)}s`;
    return formatDuration(seconds);
  }

  function formatSpeed(bytesPerSecond) {
    if (!bytesPerSecond) return "";
    return `${formatBytes(bytesPerSecond)}/s`;
  }

  function formatDate(epochSeconds) {
    if (!epochSeconds) return "—";
    try {
      return new Date(epochSeconds * 1000).toLocaleString(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch (_err) {
      return "—";
    }
  }

  function formatViews(views) {
    const n = Number(views);
    if (!Number.isFinite(n) || n <= 0) return "";
    if (n >= 1e9) return `${(n / 1e9).toFixed(1)}B views`;
    if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M views`;
    if (n >= 1e3) return `${(n / 1e3).toFixed(1)}K views`;
    return `${n} views`;
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function thumbUrl(id) {
    if (!id) return "";
    return `/api/thumb/${encodeURIComponent(id)}?token=${encodeURIComponent(token)}`;
  }

  /* --------------------------------------------------------- server status */
  let statusTimer = null;

  async function refreshStatus() {
    const statusEl = document.getElementById("server-status");
    const badge = document.getElementById("ytdlp-badge");
    try {
      const data = await api("/api/status");
      const deps = data.dependencies || {};
      const ytdlp = deps.ytdlp || {};
      if (statusEl) {
        statusEl.classList.add("is-online");
        statusEl.classList.remove("is-offline");
        const text = statusEl.querySelector(".server-status__text");
        if (text) text.textContent = "Online";
      }
      if (badge) {
        badge.textContent = ytdlp.version ? `yt-dlp ${ytdlp.version.split(".").slice(0, 3).join(".")}` : "yt-dlp missing";
        badge.title = ytdlp.stale
          ? `yt-dlp is ${ytdlp.age_days} days old — update it in Settings`
          : "Installed yt-dlp version";
        badge.style.color = ytdlp.stale ? "var(--warn)" : "";
      }
      window.App.status = data;
    } catch (_err) {
      if (statusEl) {
        statusEl.classList.remove("is-online");
        statusEl.classList.add("is-offline");
        const text = statusEl.querySelector(".server-status__text");
        if (text) text.textContent = "Offline";
      }
    }
  }

  function startStatusPolling() {
    refreshStatus();
    if (statusTimer) window.clearInterval(statusTimer);
    statusTimer = window.setInterval(refreshStatus, 15000);
  }

  /* ----------------------------------------------------------- legal modal */
  function initLegalModal() {
    const modal = document.getElementById("legal-modal");
    if (!modal) return;
    const accepted = document.body.dataset.legalAck === "1";
    if (!accepted) modal.hidden = false;
    const accept = document.getElementById("legal-accept");
    if (accept) {
      accept.addEventListener("click", async () => {
        try {
          await api("/api/legal/ack", { method: "POST", body: {} });
          document.body.dataset.legalAck = "1";
        } catch (_err) {
          /* still dismiss locally */
        }
        modal.hidden = true;
      });
    }
  }

  window.App = {
    token,
    appVersion,
    api,
    icon,
    refreshIcons,
    toast,
    confirm: confirmDialog,
    choice: choiceDialog,
    modal: buildModal,
    formatBytes,
    formatDuration,
    formatEta,
    formatSpeed,
    formatDate,
    formatViews,
    escapeHtml,
    thumbUrl,
    refreshStatus,
    status: null,
  };

  document.addEventListener("DOMContentLoaded", () => {
    refreshIcons();
    initLegalModal();
    startStatusPolling();
  });
})();
