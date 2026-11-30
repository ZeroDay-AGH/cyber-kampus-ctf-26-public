const $ = id => document.getElementById(id);
const post = (url, body, method = 'POST') => fetch(url, {
  method, headers: { 'content-type': 'application/json' }, body: body ? JSON.stringify(body) : undefined
});
const say = t => { $('msg').textContent = t || ''; };

// ---- logged out
const form = $('auth');
if (form) {
  const go = async kind => {
    const r = await post('/api/' + kind, Object.fromEntries(new FormData(form)));
    if (r.ok) location.reload(); else say((await r.json()).error);
  };
  form.addEventListener('submit', e => { e.preventDefault(); go('login'); });
  $('register').addEventListener('click', () => { if (form.reportValidity()) go('register'); });
}

// ---- logged in
if ($('play')) {
  $('play').addEventListener('click', async e => {
    e.target.disabled = true;
    const j = await (await post('/api/game/new')).json();
    if (j.game) location.href = '/game/' + j.game + '/play';
    else { say(j.error); e.target.disabled = false; }
  });
  $('logout').addEventListener('click', async () => { await post('/api/logout'); location.href = '/'; });

  document.querySelectorAll('.swatch').forEach(sw => sw.addEventListener('click', async () => {
    const color = sw.dataset.color;
    if (!(await post('/api/color', { color })).ok) return;
    document.querySelectorAll('.swatch').forEach(s => s.classList.toggle('sel', s === sw));
    document.querySelector('#stand .crewmate').className = 'crewmate crew-' + color;
  }));

  $('hatFile').addEventListener('change', async e => {
    const fd = new FormData();
    fd.append('hat', e.target.files[0]);
    const r = await fetch('/api/hat', { method: 'POST', body: fd });
    if (r.ok) location.reload(); else say((await r.json()).error);
  });
  const clear = $('hatClear');
  if (clear) clear.addEventListener('click', async () => { await post('/api/hat', null, 'DELETE'); location.reload(); });
}
