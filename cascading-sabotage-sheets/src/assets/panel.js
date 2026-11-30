// Input transport and clock driver only. Authorization and decryption are
// 8086 code executed by the CSS.
"use strict";
const cpu = document.querySelector('.cpu');
const clock = document.querySelector('.clock');
const form = document.querySelector('form');
const progress = document.querySelector('.progress');
let phase = 0;
let steps = 0;
let running = false;
let scheduled = false;
clock.style.setProperty('--clock', '0', 'important');
progress.textContent = 'WAITING FOR CODE - PRESS ENTER';
form.addEventListener('submit', event => {
  event.preventDefault();
  if (running) return;
  const code = form.elements.code.value.toUpperCase();
  for (let i = 0; i < 16; i++) cpu.style.setProperty(`--crew-${i}`, code.charCodeAt(i) & 255);
  cpu.style.setProperty('--input-length', /^[\x00-\x7f]*$/.test(code) ? Math.min(code.length,255) : 0);
  cpu.style.setProperty('--arm', '1');
  form.elements.code.readOnly = true;
  // The checker starts from reset once armed, so the clock stays stopped
  // until then instead of spinning in the input loop.
  running = true;
  schedule();
});
// One 8086 instruction: four clock phases, each forcing a style recalculation.
function step() {
  for (let i = 0; i < 4; i++) {
    clock.style.setProperty('--clock', phase, 'important');
    phase = (phase + 1) % 4;
    getComputedStyle(cpu).getPropertyValue('--clock2');
  }
  steps++;
  const status = Number(getComputedStyle(cpu).getPropertyValue('--__1m1456'));
  return status === 2 || status === 3;
}
function report(done) {
  progress.textContent = done ? `DONE - ${steps} INSTRUCTIONS` :
    `CHECKING... ${steps} INSTRUCTIONS` + (document.hidden ? ' (TAB IN BACKGROUND, SLOWED DOWN)' : '');
}
// Visible tab: one instruction per animation frame. Background tab: browsers
// stop requestAnimationFrame entirely, so fall back to throttled timers and run
// a batch per wake-up; execution slows down but never freezes.
let generation = 0;
function run(budget, ticket) {
  if (ticket !== generation) return;  // superseded by a visibility change
  scheduled = false;
  const start = performance.now();
  let done = false;
  do { done = step(); } while (!done && performance.now() - start < budget);
  report(done);
  if (done) running = false; else schedule();
}
function schedule() {
  if (scheduled || !running) return;
  scheduled = true;
  const ticket = generation;
  if (document.hidden) setTimeout(() => run(500, ticket), 0);
  else requestAnimationFrame(() => run(0, ticket));
}
document.addEventListener('visibilitychange', () => {
  // Switch schedulers; a pending rAF in a hidden tab never fires.
  generation++;
  scheduled = false;
  schedule();
});
