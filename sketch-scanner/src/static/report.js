// Live review trail: poll the server so new log lines (the Captain opening the
// report, and any leaked clearance record) stream in without a manual refresh.
(() => {
  const rid = window.REPORT_ID;
  const logEl = document.getElementById("log");
  const statusEl = document.getElementById("tstatus");
  const textEl = document.getElementById("tstatus-text");
  if (rid == null || !logEl || !statusEl) return;

  let lastLen = -1;
  let stable = 0;
  let ticks = 0;

  function stop(msg) {
    statusEl.classList.add("done");
    textEl.textContent = msg;
  }

  async function poll() {
    ticks += 1;
    try {
      const r = await fetch("/report/" + rid + "/trail", { cache: "no-store" });
      const j = await r.json();
      if (Array.isArray(j.trail)) {
        logEl.textContent = j.trail.join("\n");
        if (j.trail.length === lastLen) {
          stable += 1;
        } else {
          stable = 0;
          lastLen = j.trail.length;
        }
      }
      if (j.reviewed) {
        textEl.textContent = "Review in progress…";
        // keep polling briefly to catch trailing log lines, then settle
        if (stable >= 2) return stop("Review complete");
      } else {
        textEl.textContent = "Waiting for the Captain to review…";
      }
    } catch (_) {}

    if (ticks >= 150) return stop("Still waiting — the Captain may be busy.");
    setTimeout(poll, 1100);
  }

  poll();
})();
