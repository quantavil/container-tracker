# AGENTS.md: container-tracker

Tracks shipping containers across carriers. Container numbers today; B/L and bookings later.
Licensed MIT + No Capture, MITNC-1.1 (`LICENSE`). Use is in `README.md`.

## Hard rules

- **₹0.** No paid APIs, aggregators, hosting or Firecrawl. Nothing that asks for a card.
- **Never invent data.** `not_found`, `unavailable` and `manual` are different outcomes. A
  block, timeout or unreadable page is never `not_found`.

## Stack

Chosen by the owner on 2026-12-28.

- Python 3.12+ with `uv` for packages (`uv add`, never `pip`; no pinned versions by hand).
- Runtime dependencies: `curl_cffi` (browser-like requests) and `selectolax` (HTML). Everything
  else is the standard library: `sqlite3`, `http.server`, `argparse`, `dataclasses`.
- Maersk's Akamai telemetry helper is the exception: Bun + `jsdom` 24 (`bun install`; JS deps in
  `package.json` / `bun.lock`). Keep jsdom on 24.x: 31.x fails under Bun with
  `undiciInterceptors.decompress is not a function`. `carriers/maersk_telemetry.mjs` is fed the
  page HTML and Akamai scripts on stdin by `carriers/maersk.py`. Always run it in the `bwrap`
  sandbox: jsdom does not contain page scripts.
- The system `curl` for HMM only, which resets `curl_cffi`.
- Check current docs (Context7) before using a library API.
- `agent-browser` is for agents inspecting sites, not for the program. Close it afterwards.

## Browser facts

`browser.py` drives CloakBrowser over the CDP pipe, for Hapag-Lloyd and CMA CGM only. Neither
works with `curl_cffi` or jsdom (403 on the page itself, checked 2026-12-28).

- Browser binary: `~/.local/bin/cloakbrowser-chrome` (CloakBrowser), with
  `--fingerprint-platform=windows`.
- The free tier has **one concurrent seat shared by both machines**. A process that exits
  without closing the browser leaks it for about 4 minutes, and the next launch
  fails with `Chrome process closed the pipe`. Close on every exit path, including signals.
- Use an ephemeral or project-owned data directory, never the logged-in
  `~/.local/share/agent-browser/profile`, and no extensions (the ad blocker blocks Hapag).
- Chrome finds the user's fonts through `XDG_DATA_HOME`. To test with a throwaway data folder,
  link `fonts` into it, or Cloudflare blocks Hapag.
- A few refused non-browser requests to CMA CGM got the whole IP a DataDome captcha. Do not probe
  it in bursts.
- CMA CGM result pages echo the visitor's IP address. Delete captures after use.

## Code conventions

- One module per carrier in `src/container_tracker/carriers/`, each with a pure `parse()` and a
  thin `lookup()`, registered in `carriers/__init__.py`.
- Parsers validate the reply shape and raise `Unavailable` on anything unexpected.
- Only carrier modules know carrier field names; everything else uses `model.py`.
- Keep dates as the carrier's local date and time. Do not invent time zones.
- Full type hints, mypy strict. Small files, no speculative abstraction.
- Test fixtures are made up. Never commit a captured reply.

## Commands

```sh
uv sync && bun install   # bun and bwrap are required (Maersk)
uv run pytest            # offline, made-up replies only
uv run ruff check .
uv run mypy
uv run tracker track <number> [carrier]
uv run tracker serve     # http://127.0.0.1:8765
```

A carrier is "working" only after a live lookup returned real data that the parser read.
