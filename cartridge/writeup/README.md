# Cartridge: writeup

**Category:** rev (with a forensics opener) · **Flag:** `zeroday{1mp0st0rs_c4n_v3nt_thr0ugh_pdf5}`

`cartridge.pdf` is a playable Sokoban game. The PDF's JavaScript is a tiny virtual machine (CART-8), and the game
logic is bytecode stored in a hidden form field. Levels 1–3 are handmade. From level 4 on, the ROM generates
levels forever. Every cleared level unlocks **one** reward chest, opened once with `Z` (or the OPEN CHEST
button). Each chest rolls a PRNG, and a 0.001% roll drops the **FlagToken**, which decrypts the flag. The ROM
ignores drops in the first 100 chests. With this seed the first real drop is chest **#211,302**, which means
clearing 211,302 levels. Don't grind it: reverse the PRNG and predict it.

`solve.py` does the whole thing automatically (stdlib only, under a second):

```bash
python3 solve.py cartridge.pdf
```

## 1. Look at the PDF

Play it in Chrome. Z before clearing a level says `chest locked: clear the level first`. After a clear, a gold ★
appears at the exit and Z prints something like `CHEST 0000003: a single sock (sus)`. Pressing Z again says
`you already looted this chest`. The HUD counts chests.

The file has **two `%%EOF` markers**: it is an original document plus one incremental update. Both revisions use
cross-reference streams, and the update stores its objects inside a compressed object stream, so `strings` shows
almost nothing. Tools that only show the live objects (`qpdf --qdf`, `mutool show`) never show revision 0. Tools
that walk the raw file (`pdf-parser.py`, `pdfresurrect`, or truncating the file after the first `%%EOF`) find it.

| object | revision 0 (devkit 0.9) | revision 1 (release) |
| --- | --- | --- |
| 6, the `/Names /JavaScript` action | `/JS 15 0 R`, a commented engine with mnemonic names | `/JS <hex>`, the same engine stripped, opcode numbers shuffled |
| 13, the hidden field `rom` | dev ROM (no chests, no generator, room 3 "UNDER CONSTRUCTION") | release ROM (5361 bytes, hex in `/V`) |
| 8, the page content | "DEVKIT BUILD 0.9 - NOT FOR RELEASE" | release art |

The devkit header documents the memory map and SYS calls, and its TODOs describe the loot rules: endless
generated levels, one reward chest per cleared level, a 0.001% drop rate, never in the first 100 chests, and a
seed chosen so that it's a long grind.

## 2. Recover the instruction set

Both engines contain the same `switch` with the same handler bodies. Only the `case` numbers differ. Revision 0
annotates every case (`case 9: // ADD ( a b -- a+b )`). Matching handler bodies gives the release opcode table
(36 opcodes). Without revision 0 the handlers are still short enough to name by hand; the devkit just saves time.

CART-8: 32-bit stack machine, 16 KiB memory (ROM at `0x0000–0x1fff`, RAM from `0x2000`), separate return stack,
`CALLI` for indirect calls, `SYS 0` = wait for key (pushes the key code), `SYS 1` = flush the framebuffer
(`0x3C00`, 13×24) and the status lines (`0x3D80`, 3×40) to the form fields.

## 3. Reverse the loot code

Write a disassembler. The ROM starts at 0, and its very first instructions seed the loot state:

```
PUSH32 0x47657fc1 ; PUSH16 0x201c ; STD      ; xorshift32 state
PUSH8  0          ; PUSH16 0x2018 ; STD      ; chests opened
```

In the main loop, key `z` (after lowercasing) calls `try_chest`. It only proceeds if `STATE` (`0x2000`) is 1
(level clear) and the level's chest flag (`0x2024`) is still set. It clears the flag and falls into
`open_chest`:

```
chests += 1
s ^= s << 13 ; s ^= s >> 17 ; s ^= s << 5          ; xorshift32
if (chests > 100) & (s < 42950): jmp token_drop     ; 42950 / 2^32 = 0.001 %
status line 2 = "CHEST nnnnnnn: " + loot[(s >> 24) & 7]
```

`token_drop` derives a 64-bit key from `(s, chests)`:

```
k1 = rotl(0x243F6A88 ^ s, 5) * 0x9E3779B1
k2 = ((0x85A308D3 + chests) * 0x85EBCA77) ^ (k1 >> 15)
16 x { k1 += k2 ; k2 = rotl(k2, 9) ^ k1 ; k1 = k1 * 0x2C1B3C6D + 0x297A2D39 }
```

It then decrypts the 40-byte ciphertext at `flag_ct` with a coupled keystream
(`k1 += 0x6D2B79F5; k2 = (k2 ^ k1) * 0x85EBCA6B; k2 ^= k2 >> 13; byte ^= (k1 ^ k2) >> 24`), prints it on
status line 2, prints `*** FLAGTOKEN DROPPED! GG ***` and freezes the game.

Because the key depends on the state and the chest number at the drop, patching the drop rate or the guard
doesn't work. A forced drop at chest 101, or at the early roll below, decrypts garbage. The chest PRNG steps
once per opened chest and nothing else touches it, so the level generator doesn't matter here.

## 4. Predict the drop

Step xorshift32 from the seed and test every chest:

* **chest #64** rolls `s < 42950`, but it is inside the first 100 chests, so the game ignores it. Using it gives
  the wrong key. That's the trap for anyone who skips the `chests > 100` check.
* **chest #211,302** is the first real drop (state `0x000005e4`).

Then either compute the key and keystream offline, or (as `solve.py` does) boot the ROM in your emulator and:

1. write `chests = 211301` to `0x2018` and the state before the drop to `0x201C`,
2. pretend the level is cleared with its chest unopened (`0x2000 = 1`, `0x2024 = 1`),
3. press `z` once.

The emulator then prints:

```
*** FLAGTOKEN DROPPED! GG ***
zeroday{1mp0st0rs_c4n_v3nt_thr0ugh_pdf5}
```

Playing it legitimately means clearing 211,302 Sokoban levels. An emulator could solve and replay generated
levels automatically, but that is far more work than predicting one PRNG.

## The levels (not needed for the flag)

* **Room 2's win hook** decrypts ROM range `0xc65–0x14f1`, using an LCG keystream seeded from a checksum of the
  solved room 2 grid. That range holds room 3 "ELECTRICAL" and the level generator.
* **Room 3** is unsolvable as shown, because it has hidden vent tiles (tile type 4, drawn like floor). Pressing
  `v` on one moves you to its twin. The push-optimal solution is 33 pushes with 6 vent uses:

  ```
  ddvwwwaaaaaaavsssasdwdssssdsaadwwwwaaasasawwawddddaavsssasdwdsssswwwaaasasssvddddddddaaaaaaaavwwawwwddssasawddwdddddvddd
  ```

* **Levels 4+** come from `gen_level`:
  1. An LCG seeded from the level number picks one of six room templates (2-bit packed: CAFETERIA, WEAPONS, O2,
     NAVIGATION, SHIELDS, ADMIN).
  2. It drops 2–4 crates on random floor cells; those cells become the targets.
  3. It places the player, flood-fills to check the exit is reachable, then walks the player at random,
     sometimes pulling the crate behind them.
  4. Undoing that walk solves the level, so every generated level is solvable. If the walk leaves every crate on
     its target, the placement is redone. `R` regenerates the same level.

## Author notes

* `src/` builds everything with `make` (python3, stdlib only). `build.py` solves the handmade rooms and asserts
  that room 3 is impossible without vents. It then emulates:
  * the handmade levels with their chests (locked before a clear, then opened exactly once);
  * six generated levels played through in the ROM;
  * ROM-vs-`gen.py` parity on 65 levels (including #211,302 and #1,048,577);
  * 2,000 generated levels solved in a Python simulation;
  * chests 1–100, checking that the PRNG matches `loot.py` and the chest-64 roll is ignored;
  * the real drop at #211,302, which prints the flag;
  * the guard-bypass trap, which decrypts garbage.

  Builds are byte-for-byte reproducible.
* `src/gen.py` holds the templates and the Python mirror of the generator. It must stay in sync with
  `gen_level`; the build fails otherwise.
* `src/loot.py` holds the seed, threshold, guard and loot table. `find_seed()` picked the seed: an early roll at
  chests 20–95 and a first real drop between 200k and 350k.
* `src/design_room3.py` is the random search that produced the room 3 hall (seed 1582).
* `make check` runs this writeup's `solve.py` against the built PDF.
* UI: the ROM writes plain characters to the framebuffer (`_` floor and vent, `#` wall, `.` target, `$`/`*`
  crate, `@`/`+` player, `=`/`>` exit, `C` exit with an unopened reward chest). The engine turns each map row
  into 7 stacked **comb** text fields (24 equal cells, ZapfDingbats glyphs ■ ❑ ◆ ● ✔ ✘ ★, one colour per
  layer), centres the room vertically and only rewrites fields that changed. The D-pad and pill buttons are
  vector art in the page content with transparent push-button widgets on top, because PDFium regenerates
  push-button appearances when `NeedAppearances` is set. The controller field uses a 1 pt font, so typed keys
  don't pile up visibly.
* Tested in Chromium 157's built-in PDF viewer (PDFium + V8): boot via `/OpenAction`, keyboard and on-screen
  buttons, all three handmade levels, generated level 4, the chest rules, and the devkit revision. The drop path
  was tested with a throwaway build whose chest counter starts at 211,301 (`build_rom(..., chests0=)`).
