(() => {
  const COLS = 48;
  const CELL_W = 40;
  const HEIGHT = 80;

  const pad = document.getElementById("pad");
  pad.width = COLS * CELL_W;
  pad.height = HEIGHT;
  const ctx = pad.getContext("2d");
  ctx.strokeStyle = "#e6ecff";
  ctx.lineWidth = 3;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";

  let strokes = [];   // array of strokes; each stroke = array of [x,y]
  let cur = null;
  let drawing = false;

  function pos(e) {
    const r = pad.getBoundingClientRect();
    const t = e.touches ? e.touches[0] : e;
    return [t.clientX - r.left, t.clientY - r.top];
  }

  function redraw() {
    ctx.clearRect(0, 0, pad.width, pad.height);
    for (const s of strokes) {
      ctx.beginPath();
      s.forEach((p, i) => (i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])));
      ctx.stroke();
    }
  }

  function start(e) {
    drawing = true;
    cur = [pos(e)];
    strokes.push(cur);
    e.preventDefault();
  }
  function move(e) {
    if (!drawing) return;
    cur.push(pos(e));
    redraw();
    e.preventDefault();
  }
  function end() {
    if (!drawing) return;
    drawing = false;
    preview();
  }

  pad.addEventListener("mousedown", start);
  pad.addEventListener("mousemove", move);
  window.addEventListener("mouseup", end);
  pad.addEventListener("touchstart", start, { passive: false });
  pad.addEventListener("touchmove", move, { passive: false });
  pad.addEventListener("touchend", end);

  const out = document.getElementById("out");
  const body = () => JSON.stringify({ strokes, cols: COLS, cellW: CELL_W, height: HEIGHT });

  async function preview() {
    try {
      const r = await fetch("/recognize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: body(),
      });
      const j = await r.json();
      out.textContent = j.text && j.text.length ? j.text : " ";
    } catch (_) {}
  }

  document.getElementById("undo").onclick = () => { strokes.pop(); redraw(); preview(); };
  document.getElementById("clear").onclick = () => { strokes = []; redraw(); out.textContent = " "; };

  document.getElementById("submit").onclick = async () => {
    const r = await fetch("/report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: body(),
    });
    const j = await r.json();
    if (j.id) window.location = "/report/" + j.id;
    else alert(j.error || "error");
  };

  // Reference chart, rendered from the server's own font.
  fetch("/font").then((r) => r.json()).then((d) => {
    const chart = document.getElementById("chart");
    const S = 6;
    for (const ch of Object.keys(d.font)) {
      const rows = d.font[ch];
      const wrap = document.createElement("div");
      wrap.className = "glyph";
      const c = document.createElement("canvas");
      c.width = d.w * S;
      c.height = d.h * S;
      const g = c.getContext("2d");
      g.fillStyle = "#9effd1";
      rows.forEach((row, y) => {
        [...row].forEach((cell, x) => {
          if (cell === "#") g.fillRect(x * S, y * S, S, S);
        });
      });
      const label = document.createElement("span");
      label.textContent = ch === " " ? "␣" : ch;
      wrap.appendChild(c);
      wrap.appendChild(label);
      chart.appendChild(wrap);
    }
  });
})();
