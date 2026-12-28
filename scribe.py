"""Command line of the Scribe: write postmortems from the audit log."""
import argparse
import sys
from pathlib import Path

from core.audit import AUDIT_FILE
from core.postmortem import (
    NoReportError,
    is_incident_id,
    list_incidents,
    parse_time,
    write_postmortem,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Write blameless postmortems.")
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--incident", help="One incident id.")
    which.add_argument("--latest", action="store_true", help="The newest incident.")
    which.add_argument("--all", action="store_true", help="Every incident.")
    parser.add_argument("--impact-start", help="Fault start, for example "
                        "2026-12-28T07:15:25+00:00. A time zone is required.")
    parser.add_argument("--out", type=Path, help="Folder for the files.")
    args = parser.parse_args()

    impact = None
    if args.impact_start:
        impact = parse_time(args.impact_start)
        if impact is None:
            parser.error("--impact-start needs an ISO time with a time zone")
        if args.all:
            parser.error("--impact-start works for one incident only")
    if args.incident and not is_incident_id(args.incident):
        parser.error("--incident must look like inc-20261228-072109-f698")

    ids = [args.incident] if args.incident else list_incidents(AUDIT_FILE)
    if args.latest:
        ids.reverse()
    written = 0
    for incident_id in ids:
        try:
            path = write_postmortem(incident_id, AUDIT_FILE, args.out, impact)
        except NoReportError as exc:
            print(f"SKIPPED  {incident_id}: {exc}")
            continue
        written += 1
        print(f"WRITTEN  {path}")
        if args.latest:
            break
    return 0 if written else 1


if __name__ == "__main__":
    sys.exit(main())
