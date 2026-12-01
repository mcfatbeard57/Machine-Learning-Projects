"""Command line helpers.

    python -m habitat.cli sync                 # pull everything now
    python -m habitat.cli import-kindle PATH   # Amazon export zip / folder / CSV
    python -m habitat.cli google-probe         # print raw Google Health responses (debug field names)
    python -m habitat.cli state                # print today's streaks + insights
    python -m habitat.cli demo on|off          # force demo data on / wipe it
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import service
from .connectors import google_health, kindle
from .db import get_store
from .demo import seed_demo
from .settings import get_settings
from .sync import run_all
from .vision import seed_goals_from_config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="habitat")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sync")
    p_imp = sub.add_parser("import-kindle")
    p_imp.add_argument("path", type=Path)
    p_probe = sub.add_parser("google-probe")
    p_probe.add_argument("--days", type=int, default=7)
    sub.add_parser("state")
    p_demo = sub.add_parser("demo")
    p_demo.add_argument("mode", choices=["on", "off"])
    args = parser.parse_args(argv)

    settings, store = get_settings(), get_store()
    seed_goals_from_config(settings, store)
    if args.cmd == "sync":
        out = run_all(settings, store)
    elif args.cmd == "import-kindle":
        out = kindle.import_path(store, args.path, settings.tz)
    elif args.cmd == "google-probe":
        out = google_health.probe(settings, store, days=args.days)
    elif args.cmd == "state":
        st = service.build_state(settings, store)
        out = {
            "demo": st["demo"],
            "streaks": {k: f"{v['current']} (best {v['best']}){' done' if v['done_today'] else ''}" for k, v in st["streaks"].items()},
            "avatar": st["avatar"]["label"],
            "insights": [c["text"] for c in st["insights"]["cards"]],
            "companions": {c["name"]: c["message"]["text"] for c in st["companions"]},
        }
    else:  # demo
        if args.mode == "on":
            store.kv_delete("demo_dismissed")
            out = seed_demo(store, settings.today(), settings.tz)
        else:
            store.kv_set("demo_dismissed", True)
            out = {"removed": store.clear_demo()}
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
