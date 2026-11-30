// Step 1, browser variant: paste into the DevTools console on the panel page.
// The browser already decodes the ROM to compute the CPU's memory: memory
// cell --__1m<addr> on .rom holds the byte at <addr>; the ROM starts at 0x100
// and its length is the highest --bus(i) index referenced in style[data-cpu].
const cpuCss = document.querySelector('style[data-cpu]').textContent;
const size = 1 + Math.max(...Array.from(cpuCss.matchAll(/--__1m\d+: --bus\((\d+)\);/g), m => Number(m[1])));
const rom = getComputedStyle(document.querySelector('.rom'));
const bytes = Uint8Array.from({length: size}, (_, i) => Number(rom.getPropertyValue('--__1m' + (0x100 + i))));
const link = Object.assign(document.createElement('a'), {
  href: URL.createObjectURL(new Blob([bytes])), download: 'panel.com'});
link.click();
console.log(`panel.com: ${size} bytes (8086 16-bit, load at 0x100)`);
