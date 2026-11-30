const READER_W = 600;

const SLOT = { x: 222, y: 190 };
const WALLET = { x: 440, y: 420 };
const LCD_TEXT = {
  "Not enough reads. Try again.": "Too fast. Try again.",
  "Too many reads. Try again.": "Too slow. Try again.",
};

const $ = (id) => document.getElementById(id);
const scene = $("scene"), card = $("card"), lcd = $("lcd");
const ledRed = $("led-red"), ledGreen = $("led-green");

let state = "wallet";
let drag = null;

(function scribble() {
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  let d = "";
  const line = (x, y, w, h) => {
    d += `M${x} ${y}`;
    for (let cx = x; cx < x + w; cx += 5 + rnd() * 5) {
      d += ` q${2 + rnd() * 2} ${-(h * (0.4 + rnd()))} ${5 + rnd() * 3} ${rnd() * 2 - 1}`;
    }
  };
  line(26, 18, 70, 8);
  line(108, 18, 60, 8);
  for (let i = 0; i < 6; i++) line(108, 44 + i * 15, 40 + rnd() * 90, 5);
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", d);
  $("scribbles").appendChild(p);
})();

function moveCard(x, y) {
  card.style.transform = `translate(${x}px, ${y}px)`;
}
const cardAt = (rx) => moveCard(SLOT.x + rx, SLOT.y);
const cardToWallet = () => moveCard(WALLET.x, WALLET.y);
cardToWallet();

function show(msg, led) {
  lcd.textContent = msg.toUpperCase();
  lcd.removeAttribute("textLength");
  if (lcd.getComputedTextLength() > 480) {
    lcd.setAttribute("textLength", 480);
    lcd.setAttribute("lengthAdjust", "spacingAndGlyphs");
  }
  ledRed.classList.toggle("on", led === "red");
  ledGreen.classList.toggle("on", led === "green");
}

function takeCard() {
  if (state !== "wallet") return;
  state = "reader";
  card.classList.add("in-reader");
  cardAt(0);
  show("Please swipe card");
}
card.addEventListener("click", takeCard);
$("wallet").addEventListener("click", takeCard);
$("wallet-front").addEventListener("click", takeCard);

card.addEventListener("pointerdown", (e) => {
  if (state !== "reader" || drag) return;
  e.preventDefault();
  card.setPointerCapture(e.pointerId);
  card.classList.add("dragging");
  show("Please swipe card");
  drag = {
    id: e.pointerId,
    x0: e.clientX,
    t0: performance.now(),
    points: [{ x: 0, t: 0 }],
    attempt: fetch("/api/swipe/start", { method: "POST" })
      .then((r) => r.json())
      .then((j) => j.attempt)
      .catch(() => null),
  };
});

card.addEventListener("pointermove", (e) => {
  if (!drag || e.pointerId !== drag.id) return;
  const unit = scene.getScreenCTM().a;
  const x = Math.max(0, Math.min(READER_W, (e.clientX - drag.x0) / unit));
  const t = Math.round(performance.now() - drag.t0);
  if (t > drag.points[drag.points.length - 1].t) {
    drag.points.push({ x: Math.round(x * 10) / 10, t });
  }
  cardAt(x);
});

async function release(e) {
  if (!drag || e.pointerId !== drag.id) return;
  const d = drag;
  drag = null;
  state = "busy";
  card.classList.remove("dragging");

  const attempt = await d.attempt;
  let data = { ok: false, msg: "No connection. Contact CTF admin." };
  if (attempt) {
    try {
      const res = await fetch("/api/swipe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ attempt, points: d.points }),
      });
      data = await res.json();
    } catch {}
  }

  if (data.ok) {
    state = "done";
    show(data.msg, "green");
    setTimeout(() => { card.classList.remove("in-reader"); cardToWallet(); }, 700);
    setTimeout(() => {
      $("flag").textContent = data.flag;
      $("done").classList.add("show");
    }, 1400);
    return;
  }
  show(LCD_TEXT[data.msg] || data.msg, "red");
  cardAt(0);
  state = "reader";
}

card.addEventListener("pointerup", release);
card.addEventListener("pointercancel", release);
