# Container tracker

Look up shipping containers across carriers, from the command line or a local web page. Saved
containers keep their move history.

## Setup

Needs [uv](https://docs.astral.sh/uv/) and `curl` with HTTP/2. Maersk also needs [Bun](https://bun.sh/)
and `bwrap` (bubblewrap), which sandboxes its telemetry helper.

```sh
uv sync
bun install
```

## Use

```sh
uv run tracker track MSCU5285725            # finds the carrier
uv run tracker track EGHU9123457 evergreen  # or name it
uv run tracker track MSCU5285725 --json
uv run tracker list                         # saved containers
uv run tracker refresh                      # recheck those not delivered
uv run tracker remove MSCU5285725
uv run tracker serve                        # http://127.0.0.1:8765, --port to change
```

The web page takes one or many numbers. Click a row to see its history.

## Carriers

| Carrier | What happens | Limits |
|---|---|---|
| Evergreen | Looked up | Gives only the latest move; history builds up as you refresh |
| MSC | Looked up | An unknown number shows as `unavailable` |
| HMM | Looked up with the system `curl` | Only "invalid number" is understood; a real reply is saved for writing the parser |
| ONE | Looked up | None |
| Maersk | Looked up | Mints Akamai telemetry with Bun + jsdom in a `bwrap` sandbox; needs `bun install` |
| Hapag-Lloyd | Link to the carrier's page | Cloudflare Turnstile; official API needs a subscription |
| CMA CGM | Link to the carrier's page | DataDome captcha |

## Results

| Result | Meaning |
|---|---|
| `found` | The carrier returned moves |
| `not_found` | The carrier you asked says it has no such container |
| `unavailable` | Blocked, timed out or an unreadable reply. Try later. Exit code 2 |
| `manual` | Check it yourself on the carrier's page |

A delivered container is not rechecked. To track a new trip of the same box, `remove` it first.
Only container numbers are supported, not B/L or booking numbers.

## Data and privacy

Shipments are stored in `~/.local/share/container-tracker/` (or `$XDG_DATA_HOME`). A container
number is sent only to the carriers being asked. When you name none, that can be every carrier
that is looked up. The web page listens on this computer only and has no login, so do not expose
it to a network.

Carrier sites change without notice, and their terms may restrict automated lookups. Use at your
own risk.

## Development

```sh
uv run pytest        # offline, made-up replies
uv run ruff check .
uv run mypy
```

The Maersk helper tests are skipped unless Bun, `bwrap` and `node_modules` are present.

## License

[MIT + No Capture (MITNC-1.1)](LICENSE): MIT-style, except for AI labs that meet the exclusion
conditions in Section 2. Source-available, not an OSI open source licence.
