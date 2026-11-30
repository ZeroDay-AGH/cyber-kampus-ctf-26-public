#!/usr/bin/env python3
"""Step 1: pull the 8086 checker ROM out of the panel's CSS.

    python3 get_exe.py https://YOUR-INSTANCE/        # or a saved page: get_exe.py panel.html
    -> panel.com  (raw 16-bit code loaded at 0x100, i.e. a DOS .COM image)
    python3 get_exe.py https://YOUR-INSTANCE/ --elf32
    -> also panel32.elf, the same program translated to 32-bit x86 (needs binutils),
       so IDA's Hex-Rays (which has no 16-bit decompiler) can show pseudo-C

The ROM is not stored as bytes. Each byte is split into two nibbles kept in two
banks of opaque --w... properties (style[data-bank=a|b]); --bus(i) in
style[data-cpu] picks a slot from each bank and un-whitens the result.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import urlopen


def fetch(source):
    if source.startswith(('http://', 'https://')):
        with urlopen(source, timeout=15) as response:
            return response.read().decode('utf-8')
    return Path(source).read_text()


def nibble_bank(page, css, name):
    """slot number -> nibble, for bank a (high nibbles) or b (low nibbles)."""
    bank_css = re.search(rf'<style data-bank="{name}">(.*?)</style>', page, re.S)[1]
    # Three rule sets declare the same --w... properties: :root (standby layer)
    # and .cpu[data-maintenance=offline] are decoys; the live CPU inherits the
    # values from `.ship .rom` in the harness layer.
    live = re.search(r'@layer harness \{ \.ship \.rom \{(.*?)\}', bank_css, re.S)[1]
    values = {prop: int(value) for prop, value in re.findall(r'(--w[0-9a-f]+):\s*(\d+);', live)}
    # --shunt-<bank><page>() functions map a slot number to one of those properties.
    shunts = "\n".join(re.findall(rf'@function --shunt-{name}\d+\(.*?\n\}}', css, re.S))
    bank = {int(slot): values[prop] for slot, prop in
            re.findall(r'style\(--[\w-]+:(\d+)\):var\((--w[0-9a-f]+)\)', shunts)}
    assert len(bank) == 1024, "incomplete nibble bank"
    return bank


def extract_rom(page):
    css = re.search(r'<style data-cpu>(.*?)</style>', page, re.S)[1]
    high, low = nibble_bank(page, css, 'a'), nibble_bank(page, css, 'b')
    # --bus(i): slot_a = (A*i + B) % M, slot_b = (C*i + D) % M,
    # byte = ((16*hi + lo - (S*i + T) % U) * INV) % 256. The constants differ per instance.
    bus = re.search(r'@function --bus\(.*?\n\}', css, re.S)[0]
    arg = re.search(r'@function --bus\((--[\w-]+)', bus)[1]
    bus = bus.replace(arg, '--i')
    (a, b, m_a), (c, d, m_b) = [tuple(map(int, w)) for w in re.findall(
        r'--strand-[ab]\(mod\(var\(--i\) \* (\d+) \+ (\d+), (\d+)\)\)', bus)]
    s, t, u, inverse = map(int, re.search(
        r'mod\(var\(--i\) \* (\d+) \+ (\d+), (\d+)\)\) \* (\d+)', bus).groups())
    # Memory snapshots `--__1m<addr>: --bus(i)` cover exactly the ROM; the banks hold padding after it.
    size = 1 + max(map(int, re.findall(r'--__1m\d+: --bus\((\d+)\);', css)))
    return bytes((16 * high[(a*i + b) % m_a] + low[(c*i + d) % m_b] - (s*i + t) % u) * inverse % 256
                 for i in range(size))


BASE = 0x100            # where the ROM is loaded
MEMORY_END = 0x2120     # the CPU's memory incl. the input I/O cells at 0x2101..0x211f
TEXT = 0x10000          # translated code goes here, away from the ROM's own addresses


def to_elf32(rom, output):
    """Translate the 16-bit checker to 32-bit code that keeps the same semantics.

    Every instruction keeps its 16-bit operands (the assembler adds 0x66
    prefixes); only memory operands switch to 32-bit address registers, which
    start at zero so they hold the same values as the 16-bit ones. The original
    ROM is linked at 0x100 as data, so absolute addresses and the BP-relative
    constant records still point at the right bytes.
    """
    with tempfile.NamedTemporaryFile(suffix=".com") as raw:
        raw.write(rom)
        raw.flush()
        listing = subprocess.run(["objdump", "-D", "-b", "binary", "-m", "i8086", "-M", "intel",
                                  f"--adjust-vma={BASE:#x}", raw.name],
                                 capture_output=True, check=True).stdout.decode()
    code = {}
    for address, text in re.findall(r'^\s*([0-9a-f]+):\t(?:[0-9a-f]{2} )+\s*\t(.+)$', listing, re.M):
        code[int(address, 16)] = re.sub(r'\s+', ' ', text.strip())
    # Follow real control flow from the entry; this skips the decoy bytes that
    # sit behind unconditional jumps.
    reachable, targets, todo = set(), set(), [BASE]
    while todo:
        address = todo.pop()
        while address not in reachable:
            assert address in code, f"jump into the middle of an instruction at {address:#x}"
            reachable.add(address)
            mnemonic, _, operand = code[address].partition(' ')
            following = min(a for a in code if a > address)
            if mnemonic.startswith('j') or mnemonic.startswith('loop'):
                target = int(operand.split()[0], 16)
                targets.add(target)
                todo.append(target)
                if mnemonic == 'jmp':
                    break
            elif mnemonic in ('ret', 'hlt', 'iret'):
                break
            address = following
    wide = {'bx': 'ebx', 'si': 'esi', 'di': 'edi', 'bp': 'ebp'}
    lines = [".intel_syntax noprefix", ".code32", ".text", ".global start", "start:",
             *(f"    xor {r}, {r}" for r in ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp"))]
    for address in sorted(reachable):
        mnemonic, _, operand = code[address].partition(' ')
        if address in targets:
            lines.append(f"loc_{address:x}:")
        if mnemonic.startswith('j') or mnemonic.startswith('loop'):
            operand = f"loc_{int(operand.split()[0], 16):x}"
        else:
            operand = re.sub(r'\[([^\]]*)\]',
                             lambda m: '[' + re.sub(r'\b(bx|si|di|bp)\b', lambda r: wide[r[1]], m[1]) + ']',
                             operand)
        lines.append(f"    {mnemonic} {operand}    # {address:#x}")
    lines += [".section .rom, \"aw\"", ".byte " + ",".join(map(str, rom)),
              f".fill {MEMORY_END - BASE - len(rom)}, 1, 0"]
    with tempfile.TemporaryDirectory() as temporary:
        source, obj = Path(temporary) / "panel32.s", Path(temporary) / "panel32.o"
        source.write_text("\n".join(lines) + "\n")
        subprocess.run(["as", "--32", "-o", obj, source], check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-e", "start", f"-Ttext={TEXT:#x}",
                        f"--section-start=.rom={BASE:#x}", "-o", output, obj], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("page", help="instance URL or saved panel HTML")
    parser.add_argument("-o", "--output", type=Path, default=Path("panel.com"))
    parser.add_argument("--elf32", action="store_true", help="also write panel32.elf for IDA/Hex-Rays")
    args = parser.parse_args()
    rom = extract_rom(fetch(args.page))
    args.output.write_bytes(rom)
    print(f"[+] {len(rom)} bytes -> {args.output}  (8086 16-bit, load at 0x100)")
    print(f"    objdump -D -b binary -m i8086 --adjust-vma=0x100 {args.output}")
    if args.elf32:
        elf = args.output.with_name("panel32.elf")
        to_elf32(rom, elf)
        print(f"[+] 32-bit translation -> {elf}  (code at {TEXT:#x}, ROM + memory at {BASE:#x})")


if __name__ == "__main__":
    main()
