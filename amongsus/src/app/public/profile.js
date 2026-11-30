const $ = id => document.getElementById(id);

$('pfpForm').addEventListener('submit', async e => {
  e.preventDefault();
  const r = await fetch('/api/pfp', { method: 'POST', body: new FormData(e.target) });
  if (r.ok) return location.reload();
  $('pfpMsg').textContent = (await r.json()).error;
});

$('pwForm').addEventListener('submit', async e => {
  e.preventDefault();
  const r = await fetch('/api/password', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify(Object.fromEntries(new FormData(e.target)))
  });
  $('pwMsg').textContent = r.ok ? 'Password changed' : (await r.json()).error;
  if (r.ok) e.target.reset();
});
