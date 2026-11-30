/* SIE-1100 technician console. No dependencies, no build step. */
"use strict";

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

/* ------------------------------------------------------------------ utils */

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function bytes(n) {
  n = Number(n) || 0;
  if (n < 1024) return n + " B";
  if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KiB";
  return (n / (1024 * 1024)).toFixed(1) + " MiB";
}

function uptime(seconds) {
  seconds = Math.max(0, Number(seconds) || 0);
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  if (d) return d + "d " + h + "h " + m + "m";
  if (h) return h + "h " + m + "m " + s + "s";
  if (m) return m + "m " + s + "s";
  return s + "s";
}

function setMsg(el, text, kind) {
  if (!el) return;
  el.textContent = text || "";
  el.className = "msg" + (kind ? " " + kind : "");
}

/* -------------------------------------------------------------------- api */

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (res.status === 401) {
    setMsg($("#cfgmsg"), "Session expired - reload the page to sign in",
           "err");
    throw new Error("auth");
  }
  let body = null;
  try {
    body = await res.json();
  } catch (e) {
    body = { error: "bad response from appliance" };
  }
  if (!res.ok && !body.error) body.error = "HTTP " + res.status;
  return body;
}

/* ----------------------------------------------------------------- status */

let statusTimer = null;

async function loadStatus() {
  let s;
  try {
    s = await api("/api/status");
  } catch (e) {
    setPill($("#conn-pill"), "Offline", "pill-err");
    return;
  }
  if (s.error) {
    setPill($("#conn-pill"), "Error", "pill-err");
    return;
  }

  setPill($("#conn-pill"), "Online", "pill-ok");

  const id = s.identity || {};
  $("#f-model").textContent = id.model || "-";
  $("#f-serial").textContent = id.serial || "-";
  $("#f-firmware").textContent = id.firmware || "-";
  $("#f-uptime").textContent = uptime(s.uptime);
  $("#f-port").textContent = s.port || "-";
  $("#f-link").textContent = s.link || "-";
  $("#f-rx").textContent = bytes(s.rx_bytes);
  $("#f-tx").textContent = bytes(s.tx_bytes);

  $("#foot-model").textContent = id.model || "SIE-1100";
  $("#foot-fw").textContent = id.firmware || "-";
  $("#foot-serial").textContent = id.serial || "-";

  const up = s.port === "up";
  setPill($("#link-pill"), "Port " + (up ? "up" : "down"),
          up ? "pill-ok" : "pill-warn");

  const cfg = s.config || {};
  const f = $("#cfg");
  ["baud", "data_bits", "parity", "stop_bits", "buf_rx", "buf_tx"].forEach(
    (k) => {
      if (f.elements[k] && cfg[k] !== undefined) {
        f.elements[k].value = cfg[k];
      }
    });
  if (f.elements.port_enabled) {
    f.elements.port_enabled.checked = !!cfg.port_enabled;
  }

  /* The capture filter presets come from the appliance, so the console
   * never offers a filter the worker will not accept. */
  const presets = s.capture_filters;
  if (Array.isArray(presets) && presets.length) {
    const sel = $("#filter");
    const current = sel.value;
    sel.innerHTML = "";
    presets.forEach((name) => {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = FILTER_LABELS[name] || name;
      sel.appendChild(opt);
    });
    if (presets.indexOf(current) !== -1) sel.value = current;
  }
}

/* Human labels for the capture filter presets. */
const FILTER_LABELS = {
  all: "all packets",
  tcp: "TCP",
  udp: "UDP",
  icmp: "ICMP",
};

function setPill(el, text, cls) {
  if (!el) return;
  el.textContent = text;
  el.className = "pill " + cls;
}

/* ------------------------------------------------------------------- tabs */

$$(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    const name = tab.dataset.tab;
    $$(".tab").forEach((t) => {
      const on = t === tab;
      t.classList.toggle("is-active", on);
      t.setAttribute("aria-selected", on ? "true" : "false");
    });
    $$(".panel").forEach((p) => {
      p.classList.toggle("is-active", p.id === "panel-" + name);
    });
    if (name === "logs") loadLogs();
  });
});

/* ----------------------------------------------------------- configuration */

$("#cfg").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = ev.target;
  const payload = {
    baud: +f.elements.baud.value,
    data_bits: +f.elements.data_bits.value,
    parity: +f.elements.parity.value,
    stop_bits: +f.elements.stop_bits.value,
    buf_rx: +f.elements.buf_rx.value,
    buf_tx: +f.elements.buf_tx.value,
    port_enabled: f.elements.port_enabled.checked ? 1 : 0,
  };
  setMsg($("#cfgmsg"), "Applying...");
  const r = await api("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (r.error) {
    setMsg($("#cfgmsg"), "Error: " + r.error, "err");
  } else {
    setMsg($("#cfgmsg"), "Configuration applied", "ok");
  }
  loadStatus();
});

$("#revert").addEventListener("click", async () => {
  setMsg($("#cfgmsg"), "Reverting...");
  const r = await api("/api/config/revert", { method: "POST" });
  if (r.error) {
    setMsg($("#cfgmsg"), "Error: " + r.error, "err");
  } else {
    setMsg($("#cfgmsg"), "Reverted to factory defaults", "ok");
  }
  loadStatus();
});

$("#refresh-status").addEventListener("click", loadStatus);

/* --------------------------------------------------------- packet capture */

$("#capture-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const btn = $("#capture");
  const msg = $("#capturemsg");

  btn.disabled = true;
  setMsg(msg, "Capturing...");

  const payload = {
    iface: $("#iface").value.trim(),
    filter: $("#filter").value,
    count: +$("#count").value,
    snaplen: +$("#snaplen").value,
    timeout: +$("#timeout").value,
  };

  let response;
  try {
    response = await fetch("/api/diagnostics/capture", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (e) {
    btn.disabled = false;
    setMsg(msg, "Request failed", "err");
    return;
  }
  btn.disabled = false;

  if (response.status === 401) {
    setMsg(msg, "Session expired - reload the page to sign in", "err");
    return;
  }

  const contentType = response.headers.get("Content-Type") || "";
  if (contentType.includes("application/json")) {
    let result;
    try {
      result = await response.json();
    } catch (e) {
      setMsg(msg, "Bad response from appliance", "err");
      return;
    }
    setMsg(msg, "Error: " + (result.error || "Capture failed"), "err");
    return;
  }

  if (!response.ok) {
    setMsg(msg, "Capture failed (HTTP " + response.status + ")", "err");
    return;
  }

  let url;
  try {
    url = URL.createObjectURL(await response.blob());
  } catch (e) {
    setMsg(msg, "Could not download capture", "err");
    return;
  }
  const link = document.createElement("a");
  link.href = url;
  link.download = "sie-1100-capture.pcap";
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  setMsg(msg, "Capture downloaded", "ok");
});

/* ------------------------------------------------------------------- logs */

let logTimer = null;

async function loadLogs() {
  const msg = $("#logmsg");
  let r;
  try {
    r = await api("/api/logs");
  } catch (e) {
    setMsg(msg, "Could not read the logs", "err");
    return;
  }
  if (r.error) {
    setMsg(msg, "Error: " + r.error, "err");
    return;
  }
  const lines = r.logs || [];
  const view = $("#logview");
  const atBottom = view.scrollTop + view.clientHeight >= view.scrollHeight - 24;
  view.textContent = lines.join("\n");
  if (atBottom) view.scrollTop = view.scrollHeight;
  setMsg(msg, lines.length + " line" + (lines.length === 1 ? "" : "s"));
}

$("#refresh-logs").addEventListener("click", loadLogs);

$("#autolog").addEventListener("change", (ev) => {
  if (ev.target.checked) {
    if (!logTimer) logTimer = setInterval(loadLogs, 5000);
  } else if (logTimer) {
    clearInterval(logTimer);
    logTimer = null;
  }
});

/* ------------------------------------------------------------------- boot */

loadStatus();
statusTimer = setInterval(loadStatus, 10000);
