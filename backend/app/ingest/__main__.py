"""Manual ingester entrypoint.

make ingest SOURCE=cbp                      # newest CBP files
make ingest SOURCE=cbp ALL=1                # every robots-allowed CBP series
make ingest SOURCE=cbp FILE=data/raw/cbp/manual/nationwide-drugs-fy20-fy23.csv
make ingest SOURCE=acled SINCE=2018-01-01   # ACLED backfill (incremental without SINCE)
make ingest SOURCE=acled DELETED=1          # ACLED deleted-events reconciliation
make ingest SOURCE=acled-weekly FILE=...    # ACLED weekly aggregate workbook (ADR 0011)
make ingest SOURCE=dataminr                 # First Alert digests in data/raw/dataminr/inbox/
make ingest SOURCE=dataminr FILE=...        # one digest .txt from elsewhere (left in place)
make ingest SOURCE=pixtoday FILE=...        # a PiX events export (owner download; ADR 0010)
make ingest SOURCE=infrastructure FILE=...  # PiX infrastructure export (owner download; ADR 0018)
make ingest SOURCE=atf FILE=...            # ATF Mexico trace report page (owner save; ADR 0019)
make ingest SOURCE=search PROVIDER=gdelt    # topic search (or marginalia; ADR 0010 amdt 5)
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from collections.abc import Callable
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.ingest import (
    acled,
    acled_weekly,
    atf,
    cbp,
    comtrade,
    dataminr,
    designations,
    infrastructure,
    news,
    pixtoday,
    search,
    sesnsp,
    strategic,
)


def _cbp(args: argparse.Namespace) -> int:
    if args.file:
        return cbp.run_local(Path(args.file), snapshot=args.snapshot_date)
    return cbp.run_remote(all_series=args.all)


def _acled(args: argparse.Namespace) -> int:
    if args.deleted:
        return acled.run_deleted()
    if args.reprocess:
        return acled.run_reprocess()
    return acled.run_events(since=args.since)


def _news(args: argparse.Namespace) -> int:
    return news.run_news(args.feed or None, all_years=args.all)


def _search(args: argparse.Namespace) -> int:
    if not args.provider:
        raise SystemExit("search needs --provider gdelt or --provider marginalia")
    return search.run_search(args.provider, args.topic or None)


def _sesnsp(args: argparse.Namespace) -> int:
    if not args.file:
        print("sesnsp imports a downloaded file: pass FILE=... (SharePoint blocks automation)")
        return 2
    through = dt.date.fromisoformat(f"{args.through}-01") if args.through else None
    return sesnsp.run_file(Path(args.file), through=through, snapshot=args.snapshot_date)


def _acled_weekly(args: argparse.Namespace) -> int:
    if not args.file:
        print("acled-weekly imports a downloaded workbook: pass FILE=...")
        return 2
    return acled_weekly.run_file(Path(args.file), snapshot=args.snapshot_date)


def _dataminr(args: argparse.Namespace) -> int:
    return dataminr.run_inbox([Path(args.file)] if args.file else None)


def _pixtoday(args: argparse.Namespace) -> int:
    if not args.file:
        print("pixtoday imports an owner export: pass FILE=... (robots.txt blocks fetching)")
        return 2
    return pixtoday.run_file(Path(args.file))


def _atf(args: argparse.Namespace) -> int:
    if not args.file:
        print("atf imports the owner's saved report page: pass FILE=... (atf.gov blocks fetching)")
        return 2
    return atf.run_file(Path(args.file))


def _comtrade(args: argparse.Namespace) -> int:
    return comtrade.run_comtrade(args.since)


def _infrastructure(args: argparse.Namespace) -> int:
    if not args.file:
        print("infrastructure imports an owner export: pass FILE=... (ADR 0018)")
        return 2
    return infrastructure.run_file(Path(args.file))


def _strategic(args: argparse.Namespace) -> int:
    if not args.file:
        print("strategic imports the owner's PiX export: pass FILE=... (ADR 0011)")
        return 2
    return strategic.run_file(Path(args.file))


INGESTERS: dict[str, Callable[[argparse.Namespace], int]] = {
    "cbp": _cbp,
    "acled": _acled,
    "acled-weekly": _acled_weekly,
    "dataminr": _dataminr,
    "news": _news,
    "pixtoday": _pixtoday,
    "infrastructure": _infrastructure,
    "strategic": _strategic,
    "comtrade": _comtrade,
    "atf": _atf,
    "search": _search,
    "designations": lambda _args: designations.run_designations(),
    "sesnsp": _sesnsp,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.ingest")
    parser.add_argument("source", nargs="?", help="source slug: " + ", ".join(INGESTERS))
    parser.add_argument("--since", type=dt.date.fromisoformat, help="YYYY-MM-DD (backfill start)")
    parser.add_argument(
        "--file",
        help="import a manually downloaded file (cbp, sesnsp, acled-weekly, dataminr, pixtoday, "
        "infrastructure, strategic)",
    )
    parser.add_argument(
        "--snapshot-date",
        type=dt.date.fromisoformat,
        help="override (cbp, sesnsp, acled-weekly --file)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="every allowed file series (cbp); every yearly listing (news FEED=...)",
    )
    parser.add_argument("--deleted", action="store_true", help="deleted-events pull (acled)")
    parser.add_argument("--feed", action="append", help="news feed slug (repeatable)")
    parser.add_argument("--provider", choices=["gdelt", "marginalia"], help="search provider")
    parser.add_argument("--topic", action="append", help="search topic slug (repeatable)")
    parser.add_argument("--through", help="last month with real data, YYYY-MM (sesnsp)")
    parser.add_argument(
        "--reprocess", action="store_true", help="re-apply raw pages on disk (acled)"
    )
    args = parser.parse_args(argv)

    if not args.source:
        parser.error("SOURCE is required (registered: " + ", ".join(INGESTERS) + ")")
    run = INGESTERS.get(args.source)
    if run is None:
        print(f"no ingester registered for {args.source!r}", file=sys.stderr)
        return 2
    configure_logging(get_settings().log_level)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
