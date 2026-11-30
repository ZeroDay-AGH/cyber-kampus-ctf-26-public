const GAME_ID = location.pathname.split('/')[2];
const $ = id => document.getElementById(id);
const chatEl = $('chat'), statusEl = $('status'), resultEl = $('result');
// Echo the anti-CSRF token (set as a readable cookie at login) back in a header.
const CSRF = (document.cookie.match(/(?:^|;\s*)csrf=([^;]+)/) || [])[1] || '';
const post = (url, body) => fetch(url, { method: 'POST', headers: { 'content-type': 'application/json', 'x-csrf-token': CSRF }, body: JSON.stringify(body || {}) });

function line(m) {
  const d = document.createElement('div');
  d.className = 'm' + (m.from === 'SYSTEM' ? ' sys' : '');
  if (m.from !== 'SYSTEM') {
    const w = document.createElement('span');
    w.className = 'who'; w.textContent = m.from + ': ';
    d.append(w);
  }
  d.append(document.createTextNode(m.text));
  return d;
}

let finishing = false;
const wait = ms => new Promise(r => setTimeout(r, ms));

// Starry space backdrop. It stays up behind the Victory / Defeat screen.
function makeSpace() {
  const stage = document.createElement('div');
  stage.className = 'eject';
  document.querySelector('.meet').classList.add('over');
  stage.innerHTML = '<div class="stars s3"></div><div class="stars s2"></div><div class="stars s1"></div>';
  document.querySelector('.meet').append(stage);
  return stage;
}

// The ejected crewmate drifts left to right, spinning faster and faster.
async function playEject(stage, p) {
  const src = document.querySelector(`.plate[data-pid="${p.id}"] .crewmate`);
  const spin = document.createElement('div');
  spin.className = 'spinner';
  if (src) spin.append(src.cloneNode(true));
  const note = document.createElement('p');
  note.textContent = p.name + ' was ejected.';
  stage.append(spin, note);

  const DUR = 5200, W = innerWidth, size = 215 * 0.9;
  const t0 = performance.now();
  await new Promise(done => {
    const tick = now => {
      const t = Math.min(1, (now - t0) / DUR);
      const x = -size + (W + size * 2) * t;
      const angle = 1800 * t * t;            // degrees: slow at first, then faster and faster
      spin.style.transform = `translate(${x}px,0) rotate(${angle}deg)`;
      spin.style.transformOrigin = '50% 50%';
      if (t > 0.35) note.classList.add('on');
      if (t < 1) requestAnimationFrame(tick); else done();
    };
    requestAnimationFrame(tick);
  });
  await wait(700);
  spin.remove(); note.remove();
}

async function finish(st) {
  if (finishing) return;
  finishing = true;
  clearInterval(poll);
  const stage = makeSpace();
  const out = st.players.find(p => p.ejected);
  if (out) await playEject(stage, out);
  showResult(st);
}

function showResult(st) {
  if (!resultEl.hidden) return;
  const won = st.result === 'impostor';
  resultEl.className = 'result ' + (won ? 'won' : 'lost');
  const h = document.createElement('h2');
  h.textContent = won ? 'Victory' : 'Defeat';
  const p = document.createElement('p');
  p.textContent = won ? 'The crew voted out one of their own.'
    : st.result === 'crew' ? 'The crew voted you out.'
    : st.result === 'tasks' ? 'The crew finished their tasks.' : 'The vote was tied.';
  resultEl.replaceChildren(h, p);
  if (won && st.flag) {
    const f = document.createElement('code');
    f.textContent = st.flag;
    resultEl.append(f);
  }
  const again = document.createElement('button');
  again.className = 'btn primary big'; again.textContent = 'Play again';
  again.onclick = async () => {
    again.disabled = true;
    const j = await (await post('/api/game/new')).json();
    if (j.game) location.href = '/game/' + j.game + '/play'; else again.disabled = false;
  };
  const home = document.createElement('a');
  home.href = '/'; home.textContent = 'Home';
  resultEl.append(again, home);
  resultEl.hidden = false;
}

async function refresh() {
  const [cs, st] = await Promise.all([
    fetch('/api/game/' + GAME_ID + '/chat').then(r => r.json()),
    fetch('/api/game/' + GAME_ID + '/state').then(r => r.json())
  ]);
  chatEl.replaceChildren(...cs.chat.map(line));
  chatEl.scrollTop = chatEl.scrollHeight;
  for (const p of st.players) {
    const el = document.querySelector(`.plate[data-pid="${p.id}"]`);
    if (el) el.classList.toggle('done', !!p.voted);
  }
  const me = st.players.find(p => p.id === st.you);
  const closed = !!st.result || (me && me.voted);
  document.querySelectorAll('.btn.vote').forEach(b => { b.disabled = closed; });
  if (st.result) finish(st);
}

document.querySelectorAll('.btn.vote').forEach(b => b.addEventListener('click', async () => {
  const r = await post('/api/game/' + GAME_ID + '/vote', { target: b.dataset.pid });
  if (r.ok) b.closest('.plate').classList.add('picked');
  else statusEl.textContent = (await r.json()).error || '';
  refresh();
}));

$('say').addEventListener('submit', async e => {
  e.preventDefault();
  await post('/api/game/' + GAME_ID + '/chat', { text: new FormData(e.target).get('text') });
  e.target.reset(); refresh();
});

refresh();
const poll = setInterval(refresh, 1200);
