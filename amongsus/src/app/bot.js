'use strict';
/*
 * The two crewmate "bots". Each one opens the voting screen in a real
 * headless browser, so every <img> on the page is actually fetched by the
 * bot's authenticated browser. After a short look, a crewmate — being
 * suspicious of the newcomer — votes for the Impostor.
 *
 * That default is what makes the game unwinnable *without* an exploit:
 * crew always ejects the Impostor. If a crafted profile-picture *filename*
 * makes the bot's browser fire a cross-request GET vote first, the later
 * default vote is rejected ("already voted").
 */

let puppeteer;
try { puppeteer = require('puppeteer'); } catch { puppeteer = null; }

const LOOK_MS = Number(process.env.BOT_LOOK_MS || 6000);
let browserPromise = null;

// Global cap on concurrent headless browser contexts. Each live context costs
// ~80MiB, so without a ceiling a surge of simultaneous meetings (N games => 2*N
// contexts) spikes RAM unbounded. With the cap, memory tops out around
// ~400MiB + MAX_CONTEXTS*~80MiB and excess bots simply queue for a turn.
const MAX_CONTEXTS = Number(process.env.BOT_MAX_CONTEXTS || 8);
let activeContexts = 0;
const ctxWaiters = [];
function acquireContext() {
  if (activeContexts < MAX_CONTEXTS) { activeContexts++; return Promise.resolve(); }
  return new Promise(resolve => ctxWaiters.push(resolve));
}
function releaseContext() {
  activeContexts = Math.max(0, activeContexts - 1);
  if (ctxWaiters.length && activeContexts < MAX_CONTEXTS) { activeContexts++; ctxWaiters.shift()(); }
}

function getBrowser() {
  if (!browserPromise) {
    browserPromise = puppeteer.launch({
      headless: 'new',
      executablePath: process.env.PUPPETEER_EXECUTABLE_PATH || undefined,
      args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage', '--disable-gpu'],
    });
  }
  return browserPromise;
}

async function apiVote(origin, token, gameId, target) {
  try {
    await fetch(`${origin}/api/game/${gameId}/vote`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', cookie: `sid=${token}`, 'x-csrf-token': 'crew' },
      body: JSON.stringify({ target }),
    });
  } catch (e) { /* already voted / closed — fine */ }
}

async function getState(origin, token, gameId) {
  const r = await fetch(`${origin}/api/game/${gameId}/state`, { headers: { cookie: `sid=${token}` } });
  return r.json();
}

async function oneBot(g, bot, origin) {
  const impostorId = Object.keys(g.players).find(pid => g.players[pid].role === 'impostor');

  if (puppeteer) {
    await acquireContext();            // wait for a free slot under heavy load
    let ctx;
    try {
      const browser = await getBrowser();
      ctx = await browser.createBrowserContext();
      const u = new URL(origin);
      await ctx.setCookie({ name: 'sid', value: bot.token, domain: u.hostname, path: '/', httpOnly: true });
      const page = await ctx.newPage();
      page.on('console', m => console.log(`[bot ${bot.user.name}]`, m.text()));
      await page.goto(`${origin}/game/${g.id}/vote`, { waitUntil: 'networkidle2', timeout: 15000 });
      await new Promise(r => setTimeout(r, LOOK_MS)); // let any avatar finish doing its thing
    } catch (e) {
      console.error(`[bot ${bot.user.name}] nav error`, e.message);
    } finally {
      if (ctx) await ctx.close().catch(() => {});
      releaseContext();                // always release, even on throw — no deadlock
    }
  } else {
    // puppeteer unavailable (pure-API dev mode): still wait, no XSS can fire
    await new Promise(r => setTimeout(r, LOOK_MS));
  }

  // default crew behaviour: eject the Impostor — unless the bot already voted
  const st = await getState(origin, bot.token, g.id).catch(() => null);
  const already = st && st.players.find(p => p.id === bot.user.id && p.voted);
  if (!already) await apiVote(origin, bot.token, g.id, impostorId);
}

async function runMeeting(g, bots, origin) {
  await Promise.all(bots.map(b => oneBot(g, b, origin).catch(e => console.error('bot fail', e))));
}

module.exports = { runMeeting };
