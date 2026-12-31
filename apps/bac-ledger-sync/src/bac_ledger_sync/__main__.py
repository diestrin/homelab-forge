"""CLI entrypoint. One subcommand per CronJob, plus a one-off authorize."""

from __future__ import annotations

import argparse
import logging
import sys

from .authorize import authorize
from .config import Config
from .jobs import notices, statements
from .sync import PartialFailure

JOBS = {"notices": notices.run, "statements": statements.run}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bac-ledger-sync")
    parser.add_argument("job", choices=[*sorted(JOBS), "authorize"])
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    if args.job == "authorize":
        return authorize()

    try:
        config = Config.from_env()
    except (RuntimeError, ValueError) as exc:
        logging.error("%s", exc)
        return 2
    if config.dry_run:
        logging.warning("DRY_RUN enabled: the sheet will not be written")

    try:
        JOBS[args.job](config)
    except PartialFailure as exc:
        logging.error("job %s needs attention: %s", args.job, exc)
        return 1
    except Exception:
        logging.exception("job %s failed", args.job)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
