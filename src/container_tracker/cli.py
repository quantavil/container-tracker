"""tracker track|list|refresh|remove|serve"""

import argparse
import json
import signal
import sys
import time
from dataclasses import asdict

from . import browser, iso6346
from .carriers import CARRIERS, hmm
from .model import Result
from .paths import data_dir
from .server import make_server
from .store import Store
from .tracker import lookup


def show(result: Result, history: bool = True) -> None:
    print(f"{result.number}  {result.carrier}  {result.outcome}")
    if result.outcome == "found":
        print(f"  {result.status} | {result.location} | {result.date}")
        seaport_info = (
            (f"{result.seaport_eta} ({result.seaport})" if result.seaport else result.seaport_eta)
            if result.seaport_eta else "-"
        )
        print(f"  ETA {result.eta or '-'} | Port ETA {seaport_info} | POD {result.pod or '-'} | vessel {result.vessel or '-'}")
        for event in result.events if history else []:
            planned = " (planned)" if event.planned else ""
            print(f"    {event.date}  {event.name} | {event.location}{planned}")
    if result.reason:
        print(f"  {result.reason}")
    if result.outcome != "found" and result.link:
        print(f"  {result.link}")


def arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tracker", description="Track shipping containers.")
    commands = parser.add_subparsers(dest="command", required=True)
    track = commands.add_parser("track", help="look up one container")
    track.add_argument("number")
    track.add_argument("carrier", nargs="?", choices=list(CARRIERS))
    track.add_argument("--json", action="store_true")
    commands.add_parser("list", help="show saved containers")
    commands.add_parser("refresh", help="recheck saved containers that are not delivered")
    commands.add_parser("remove", help="forget a container").add_argument("number")
    serve = commands.add_parser("serve", help="start the local web page")
    serve.add_argument("--port", type=int, default=8765)
    return parser


def track(store: Store, args: argparse.Namespace) -> int:
    try:
        result = lookup(store, args.number, args.carrier)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(asdict(result), indent=2))
    else:
        show(result)
    return 2 if result.outcome == "unavailable" else 0


def refresh(store: Store, args: argparse.Namespace) -> int:
    pending = [saved for saved in store.all() if not saved["delivered"]]
    status = 0
    for index, saved in enumerate(pending):
        if index:
            time.sleep(5)  # polite traffic
        result = lookup(store, saved["number"], saved["carrier"])
        show(result, history=False)
        if result.outcome == "unavailable":
            status = 2
    return status


def remove(store: Store, args: argparse.Namespace) -> int:
    number = iso6346.normalize(args.number)
    removed = store.remove(number)
    if iso6346.is_valid(number) and hmm.reply_file(number).is_file():
        hmm.reply_file(number).unlink()
        removed = True
    if not removed:
        print(f"{number} is not saved", file=sys.stderr)
    return 0 if removed else 1


def serve(store: Store, args: argparse.Namespace) -> None:
    with make_server(store, args.port) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            browser.shutdown()  # request threads are killed at exit, before they could close it


def main() -> None:
    args = arguments().parse_args()
    for stop in (signal.SIGTERM, signal.SIGHUP):  # exit normally, so an open browser is closed
        signal.signal(stop, lambda number, frame: sys.exit(128 + number))
    store = Store(data_dir() / "tracker.db")
    if args.command == "track":
        sys.exit(track(store, args))
    elif args.command == "refresh":
        sys.exit(refresh(store, args))
    elif args.command == "serve":
        serve(store, args)
    elif args.command == "remove":
        sys.exit(remove(store, args))
    else:
        for saved in store.all():
            print(f"{saved['number']}  {saved['carrier']}  {saved['status']} | {saved['location']} | "
                  f"Port ETA {saved['seaport_eta'] or '-'} | ETA {saved['eta'] or '-'} | checked {saved['checked_at']}")
