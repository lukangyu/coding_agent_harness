from __future__ import annotations

import argparse
import json
from pathlib import Path

from coding_agent_harness.config.loader import ConfigLoader
from coding_agent_harness.eval.replay import replay_events


def main() -> int:
    parser = argparse.ArgumentParser(prog="coding-agent-harness")
    subparsers = parser.add_subparsers(dest="command", required=True)

    config_check = subparsers.add_parser("config-check")
    config_check.add_argument("--workspace", required=True)

    replay = subparsers.add_parser("replay")
    replay.add_argument("--events", required=True)

    args = parser.parse_args()
    if args.command == "config-check":
        snapshot = ConfigLoader().load(Path(args.workspace))
        print(json.dumps({"config_snapshot_id": snapshot.config_snapshot_id, "combined_hash": snapshot.combined_hash}, sort_keys=True))
        return 0
    if args.command == "replay":
        for event in replay_events(Path(args.events)):
            print(f"{event.sequence}: {event.event_type}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
