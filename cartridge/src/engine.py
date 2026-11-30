"""Generates the AcroJS interpreter that runs the ROM inside the PDF viewer.

dev=True  -> commented source, opcode numbers = list order in vmspec.OPS (revision 0)
dev=False -> stripped source, shuffled opcode numbers (the live revision)
"""
from vmspec import COLS, FB, MASK, MEM_SIZE, NAMES, ROWS, SCOLS, SROWS, ST

OPJS = {
    "HALT": "c.H=true;",
    "NOP": "",
    "PUSH8": "S.push(r8());",
    "PUSH16": "S.push(r16());",
    "PUSH32": "S.push(r32());",
    "DUP": "a=pp();S.push(a,a);",
    "DROP": "pp();",
    "SWAP": "b=pp();a=pp();S.push(b,a);",
    "OVER": "b=pp();a=pp();S.push(a,b,a);",
    "ADD": "b=pp();a=pp();S.push((a+b)>>>0);",
    "SUB": "b=pp();a=pp();S.push((a-b)>>>0);",
    "MUL": "b=pp();a=pp();S.push(Math.imul(a,b)>>>0);",
    "DIVU": "b=pp();a=pp();S.push(b?Math.floor(a/b)>>>0:0);",
    "MODU": "b=pp();a=pp();S.push(b?(a%b)>>>0:0);",
    "AND": "b=pp();a=pp();S.push((a&b)>>>0);",
    "OR": "b=pp();a=pp();S.push((a|b)>>>0);",
    "XOR": "b=pp();a=pp();S.push((a^b)>>>0);",
    "NOT": "S.push((~pp())>>>0);",
    "SHL": "b=pp();a=pp();S.push((a<<(b&31))>>>0);",
    "SHR": "b=pp();a=pp();S.push(a>>>(b&31));",
    "EQ": "b=pp();a=pp();S.push(a===b?1:0);",
    "LT": "b=pp();a=pp();S.push(a<b?1:0);",
    "GT": "b=pp();a=pp();S.push(a>b?1:0);",
    "JMP": "P=r16();",
    "JZ": "a=r16();if(pp()===0)P=a;",
    "JNZ": "a=r16();if(pp()!==0)P=a;",
    "CALL": "a=r16();R.push(P);P=a;",
    "CALLI": "a=pp();R.push(P);P=a&8191;",
    "RET": "if(!R.length)c.H=true;else P=R.pop();",
    "LDB": "a=pp();S.push(M[a&8191]);",
    "LDW": "a=pp();S.push(M[a&8191]|(M[(a+1)&8191]<<8));",
    "LDD": "a=pp();S.push((M[a&8191]|(M[(a+1)&8191]<<8)|(M[(a+2)&8191]<<16)|(M[(a+3)&8191]<<24))>>>0);",
    "STB": "a=pp();b=pp();M[a&8191]=b&255;",
    "STW": "a=pp();b=pp();M[a&8191]=b&255;M[(a+1)&8191]=(b>>>8)&255;",
    "STD": "a=pp();b=pp();M[a&8191]=b&255;M[(a+1)&8191]=(b>>>8)&255;M[(a+2)&8191]=(b>>>16)&255;M[(a+3)&8191]=(b>>>24)&255;",
    "SYS": "a=r8();if(a===0){if(!c.Q.length){c.P=at;return;}S.push(c.Q.shift());}else if(a===1){cart_flush();}",
}

DOC = {
    "HALT": "stop the machine", "NOP": "", "PUSH8": "push imm8", "PUSH16": "push imm16 (LE)",
    "PUSH32": "push imm32 (LE)", "DUP": "( a -- a a )", "DROP": "( a -- )", "SWAP": "( a b -- b a )",
    "OVER": "( a b -- a b a )", "ADD": "( a b -- a+b )", "SUB": "( a b -- a-b )",
    "MUL": "( a b -- a*b )", "DIVU": "( a b -- a/b ) unsigned", "MODU": "( a b -- a%b ) unsigned",
    "AND": "", "OR": "", "XOR": "", "NOT": "bitwise", "SHL": "( a b -- a<<b )",
    "SHR": "( a b -- a>>>b )", "EQ": "( a b -- a==b )", "LT": "( a b -- a<b ) unsigned",
    "GT": "( a b -- a>b ) unsigned", "JMP": "imm16 target", "JZ": "pop, jump if zero",
    "JNZ": "pop, jump if not zero", "CALL": "imm16 target", "CALLI": "pop target, call",
    "RET": "", "LDB": "( addr -- byte )", "LDW": "( addr -- u16 )", "LDD": "( addr -- u32 )",
    "STB": "( val addr -- )", "STW": "( val addr -- )", "STD": "( val addr -- )",
    "SYS": "imm8: 0 = wait for key (pushes key code), 1 = flush screen",
}

HEADER_DEV = f"""/*
 * CART-8 runtime for AcroForm viewers            devkit build 0.9
 * ------------------------------------------------------------------
 * 32-bit stack machine, 16 KiB memory, ROM loaded at 0x0000 from the
 * hidden form field "rom" (hex). Execution starts at 0x0000.
 *
 * memory map
 *   0x0000-0x1fff  ROM (code + data)
 *   0x2000-0x3bff  RAM
 *   0x{FB:04x}         framebuffer, {ROWS} rows x {COLS} chars
 *   0x{ST:04x}         status text, {SROWS} rows x {SCOLS} chars  -> fields s0..s{SROWS - 1}
 *
 * screen: every map row is 7 stacked comb fields m<layer>_<row> (24 cells,
 * ZapfDingbats): 0 floor, 1 wall, 2 target, 3 crate, 4 green (crate on target,
 * open exit), 5 red (you, locked exit), 6 gold (reward chest). Framebuffer chars:
 *   ' ' void   '_' floor   '#' wall   '.' target   '$' crate   '*' crate on target
 *   '@' you    '+' you on target   '=' exit (locked)   '>' exit (open)
 *   'C' exit with an unopened reward chest
 *
 * The ROM only gets control back through SYS 0 (wait for key). Every key
 * press resumes the machine until it waits again.
 *
 * TODO(impostor): scramble the opcode table for the release build.
 * TODO(impostor): endless generated levels after room 3, and loot: every
 *                 cleared level unlocks ONE reward chest (Z). FlagToken drop
 *                 rate 0.001%, and never inside the first 100 chests so
 *                 nobody gets it by luck. Seed it so it's a long grind.
 * TODO(impostor): ROOM 3. Encrypt it and only unlock it once room 2 is
 *                 solved, so the crewmates can't just read it out of the ROM.
 */
"""

TEMPLATE = r"""
var CART = null;

function cart_boot(d) {
  if (CART) return;
  var h = d.getField("rom").value, M = [], i;
  for (i = 0; i < 8192; i++) M.push(0);
  for (i = 0; i * 2 < h.length; i++) M[i] = parseInt(h.substr(i * 2, 2), 16);
  CART = { d: d, M: M, S: [], R: [], P: 0, Q: [], H: false, L: [] };
  cart_run();
}

function cart_key(d, k) {
  if (!CART) cart_boot(d);
  CART.d = d;
  for (var i = 0; i < k.length; i++) CART.Q.push(k.charCodeAt(i) & 255);
  if (CART.Q.length > 32) CART.Q = CART.Q.slice(-32);
  cart_run();
}

var CART_G = { "#": [1, "n"], ".": [2, "u"], "$": [3, "q"], "*": [4, "q"], ">": [4, "4"], "@": [5, "l"], "+": [5, "l"], "=": [5, "8"], "C": [6, "H"] };

function cart_set(i, name, s) {
  if (CART.L[i] !== s) { CART.L[i] = s; CART.d.getField(name).value = s; }
}

function cart_flush() {
  var c = CART, M = c.M, r, x, k, ch, g, L, s, top = -1, bot = -1, off;
  for (r = 0; r < @ROWS@; r++) {
    for (x = 0; x < @COLS@; x++) if (M[@FB@ + r * @COLS@ + x] > 32) { if (top < 0) top = r; bot = r; break; }
  }
  off = top < 0 ? 0 : Math.floor((@ROWS@ - (bot - top + 1)) / 2) - top;
  for (r = 0; r < @ROWS@; r++) {
    L = ["", "", "", "", "", "", ""];
    for (x = 0; x < @COLS@; x++) {
      ch = (r - off >= 0 && r - off < @ROWS@) ? String.fromCharCode(M[@FB@ + (r - off) * @COLS@ + x] || 32) : " ";
      g = CART_G[ch];
      L[0] += (ch === " " || ch === "#") ? " " : "n";
      for (k = 1; k < 7; k++) L[k] += (g && g[0] === k) ? g[1] : " ";
    }
    for (k = 0; k < 7; k++) cart_set(k * @ROWS@ + r, "m" + k + "_" + r, L[k]);
  }
  for (r = 0; r < @SROWS@; r++) {
    s = "";
    for (x = 0; x < @SCOLS@; x++) { ch = M[@ST@ + r * @SCOLS@ + x]; s += String.fromCharCode(ch ? ch : 32); }
    cart_set(100 + r, "s" + r, s.replace(/ +$/, ""));
  }
}

function cart_run() {
  var c = CART, M = c.M, S = c.S, R = c.R, P = c.P, n = 0, o, a, b, at;
  function r8() { var v = M[P]; P = (P + 1) & 8191; return v; }
  function r16() { var v = M[P] | (M[(P + 1) & 8191] << 8); P = (P + 2) & 8191; return v; }
  function r32() { var v = (M[P] | (M[(P + 1) & 8191] << 8) | (M[(P + 2) & 8191] << 16) | (M[(P + 3) & 8191] << 24)) >>> 0; P = (P + 4) & 8191; return v; }
  function pp() { return S.length ? S.pop() : 0; }
  while (!c.H && n++ < 4000000) {
    at = P;
    o = r8();
    switch (o) {
@CASES@
      default: c.H = true;
    }
  }
  c.P = P;
}
"""


def render(opmap, dev):
    cases = []
    for name in sorted(NAMES, key=lambda n: opmap[n]):
        code = OPJS[name]
        if dev:
            note = f"  // {name:<6} {DOC[name]}".rstrip()
            cases.append(f"      case {opmap[name]}:{note}\n        {code} break;")
        else:
            cases.append(f"case {opmap[name]}:{code}break;")
    js = TEMPLATE
    for k, v in {"ROWS": ROWS, "SROWS": SROWS, "COLS": COLS, "SCOLS": SCOLS,
                 "FB": FB, "ST": ST}.items():
        js = js.replace(f"@{k}@", str(v))
    js = js.replace("@CASES@", "\n".join(cases))
    js = js.replace("8191", str(MASK)).replace("8192", str(MEM_SIZE))
    if dev:
        return HEADER_DEV + js
    return minify(js)


def minify(js):
    out = []
    for line in js.splitlines():
        line = line.strip()
        if line:
            out.append(line)
    js = "".join(o if o.endswith(("{", "}", ";", ",")) else o + "\n" for o in out)
    for a, b in ((" = ", "="), (" + ", "+"), (" < ", "<"), (" * ", "*"), (", ", ","),
                 (" && ", "&&"), (" !== ", "!=="), (" ? ", "?"), (" : ", ":"), ("; ", ";"),
                 (") {", "){"), (" & ", "&"), (" << ", "<<"), (" | ", "|"), (" >>> ", ">>>"),
                 (" > ", ">")):
        js = js.replace(a, b)
    js = js.replace("CART", "_$").replace("cart_flush", "_$f").replace("cart_run", "_$r")
    return js.replace("_$_boot", "cart_boot").replace("_$_key", "cart_key")
