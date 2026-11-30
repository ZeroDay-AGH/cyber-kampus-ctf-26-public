// Step 1, browser variant for IDA: paste into the DevTools console on the panel page.
// Downloads panel32.elf, the checker translated to 32-bit x86 so Hex-Rays (which
// has no 16-bit decompiler) can show pseudo-C. Same result as `get_exe.py --elf32`,
// without binutils: a tiny 8086 decoder re-encodes each reachable instruction.
//   - word operations get a 0x66 prefix, so they stay 16-bit in 32-bit mode
//   - 16-bit memory operands ([bp+si+d], [0x2101]) become 32-bit ModRM/SIB forms
//   - jumps become rel32; the decoy bytes behind unconditional jumps are skipped
//   - registers start at zero; ROM + memory sit at 0x100, the code at 0x10000
(() => {
  // --- ROM, exactly as get_exe.js reads it ---
  const cpuCss = document.querySelector('style[data-cpu]').textContent;
  const size = 1 + Math.max(...Array.from(cpuCss.matchAll(/--__1m\d+: --bus\((\d+)\);/g), m => Number(m[1])));
  const romStyle = getComputedStyle(document.querySelector('.rom'));
  const rom = Uint8Array.from({length: size}, (_, i) => Number(romStyle.getPropertyValue('--__1m' + (0x100 + i))));

  const BASE = 0x100, MEMORY_END = 0x2120, TEXT = 0x10000;
  const byte = a => rom[a - BASE];
  const word = a => byte(a) | byte(a + 1) << 8;
  const s8 = v => (v << 24) >> 24, s16 = v => (v << 16) >> 16;

  // --- decode one 16-bit instruction: {len, prefix, op, modrm, imm, jump, end} ---
  const BX = 3, BP = 5, SI = 6, DI = 7;
  const RM16 = [[BX, SI], [BX, DI], [BP, SI], [BP, DI], [SI], [DI], [BP], [BX]];
  function decodeModrm(at) {
    const m = byte(at), mod = m >> 6, reg = (m >> 3) & 7, rm = m & 7;
    if (mod === 3) return {len: 1, reg, rm, regs: null};
    if (mod === 0 && rm === 6) return {len: 3, reg, regs: [], disp: word(at + 1)};
    const disp = mod === 1 ? s8(byte(at + 1)) : mod === 2 ? s16(word(at + 1)) : 0;
    return {len: 1 + mod, reg, regs: RM16[rm], disp};
  }
  // opcode -> [has ModRM, word-sized, immediate bytes]
  const OPS = {};
  for (let alu = 0; alu < 8; alu++) {      // add/or/adc/sbb/and/sub/xor/cmp
    const o = alu * 8;
    Object.assign(OPS, {[o]: [1, 0, 0], [o + 1]: [1, 1, 0], [o + 2]: [1, 0, 0], [o + 3]: [1, 1, 0],
                        [o + 4]: [0, 0, 1], [o + 5]: [0, 1, 2]});
  }
  Object.assign(OPS, {0x80: [1, 0, 1], 0x81: [1, 1, 2], 0x83: [1, 1, 1], 0x84: [1, 0, 0], 0x85: [1, 1, 0],
                      0x88: [1, 0, 0], 0x89: [1, 1, 0], 0x8a: [1, 0, 0], 0x8b: [1, 1, 0],
                      0xc6: [1, 0, 1], 0xc7: [1, 1, 2], 0xd0: [1, 0, 0], 0xd1: [1, 1, 0],
                      0xd2: [1, 0, 0], 0xd3: [1, 1, 0], 0xf6: [1, 0, 0], 0xf7: [1, 1, 0],
                      0xfe: [1, 0, 0], 0xff: [1, 1, 0]});
  for (let r = 0; r < 8; r++) Object.assign(OPS, {[0x40 + r]: [0, 1, 0], [0x48 + r]: [0, 1, 0],
                                                   [0xb0 + r]: [0, 0, 1], [0xb8 + r]: [0, 1, 2]});
  function decode(at) {
    const op = byte(at);
    if (op >= 0x70 && op <= 0x7f) return {len: 2, jump: at + 2 + s8(byte(at + 1)), cc: op - 0x70};
    if (op === 0xeb) return {len: 2, jump: at + 2 + s8(byte(at + 1)), end: true};
    if (op === 0xe9) return {len: 3, jump: (at + 3 + word(at + 1)) & 0xffff, end: true};
    if (op === 0xc3 || op === 0xf4) return {len: 1, bytes: [op], end: true};
    const shape = OPS[op];
    if (!shape) throw new Error(`unsupported opcode ${op.toString(16)} at ${at.toString(16)}`);
    const [hasModrm, isWord, immLen] = shape;
    const modrm = hasModrm ? decodeModrm(at + 1) : null;
    let len = 1 + (modrm ? modrm.len : 0);
    let imm = [];
    // F6/F7 /0 (test) carries an immediate too
    const extra = (op === 0xf6 || op === 0xf7) && modrm.reg === 0 ? (isWord ? 2 : 1) : immLen;
    for (let i = 0; i < extra; i++) imm.push(byte(at + len + i));
    len += extra;
    return {len, op, isWord, modrm, imm};
  }

  // --- 32-bit encoding of a decoded memory/register operand ---
  function encodeModrm({reg, rm, regs, disp}) {
    if (!regs) return [0xc0 | reg << 3 | rm];
    const d32 = v => [v & 255, v >> 8 & 255, v >> 16 & 255, v >>> 24];
    if (regs.length === 0) return [reg << 3 | 5, ...d32(disp)];
    const [base, index] = regs;
    const mod = disp === 0 && base !== BP ? 0 : disp >= -128 && disp <= 127 ? 1 : 2;
    const head = index === undefined ? [mod << 6 | reg << 3 | base] : [mod << 6 | reg << 3 | 4, index << 3 | base];
    return [...head, ...(mod === 0 ? [] : mod === 1 ? [disp & 255] : d32(disp))];
  }

  // --- follow real control flow from the entry ---
  const insns = new Map(), targets = new Set(), todo = [BASE];
  while (todo.length) {
    let at = todo.pop();
    while (!insns.has(at)) {
      const ins = decode(at);
      insns.set(at, ins);
      if (ins.jump !== undefined) { targets.add(ins.jump); todo.push(ins.jump); }
      if (ins.end) break;
      at += ins.len;
    }
  }

  // --- encode: prologue, then instructions in address order, jumps as rel32 ---
  const out = [0x31, 0xc0, 0x31, 0xdb, 0x31, 0xc9, 0x31, 0xd2, 0x31, 0xf6, 0x31, 0xff, 0x31, 0xed];
  const newAddr = new Map(), fixups = [];
  for (const at of [...insns.keys()].sort((a, b) => a - b)) {
    const ins = insns.get(at);
    newAddr.set(at, TEXT + out.length);
    if (ins.jump !== undefined) {
      if (ins.cc !== undefined) out.push(0x0f, 0x80 + ins.cc); else out.push(0xe9);
      fixups.push([out.length, ins.jump]);
      out.push(0, 0, 0, 0);
    } else if (ins.bytes) {
      out.push(...ins.bytes);
    } else {
      if (ins.isWord) out.push(0x66);
      out.push(ins.op, ...(ins.modrm ? encodeModrm(ins.modrm) : []), ...ins.imm);
    }
  }
  for (const [pos, target] of fixups) {
    if (!newAddr.has(target)) throw new Error(`jump to ${target.toString(16)} is not an instruction start`);
    const rel = newAddr.get(target) - (TEXT + pos + 4);
    out.splice(pos, 4, rel & 255, rel >> 8 & 255, rel >> 16 & 255, rel >>> 24);
  }

  // --- ELF32: header + two program headers (ROM/memory RW at 0x100, code RX at 0x10000) ---
  const CODE_OFFSET = 0x3000;
  const elf = new Uint8Array(CODE_OFFSET + out.length);
  const view = new DataView(elf.buffer);
  elf.set([0x7f, 0x45, 0x4c, 0x46, 1, 1, 1]);                  // \x7fELF, 32-bit, LE, v1
  view.setUint16(16, 2, true); view.setUint16(18, 3, true);    // EXEC, i386
  view.setUint32(20, 1, true); view.setUint32(24, TEXT, true); // version, entry
  view.setUint32(28, 52, true);                                // program headers right after
  view.setUint16(40, 52, true); view.setUint16(42, 32, true); view.setUint16(44, 2, true);
  const phdr = (i, offset, vaddr, filesz, memsz, flags) => {
    const p = 52 + 32 * i;
    [1, offset, vaddr, vaddr, filesz, memsz, flags, 0x1000].forEach((v, k) => view.setUint32(p + 4 * k, v, true));
  };
  phdr(0, BASE, BASE, rom.length, MEMORY_END - BASE, 6);         // RW
  phdr(1, CODE_OFFSET, TEXT, out.length, out.length, 5);         // R X
  elf.set(rom, BASE);
  elf.set(out, CODE_OFFSET);

  Object.assign(document.createElement('a'), {
    href: URL.createObjectURL(new Blob([elf])), download: 'panel32.elf'}).click();
  console.log(`panel32.elf: ${insns.size} instructions, code at 0x10000, ROM + memory at 0x100`);
  return elf;
})();
