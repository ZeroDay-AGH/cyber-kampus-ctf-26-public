#!/usr/bin/env python3
"""Build the instance page: 8086 checker ROM packed into the x86CSS CPU (called by server.py)."""
import hashlib
import json
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
VENDOR = ROOT / "vendor/x86css"
BANK_SIZE = 1024
UPSTREAM = "cda8bae5e9cb6e44114960775b5bd026bf9d1e50"


def rol16(value, count):
    return ((value << count) | (value >> (16-count))) & 65535


def make_tables(config):
    rng = random.Random(config["seed"])
    key = config["service_code"].encode("ascii")
    flag = config["flag"].encode("ascii")
    if not re.fullmatch(rb"[0-9A-F]{16}", key):
        raise ValueError("service_code must be exactly 16 uppercase hex characters")
    if not (1 <= len(flag) <= 48 and re.fullmatch(rb"zeroday\{[ -~]+\}", flag)):
        raise ValueError("flag must be printable ASCII, zeroday{...}, at most 48 bytes")
    words = lambda data: [int.from_bytes(data[i:i+2], 'little') for i in range(0,len(data),2)]
    key_words = words(key)
    state, record = key_words[:], []
    for _ in range(2):
        permutation = list(range(8))
        rng.shuffle(permutation)
        masks = [rng.randrange(65536) for _ in range(8)]
        adds = [rng.randrange(65536) for _ in range(8)]
        seed = rng.randrange(65536)
        previous, result = seed, [0]*8
        for j in range(8):
            previous = (rol16(state[j] ^ previous ^ masks[j],3) + adds[j]) & 65535
            result[permutation[j]] = previous
        state = result
        record += [2*p ^ 0xa7a7 for p in permutation]
        record += [value ^ 0x6d6d for value in masks]
        record += [(value + 0x3737) & 65535 for value in adds]
        record += [seed ^ 0xd3d3]
    record += [value ^ 0x5151 for value in state]
    padded = flag + bytes(len(flag) & 1)
    record += [len(flag), len(padded)//2, 0x9381]
    previous = 0x9381
    for j, value in enumerate(words(padded)):
        previous = ((value + 0x126b + 0x27*j) & 65535) ^ rol16(key_words[j & 7],3) ^ previous
        record.append(previous)
    return b''.join(value.to_bytes(2,'little') for value in record)


def compile_checker(config, work):
    tables = make_tables(config)
    (work / "tables.inc").write_text(".byte " + ",".join(map(str, tables)) + "\n")
    subprocess.run(["as", "--32", "-I", str(work), "-o", str(work / "checker.o"),
                    str(ROOT / "chall.S")], check=True)
    subprocess.run(["ld", "-m", "elf_i386", "-Ttext", "0x100", "-e", "_start",
                    "-o", str(work / "checker.elf"), str(work / "checker.o")], check=True)
    subprocess.run(["objcopy", "-O", "binary", "-j", ".text", str(work / "checker.elf"),
                    str(work / "program.bin")], check=True)
    program = (work / "program.bin").read_bytes()
    if len(program) > 0x400:
        raise ValueError("ROM overlaps scratch RAM at 0x500")
    return program


def reachable_instructions(program, instructions):
    """Decode the direct control-flow graph, excluding inline junk and data."""
    by_opcode = {}
    for entry in instructions:
        by_opcode.setdefault(entry['opcode'], []).append(entry)
    pending, visited, needed = [0], set(), set()
    while pending:
        offset = pending.pop()
        if offset in visited:
            continue
        if not 0 <= offset < len(program):
            raise ValueError('branch leaves ROM')
        visited.add(offset)
        opcode = program[offset]
        choices = by_opcode.get(opcode, [])
        group = (program[offset+1] >> 3) & 7 if offset+1 < len(program) else -1
        matches = [entry for entry in choices if entry['group'] is None or entry['group'] == group]
        if len(matches) != 1:
            raise ValueError(f'cannot decode reachable instruction at {offset:#x}')
        entry = matches[0]
        length = entry['length']
        if entry['modrm']:
            modrm = program[offset+1]
            mode, rm = modrm >> 6, modrm & 7
            length += 1 if mode == 1 else 2 if mode == 2 or (mode == 0 and rm == 6) else 0
        end = offset + length
        if end > len(program):
            raise ValueError('truncated instruction')
        needed.add(entry['inst_id'])
        if opcode in (0xeb, 0xe9):
            displacement = int.from_bytes(program[offset+1:end], 'little', signed=True)
            pending.append(end + displacement)
        elif 0x70 <= opcode <= 0x7f:
            pending.extend((end, end + int.from_bytes(program[end-1:end], 'little', signed=True)))
        elif entry['name'] in ('CALL', 'RET', 'RETF', 'INT', 'HLT', 'JMP'):
            raise ValueError('checker needs a control-flow form unsupported by the static decoder')
        else:
            pending.append(end)
    return [entry for entry in instructions if entry['inst_id'] in needed]


def pack_rom(program, seed, handout):
    """Two permuted nibble banks; CSS cascade selects the live harness values."""
    rng = random.Random(seed ^ 0x51e1d)
    padded = program + rng.randbytes(BANK_SIZE - len(program))
    bank_high, bank_low = {}, {}
    for i, value in enumerate(padded):
        masked = (value * 197 + (i * 29 + 83) % 256) % 256
        bank_high[(i * 73 + 41) % BANK_SIZE] = masked >> 4
        bank_low[(i * 151 + 97) % BANK_SIZE] = masked & 15

    functions = []
    for suffix, bank in (("a", bank_high), ("b", bank_low)):
        names = ["--w" + f"{n:08x}" for n in rng.sample(range(2**32), BANK_SIZE)]
        slots = list(range(BANK_SIZE))
        rng.shuffle(slots)
        dead = "\n".join(f"  {names[i]}: {rng.randrange(16)};" for i in slots)
        live = "\n".join(f"  {names[i]}: {bank[i]};" for i in slots)
        # Later nonmatching declarations defeat a naive last-value-wins scan too.
        traps = "\n".join(f"  {names[i]}: {rng.randrange(16)};" for i in slots)
        (handout / f"harness-{suffix}.css").write_text(
            "@layer standby, harness;\n"
            f"@layer standby {{ :root {{\n{dead}\n}} }}\n"
            f"@layer harness {{ .ship .rom {{\n{live}\n}} }}\n"
            f".cpu[data-maintenance=offline] {{\n{traps}\n}}\n"
        )
        # Two levels keep lookup work bounded at 32 + 32 comparisons per byte.
        # A flat 1024-way if() would dominate the cost of every CPU instruction.
        for page in range(32):
            choices = ";".join(f"style(--slot:{i}):var({names[i]})" for i in slots if i // 32 == page)
            functions.append(f"@function --shunt-{suffix}{page}(--slot <integer>) returns <integer> {{\n"
                             f"  result: if({choices};else:0);\n}}")
        choices = ";".join(f"style(--page:{i}):--shunt-{suffix}{i}(var(--slot))" for i in range(32))
        functions.append(f"@function --strand-{suffix}(--slot <integer>) returns <integer> {{\n"
                         f"  --page: --int(round(down, var(--slot) / 32));\n"
                         f"  result: if({choices};else:0);\n}}")
    functions.append("""@function --bus(--offset <integer>) returns <integer> {
  --hi: --strand-a(mod(var(--offset) * 73 + 41, 1024));
  --lo: --strand-b(mod(var(--offset) * 151 + 97, 1024));
  result: mod((var(--hi) * 16 + var(--lo) - mod(var(--offset) * 29 + 83, 256)) * 13, 256);
}""")
    return "\n".join(functions)


def render_cpu(program, functions, flag_size, work, handout):
    for filename in ("build_css.py", "x86-instructions-rebane.json"):
        shutil.copy2(VENDOR / filename, work / filename)
    # Retain the real instruction IDs, but omit ISA families the checker never
    # executes. This shortens every decoder/argument/destination lookup.
    instructions = json.loads((work / "x86-instructions-rebane.json").read_text())
    (work / "x86-instructions-rebane.json").write_text(json.dumps(
        reachable_instructions(program, instructions), separators=(',', ':')))
    generator = (work / "build_css.py").read_text()
    generator = generator.replace('style(--addrDestA:{i}):var(--addrValA);',
                                  'style(--addrDestA:{i}):mod(var(--addrValA),65536);')
    generator = generator.replace('style(--addrDestB:{i}):var(--addrValB);',
                                  'style(--addrDestB:{i}):mod(var(--addrValB),65536);')

    generator = generator.replace("EXTERNAL_IO_END = 0x2110", "EXTERNAL_IO_END = 0x2120")
    live = (set(range(0x500, 0x510)) | set(range(0x520, 0x530))
            | set(range(0x540, 0x550)) | set(range(0x560, 0x560 + flag_size + (flag_size & 1)))
            | set(range(0x5a0, 0x5a8)) | {0x5b0} | set(range(0x2100, 0x2120)))
    generator = generator.replace('with open("base_template.html", "r") as f:',
        f'live_cells = {sorted(live)!r}\n'
        'variables_static = [v for v in variables_rw if v[0].startswith("m") and int(v[0][1:]) not in live_cells]\n'
        'variables_rw = [v for v in variables_rw if v not in variables_static]\n'
        'with open("base_template.html", "r") as f:')
    generator = generator.replace('for v in variables_ro])', 'for v in variables_ro + variables_static])')
    # Only writable cells need an update expression on every clock phase.
    generator = '\n'.join(line.replace('for v in variables])', 'for v in variables_rw])')
                          if line.lstrip().startswith('vars_2b =') else line for line in generator.splitlines()) + '\n'
    (work / "build_css.py").write_text(generator)
    (work / "program.start").write_text("0\n")
    (work / "program.bin").write_bytes(program)
    upstream_html = (VENDOR / "base_template.html").read_text()
    styles = re.findall(r"<style>(.*?)</style>", upstream_html, re.S)
    # Keep the CPU style block, not the demo UI, screen, or FAQ.
    cpu_template = next(style for style in styles if "VARS_1" in style)
    # Upstream lacks rotate handlers. The checker uses byte/word ROL;
    # supply its ordinary 8086 value/destination semantics in CSS.
    cpu_template += '''
@function --D-ROL(--w <integer>) returns <integer> { result: --TARGET1(var(--w)); }
@function --V-ROL(--w <integer>) returns <integer> {
  --width: if(style(--instArg1Type:3):16;else:8);
  --count: mod(var(--instArg2),var(--width));
  result: if(style(--w:1):-100;else:
    mod(var(--instArg1)*pow(2,var(--count)) +
      round(down,var(--instArg1)/pow(2,var(--width) - var(--count))),pow(2,var(--width))));
}
'''
    (work / "base_template.html").write_text(cpu_template)
    subprocess.run([sys.executable, "build_css.py"], cwd=work, check=True)
    css = (work / "x86css.html").read_text()
    css = css.replace('if(;else:0)', '0')
    # Decode byte lanes and ModR/M fields as typed arithmetic, rather than
    # recursively calling helpers also used by the generic memory reader.
    for word in ('AX','CX','DX','BX'):
        for suffix, expression in (('L', f'mod(var(--__1{word}),256)'),
                                   ('H', f'round(down,var(--__1{word})/256)')):
            name = word[0] + suffix
            css = re.sub(r'--' + name + r': [^;]+;', f'--{name}:calc({expression});', css, count=1)
            css += f'\n@property --{name} {{syntax:"<integer>";inherits:false;initial-value:0;}}\n'
    fields = {'modRm_rm':'mod(var(--modRm),8)',
              'modRm_reg':'mod(round(down,var(--modRm)/8),8)',
              'modRm_mod':'round(down,var(--modRm)/64)'}
    for name, expression in fields.items():
        css = re.sub(r'--' + name + r': [^;]+;', f'--{name}:calc({expression});', css, count=1)
        css += f'\n@property --{name} {{syntax:"<integer>";inherits:false;initial-value:0;}}\n'
    # Writable CPU properties belong to the CPU element. Display nodes consume
    # its snapshots, so inheriting all raw RAM cells/registers is wasted work.
    css = re.sub(r'@property --(?:AX|CX|DX|BX|SP|BP|SI|DI|IP|ES|CS|SS|DS|flags|frame-count|m\d+) \{[^}]*\}',
                 lambda match: match[0].replace('inherits: true', 'inherits: false'), css)
    css = "/* x86CSS by Lyra Rebane, GPL-3.0. See LICENSE-x86CSS.txt and SOURCES.txt. */\n" + css
    # No plaintext ROM survives in @property initial-values or register snapshots.
    snapshots = []
    for index in range(len(program)):
        address = 0x100 + index
        css = re.sub(rf'(@property --m{address} \{{.*?initial-value: )\d+(;.*?\}})',
                     r'\g<1>0\2', css, count=1, flags=re.S)
        css, count = re.subn(rf'--__1m{address}: \d+;',
                             '', css, count=1)
        if count != 1:
            raise ValueError(f"missing ROM snapshot {address}")
        snapshots.append(f'--__1m{address}: --bus({index});')
        css += f'\n@property --__1m{address} {{ syntax:"<integer>"; inherits:true; initial-value:0; }}\n'
    # Memory-mapped input is a transparent UI bridge, never an authorization check.
    for address, value in [(0x2101, "var(--arm, 0)"), (0x2102, "var(--input-length, 0)")] + [
            (0x2110 + i, f"var(--crew-{i}, 0)") for i in range(16)]:
        css = re.sub(rf'--__1m{address}: var\(--__2m{address}, 0\);',
                     f'--__1m{address}: {value};', css)
    # Avoid unused debug counter dumps and the demo's purple terminal.
    css = re.sub(r'body:has\(debug-enabled\) \{.*?\n\}\n\n\.screen::after',
                 '.screen::after', css, flags=re.S)
    cpu_css = (ROOT / "assets/panel.css").read_text()
    (handout / "panel.css").write_text(cpu_css)
    output = " ".join(f"--i2char(var(--__1m{0x560+i}))" for i in range(flag_size))
    # Immutable ROM is computed once on an ancestor outside the CPU clock.
    css += "\n" + functions + "\n.rom {\n" + "\n".join(snapshots) + "\n}\n"
    # The decoded ROM is registered as integers on .rom. Its 2,048 packing
    # properties need not propagate through the animated CPU and its display.
    bank_names = sorted(set(re.findall(r'var\((--w[0-9a-f]{8})\)', functions)))
    css += '\n.clock {\n' + '\n'.join(name + ':initial;' for name in bank_names) + '\n}\n'
    css += """
.clock { animation-duration: 256ms; }
.status::after { content: if(style(--__1m1456:1):"...";
  style(--__1m1456:2):"ACCESS DENIED"; style(--__1m1456:3):"ACCESS GRANTED";else:""); }
.flag::after { content: ""; }
@container style(--__1m1456:3) {
  .flag::after { content: FLAG_OUTPUT; }
}
""".replace('FLAG_OUTPUT', output)
    for index, name in enumerate(('AX', 'CX', 'DX', 'BX', 'SP', 'BP', 'SI', 'DI'), 1):
        destinations = [-index] + ([-index-20, -index-30] if index <= 4 else [])
        condition = ' or '.join(f'style(--{bus}:{address})' for address in destinations for bus in ('addrDestA','addrDestB'))
        css += f'.registers span[data-reg="{name}"] {{ background:if({condition}:#65477d;else:transparent); }}\n'
    css += '.registers span[data-reg="IP"] { background:if(style(--clock:3):#65477d;else:transparent); }\n'
    # Give every function's arguments and locals a distinct namespace. This keeps
    # nested generated functions independent of their callers' local names.
    def hygienic_function(match):
        block = match[0]
        head = block[:block.index('{')]
        names = re.findall(r'(--[\w-]+)\s+<', head)
        names += re.findall(r'^\s*(--[\w-]+)\s*:', block, flags=re.M)
        prefix = hashlib.sha256(head.encode()).hexdigest()[:10]
        for i, name in enumerate(dict.fromkeys(names)):
            block = re.sub(r'(?<![\w-])' + re.escape(name) + r'(?![\w-])',
                           f'--f{prefix}-{i}', block)
        return block
    css = re.sub(r'@function --[\w-]+\([^{}]*\) (?:returns [^{]+)?\{[^{}]*\}', hygienic_function, css)
    (handout / "reactor.css").write_text(css)
    # Ship the emulator's preferred source form, without the challenge program.
    source = handout / "emulator-source"
    source.mkdir(exist_ok=True)
    for filename in ("build_css.py", "base_template.html", "x86-instructions-rebane.json"):
        shutil.copy2(work / filename, source / filename)


def build(config, output):
    output.mkdir(parents=True, exist_ok=True)
    handout = output / "build/assets"
    handout.mkdir(parents=True, exist_ok=True)
    work = output / "build"
    work.mkdir(exist_ok=True)
    program = compile_checker(config, work)
    functions = pack_rom(program, config["seed"], handout)
    render_cpu(program, functions, len(config["flag"]), work, handout)
    page = (ROOT / "assets/panel.html").read_text()
    # Served code carries no comments; x86CSS's own (and its sources) stay in the GPL notice below.
    def css_text(path):
        return re.sub(r'/\*.*?\*/', '', path.read_text(), flags=re.S)
    panel_css = css_text(handout / "panel.css")
    panel_css = re.sub(r'@import url\("harness-[ab].css"\);\n', '', panel_css)
    styles = ''.join(f'<style data-bank="{name}">\n{css_text(handout / ("harness-" + name + ".css"))}\n</style>'
                     for name in ('a', 'b'))
    styles += f'<style data-panel>\n{panel_css}\n</style>'
    page = page.replace('<link rel="stylesheet" href="panel.css">', styles)
    page = page.replace('<link rel="stylesheet" href="reactor.css">',
                        '<style data-cpu>\n' + css_text(handout / 'reactor.css') + '\n</style>')
    script = re.sub(r'^\s*//.*\n', '', (ROOT / 'assets/panel.js').read_text(), flags=re.M)
    page = page.replace('<script src="panel.js"></script>', '<script data-clock>\n' + script + '</script>')
    registers = []
    for name in ('AX', 'BX', 'CX', 'DX', 'SI', 'DI', 'BP', 'IP'):
        registers.append(f'<span data-reg="{name}" style="--value:var(--__1{name})"></span>')
    page = page.replace('REGISTER_OUTPUT', ''.join(registers))
    # Attribution and emulator sources stay in source comments, not in the UI.
    notice = 'x86CSS / Lyra Rebane / GPL-3.0 / ' + UPSTREAM + '\n'
    notice += 'https://github.com/rebane2001/x86CSS\n' + (VENDOR / 'LICENSE').read_text()
    for filename in ('build_css.py', 'base_template.html', 'x86-instructions-rebane.json'):
        notice += '\nEMULATOR SOURCE: ' + filename + '\n' + (handout / 'emulator-source' / filename).read_text()
    page = page.replace('</html>', '<!--\n' + notice.replace('-->', '-- >') + '\n-->\n</html>')
    dist = output / "dist"
    dist.mkdir(exist_ok=True)
    artifact = dist / "electrical-panel.html"
    artifact.write_text(page)
    print(f"ROM: {len(program)} bytes; standalone HTML: {artifact.stat().st_size} bytes")
    print(f"SHA256: {hashlib.sha256(artifact.read_bytes()).hexdigest()}")
    return program
