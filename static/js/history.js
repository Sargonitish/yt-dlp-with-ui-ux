/* History page. */
(function () {
  "use strict";

  const A = window.App;
  const state = { entries: [] };
  const $ = (id) => document.getElementById(id);

  async function init() {
    $("refresh-history").addEventListener("click", load);
    $("history-filter").addEventListener("change", render);
    $("history-list").addEventListener("click", onAction);
    await load();
  }

  async function load() {
    const button = $("refresh-history");
    button.disabled = true;
    try {
      const data = await A.api("/api/history");
      state.entries = data.entries || [];
      render();
    } catch (err) {
      A.toast(err.message, "error");
    } finally {
      button.disabled = false;
    }
  }

  function render() {
    const filter = $("history-filter").value;
    const list = $("history-list");
    list.textContent = "";
    const entries = state.entries.filter((entry) => filter === "all" || entry.status === filter);
    $("history-empty").hidden = entries.length > 0;
    if (!entries.length) {
      $("history-empty").querySelector("p").textContent =
        state.entries.length ? "No entries match this filter." : "No history yet. Finished downloads appear here.";
      return;
    }
    entries.forEach((entry) => list.appendChild(renderEntry(entry)));
    A.refreshIcons();
  }

  function renderEntry(entry) {
    const item = document.createElement("article");
    item.className = "history-item";
    item.dataset.entryId = entry.id;

    const img = document.createElement("img");
    img.className = "history-item__thumb";
    img.alt = "";
    img.loading = "lazy";
    if (entry.video_id) img.src = A.thumbUrl(entry.video_id);
    item.appendChild(img);

    const body = document.createElement("div");
    body.className = "history-item__body";
    const title = document.createElement("div");
    title.className = "history-item__title";
    title.textContent = entry.title || "Untitled";
    title.title = entry.title || "";
    body.appendChild(title);

    const meta = document.createElement("div");
    meta.className = "history-item__meta";
    const status = document.createElement("span");
    const missing = entry.missing || (entry.status === "completed" && entry.path && entry.missing);
    const statusClass = missing ? "missing" : entry.status;
    status.className = `status-pill status-pill--${statusClass}`;
    status.textContent = missing ? "file missing" : entry.status;
    meta.appendChild(status);
    if (entry.finished_at || entry.created_at) meta.appendChild(span(A.formatDate(entry.finished_at || entry.created_at)));
    if (entry.resolution) meta.appendChild(span(entry.resolution));
    if (entry.codec) meta.appendChild(span(entry.codec));
    if (entry.container) meta.appendChild(span(entry.container.toUpperCase()));
    if (entry.size) meta.appendChild(span(A.formatBytes(entry.size)));
    body.appendChild(meta);

    if (entry.path) {
      const path = document.createElement("div");
      path.className = "history-item__path";
      path.textContent = entry.path;
      path.title = entry.path;
      body.appendChild(path);
    }
    if (entry.status === "failed" && entry.error) {
      const error = document.createElement("div");
      error.className = "history-item__path";
      error.textContent = entry.error;
      body.appendChild(error);
    }
    item.appendChild(body);

    const actions = document.createElement("div");
    actions.className = "history-item__actions";
    if (entry.path && !entry.missing) {
      actions.appendChild(button("open-file", "Open File", "file-play"));
      actions.appendChild(button("open-folder", "Open Folder", "folder-open"));
    }
    if (entry.path) actions.appendChild(button("delete-file", "Delete file", "trash-2", "danger"));
    actions.appendChild(button("remove-entry", "Remove", "x"));
    item.appendChild(actions);

    return item;
  }

  function span(text) {
    const node = document.createElement("span");
    node.textContent = text;
    return node;
  }

  function button(action, label, iconName, variant) {
    const node = document.createElement("button");
    node.type = "button";
    node.className = `btn btn--${variant || "ghost"} btn--sm`;
    node.dataset.action = action;
    node.appendChild(A.icon(iconName));
    node.appendChild(document.createTextNode(` ${label}`));
    return node;
  }

  async function onAction(event) {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const item = button.closest(".history-item");
    const entryId = item.dataset.entryId;
    const entry = state.entries.find((e) => e.id === entryId);
    if (!entry) return;
    const action = button.dataset.action;

    try {
      if (action === "open-file" || action === "open-folder") {
        await A.api(`/api/history/${entryId}/open`, {
          method: "POST",
          body: { target: action === "open-file" ? "file" : "folder" },
        });
      } else if (action === "remove-entry") {
        await A.api(`/api/history/${entryId}`, { method: "DELETE" });
        state.entries = state.entries.filter((e) => e.id !== entryId);
        render();
        A.toast("Entry removed. The file was not deleted.", "ok");
      } else if (action === "delete-file") {
        const ok = await A.confirm({
          title: "Delete file from disk?",
          message: `This permanently deletes "${entry.path}" from your computer. This cannot be undone.`,
          confirmText: "Delete file",
          danger: true,
        });
        if (!ok) return;
        await A.api(`/api/history/${entryId}/delete-file`, { method: "POST", body: { confirm: true } });
        state.entries = state.entries.filter((e) => e.id !== entryId);
        render();
        A.toast("File deleted.", "ok");
      }
    } catch (err) {
      A.toast(err.message, "error");
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
