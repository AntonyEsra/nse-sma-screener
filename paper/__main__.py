"""Local operations. No live switch."""
import argparse
import csv
import io
import getpass
import json
import warnings
import sys
import time
from pathlib import Path

from . import brokers, gap, orb, volume, service as svc
from .engine import Blocked, FIELDS, fingerprint, require, validate
from .replay import audit, replay


def main():
    svc.prepare()
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ["run", "kill", "resume", "status", "init", "init-orb", "init-volume", "init-gap", "check", "history"]:
        sub.add_parser(name)
    sub.add_parser("approve-paper").add_argument("digest")
    sub.add_parser("token").add_argument("name", choices=["upstox", "indmoney", "sandbox", "telegram", "chat"])
    sub.add_parser("audit").add_argument("directory")
    sub.add_parser("backtest").add_argument("bars", type=Path)
    h = sub.add_parser("orb-history")
    h.add_argument("broker", choices=["upstox", "indmoney"])
    h.add_argument("instrument")
    h.add_argument("start")
    h.add_argument("end")
    p = sub.add_parser("probe")
    p.add_argument("instrument")
    p.add_argument("quantity", type=int)
    p.add_argument("limit_paise", type=int)
    args = parser.parse_args()
    cmd = args.cmd
    if cmd == "run":
        svc.run()
    elif cmd in ("kill", "resume"):
        ledger = svc.db()
        ledger.halt(cmd == "kill")
        print("Emergency stop latched" if cmd == "kill" else "Stop released. All other gates remain.")
    elif cmd == "status":
        d = svc.read("health.json")
        d["killed_now"] = svc.db().read()["killed"]
        print(json.dumps(d, indent=2))
        require(-5 <= time.time() - svc.datetime.fromisoformat(d["at"]).timestamp() <= 45, "stale heartbeat")
    elif cmd == "token":
        require(sys.stdin.isatty(), "use an interactive local terminal")
        warnings.simplefilter("error", getpass.GetPassWarning)
        value = getpass.getpass("Enter private value locally (hidden) > ").strip()
        require(bool(value) and not any(ch.isspace() for ch in value), "invalid value")
        svc.write(args.name + ".token", value)
    elif cmd == "init-gap":
        blank = dict.fromkeys(sorted(orb.FIELDS | {"symbols"}))
        blank.update(mode="paper", strategy=gap.PROFILE)
        with (svc.HOME / "gap-plan.json").open("x") as f:
            json.dump(blank, f, indent=2)
        print("Blank .paper/gap-plan.json created. No active plan or approval changed.")
    elif cmd in ("init", "init-orb", "init-volume"):
        blank = dict.fromkeys(sorted(orb.FIELDS if cmd != "init" else FIELDS))
        blank["mode"] = "paper"
        if cmd != "init":
            blank["strategy"] = volume.PROFILE if cmd == "init-volume" else "orb"
        with (svc.HOME / "plan.json").open("x") as f:
            json.dump(blank, f, indent=2)
        print("Created blank .paper/plan.json")
    elif cmd in ("check", "approve-paper"):
        c = validate(svc.read("plan.json"))
        digest = fingerprint(c)
        if cmd == "check":
            print(json.dumps(c, indent=2), digest, sep="\n")
        else:
            require(args.digest == digest, "plan changed")
            require(svc.db().read()["profile"] in (None, digest), "existing ledger has another profile")
            svc.write("approval", digest)
            print("Approved this exact paper plan only")
    elif cmd == "audit":
        report = audit(args.directory)
        svc.write("audit.json", report)
        print({k: v for k, v in report.items() if k != "counts"})
    elif cmd in ("history", "backtest"):
        c = validate(svc.read("plan.json"))
        require(c.get("strategy") not in ("orb",volume.PROFILE,gap.PROFILE), "Use paper.orb_test for intraday data")
        if cmd == "history":
            days = [d for d in c["sessions"] if d < str(svc.now().date())]
            require(days, "no completed history")
            svc.write("bars.json", brokers.read_history(c, svc.secret(c["broker"]), days))
            print("Wrote .paper/bars.json")
        else:
            c["sessions"] = [d for d in c["sessions"] if d < str(svc.now().date())]
            result = replay(c, json.loads(args.bars.read_text()))
            svc.write("results.json", result)
            print("Fills", len(result["fills"]), "Net P&L in paise", result["pnl_paise"])
    elif cmd == "orb-history":
        rows = brokers.historical_five(args.broker, args.instrument, svc.secret(args.broker),
                                       args.start, args.end)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["datetime", "symbol", "open", "high", "low", "close", "volume"])
        writer.writerows(rows)
        svc.write("orb-bars.csv", buf.getvalue())
        print(len(rows), "rows in .paper/orb-bars.csv. Verify exchange dates and instrument.")
    elif cmd == "probe":
        require(not svc.db().read()["killed"], "emergency stop")
        token = svc.secret("sandbox")
        # A crash or timeout must not automatically issue a second probe.
        receipt = svc.HOME / "sandbox-attempt"
        with receipt.open("x") as f:
            f.write("Attempt reserved. Check sandbox before any further probe.")
        brokers.sandbox_probe(token, args.instrument, args.quantity, args.limit_paise, "papercheck")
        svc.write("sandbox-attempt", "Sandbox acknowledged")
        print("Sandbox acknowledged")


if __name__ == "__main__":
    try:
        main()
    except Blocked as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit("Stopped safely. Check inputs, permissions or connectivity (" + type(exc).__name__ + ").")
