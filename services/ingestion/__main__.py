import argparse
import logging
import sys

from ingestion.price import backfill_prices, parse_month


def main() -> int:
    parser = argparse.ArgumentParser(prog="ingestion")
    commands = parser.add_subparsers(dest="command", required=True)
    backfill = commands.add_parser("backfill", help="Backfill Energy-Charts prices")
    backfill.add_argument("--zones", required=True)
    backfill.add_argument("--start", required=True, type=parse_month)
    backfill.add_argument("--end", required=True, type=parse_month)
    backfill.add_argument("--output-dir", default="data/bronze/energy_charts/price")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    backfill_prices(
        zones=[zone.strip() for zone in args.zones.split(",") if zone.strip()],
        start=args.start,
        end=args.end,
        output_dir=args.output_dir,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
