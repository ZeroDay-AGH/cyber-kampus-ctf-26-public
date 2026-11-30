# AmongSus

- **Category:** Web
- **Difficulty:** Hard
- **Flag:** `ckctf{a_f1len4me_1s_a_url_1s_a_g3t_csrf_vote}`

## Description (player-facing)

> You're the **Impostor** in a round of *AmongSus* — you and three crewmate
> bots roaming the station. Pick one off and the crew calls an emergency
> meeting... where they're paranoid and **always vote you out**, so you lose
> every single game.
>
> You can't win the vote honestly... but you *can* decorate your character.
> Make the crew vote the way **you** want. Win a round and the lobby hands you
> the flag.

**Black-box challenge — no source handout.** Players get only a URL to a running
instance; the client JS it serves is minified at image-build time (see
`src/Dockerfile`), so there's no source to hand out.

## How to run

```bash
cd src
docker compose up -d --build     # serves on http://127.0.0.1:3000
```

Set a real flag with `FLAG=...` in the environment (compose reads it), otherwise
the baked-in `src/app/flag.txt` value is used.

## The intended bug (one line)

A player's **profile picture** is published at `/assets/players/<name>` and shown
on the voting screen as `<img src="/assets/players/<name>">`, where `<name>` is the
uploaded file's own **filename** — multer runs with `preservePath: true`, so the
full path from the multipart `Content-Disposition: filename=` is kept verbatim and
dropped into the `src`. A filename like
`../../api/game/<id>/vote?target=<crew>&csrf=anything` path-traverses out of the
asset directory, so the crew bot's own browser fires a same-origin **GET vote**
while rendering the badge — and the vote endpoint both **accepts GET** and
"validates" its CSRF token by only checking that *some* value is present →
Impostor wins.

Full solution and exploit in [`writeup/`](writeup/).

## Design notes

- **Avatars vs. profile pictures:** the crew characters are fixed in-game art
  selected by color (`src/app/public/crew-*.svg`), served as `<img>`. The CSRF
  vector is the uploaded *profile-picture filename* that builds the
  `/assets/players/:name` URL (`/api/pfp` keeps the full multipart `filename=`
  via multer `preservePath: true`).
- **Game flow:** log in → home (crewmate, color picker, optional hat) → Play →
  free-roam the Skeld map while three crewmate bots wander → kill one → a
  survivor reports the body (or the 25s fuse fires) → meeting and voting. The
  **profile-picture upload/rename** (and password change) lives on `/profile`.
- The surviving crewmates are driven by real headless Chromium (`src/app/bot.js`),
  so the badge `<img>` is genuinely fetched by a browser with the bot's cookies —
  this is a real CSRF against a real browser, not a server-side string match.
- Intended-solution guardrails (verified):
  - Normal filename ⇒ the crew ejects the Impostor ⇒ **no flag**.
  - `script-src 'self'` (no `unsafe-inline`, no nonce) + assets served inert
    (`sandbox; default-src 'none'`, shown only via `<img>`) ⇒ there is **no XSS**;
    the only way to a vote you control is the filename-as-URL CSRF.
  - The vote endpoint accepting GET **and** a presence-only CSRF check are the two
    halves that make the cross-request `<img>` vote land.
