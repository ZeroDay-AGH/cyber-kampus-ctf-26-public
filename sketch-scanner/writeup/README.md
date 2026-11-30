# Sketch Scanner — writeup

**Category:** web · **Difficulty:** easy · **Flag:** `zeroday{5n17ch1n9_15_k1nd4_5u5_n9l}`

## TL;DR

HTML injection. The drawing "scanner" is just template-matching OCR that can
emit any character, including `<`, `>`, `/`, `=`. The Captain's console renders
the scanned report with no escaping, and the Captain bot opens it while logged
in. Draw a sketch that scans to `<img src=/flag>`; the Captain's browser loads
`/flag` with the Captain's session, the console mirrors that call into the
report's **review trail**, and the clearance record (the flag) is sitting in the
log on your own report page.

## The app

- `/` — a sketchpad. You draw across a row of fixed cells; `POST /recognize`
  gives a live reading.
- `POST /report` — scans the sketch, stores the report, queues it for the
  Captain.
- `GET /report/<id>` — *your* view. The scanned text is HTML-escaped here. It
  also shows the report's **review trail**, a log the Captain's console mirrors
  back; the Captain's `/flag` call (with the clearance record) lands here.
- `GET /review/<id>` — the **Captain's console**. The scanned text is inserted
  **unescaped** (`src/app.py`, `REVIEW.format(...)`). This is the sink. It also
  shows a **🔒 Captain clearance** link to `/flag`.
- `GET /flag` — reveals the flag, but only if the request carries the Captain's
  `session` cookie (a random per-instance token you cannot guess). Anyone else
  — including you, visiting `/flag` directly — gets `403 Captain clearance
  required`.
- `GET /robots.txt` — `Disallow: /flag`, a breadcrumb pointing at the endpoint.

## Finding the vulnerability

`robots.txt` points at `/flag`; visiting it directly just returns `403`, so the
endpoint exists but is locked to the Captain. Open your report, then follow
**Preview it** to `/review/<id>` — the Captain's console — and two things stand
out:

1. There is a **Captain clearance** link to `/flag`. Click it yourself: `403`.
   So the flag is one request away, but only *the Captain* may make it.
2. The console renders the scanned report as HTML. OCR output *feels* like plain
   text, so the console trusts it — but the scanner's alphabet (open **Scanner
   alphabet** on the sketchpad) includes `< > / =`. Whatever the scanner reads
   becomes live markup in the Captain's page.

So: make the Captain's browser request `/flag` for you. The smallest tag that
auto-loads a URL is an image — `<img src=/flag>`. When the Captain renders it,
the browser fetches `/flag` with the Captain's cookie attached, and `/flag`
releases the flag.

## Drawing the sketch

The payload is just `<img src=/flag>`. Trace the characters one per cell (blank
cell = space), watching the live reading until it matches, then **File report**.
Refresh your report page a few seconds later and read the review trail — the
Captain's clearance call is logged there, flag and all:

```
... console   CAP-01 opened report #N
... authz     CAP-01 GET /flag 200  clearance=zeroday{...}
```

`solve.py` does it deterministically: it fetches the scanner's own font and
places one ink point per lit pixel so each cell rasterises onto the intended
glyph.

```
python solve.py https://sketch-scanner-XXXX.inst.<domain>
```

## Technical explanation

Same-origin `<img>` requests send the Captain's cookies (`SameSite=Lax` allows
it for a top-level GET). You never see or need the cookie value — you just borrow
the Captain's browser to make an authenticated request. Classic injection →
request forgery with the victim's session. The flag is never exposed directly:
`/flag` without the Captain's token is always `403`, and the flag is stored
server-side until the Captain's own request releases it.
