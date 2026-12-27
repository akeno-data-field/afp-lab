"""Summarize M01 006 Rev.1/Rev.2/Rev.3/Rev.4/Rev.5 logs; never read or print track files or message content."""
import argparse
import collections
import csv
import json
from pathlib import Path


def rows(path):
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"Missing header: {path.name}")
        good, incomplete = [], 0
        for r in reader:
            if None in r or any(v is None for v in r.values()):
                incomplete += 1
            else:
                good.append(r)
        return good, incomplete


def packet_key(r):
    return tuple(r[k] for k in ("src", "dst", "seq", "kind"))


def summarize(path):
    meta = json.loads((path / "session.json").read_text(encoding="utf-8"))
    events, e_bad = rows(path / "events.csv")
    radio, r_bad = rows(path / "radio.csv")
    if meta.get("firmware") not in ("M01-006-Rev1","M01-006-Rev2","M01-006-Rev3","M01-006-Rev4","M01-006-Rev5"):
        raise ValueError("Unsupported log version")
    counts = collections.Counter(r["event"] for r in events)
    rf = collections.Counter(r["event"] for r in radio)
    local = next((r["local"] for r in events if r["event"] == "IDENTITY"), "unknown")
    tx = {packet_key(r) for r in radio if r["event"] == "TX_DONE"}
    rx = {packet_key(r) for r in radio if r["event"] == "RX_FRAME"}
    clean_close = False
    if (path / "complete.json").is_file():
        try:
            clean_close = (path / "complete.json").read_bytes() == b'{"clean_close":true}\n'
        except (ValueError, OSError):
            pass
    report = {
        "firmware": meta.get("firmware"), "nominal_power_dbm": meta.get("power_dbm"),
        "clean_close_marker": clean_close,
        "boot_id": meta.get("boot_id"), "local": local,
        "incomplete_rows": e_bad + r_bad,
        "events": dict(counts), "radio": dict(rf),
        "arm_timeline": [{k: r[k] for k in ("ms", "event", "armed", "a", "b")}
                         for r in events if r["event"].startswith(("ARM_", "DISARM_", "AUTO_DEFAULT_"))],
        "radar_timeline": [{"ms": r["ms"], "event": r["event"], "old_radius_m": r["a"], "new_radius_m": r["b"]}
                           for r in events if r["event"].startswith("RADAR_SCALE_")],
        "notification_timeline": [{k: r.get(k, "") for k in ("ms", "event", "a", "b")}
                                  for r in events if r["event"].startswith(("NOTIFY_", "SOUND_MODE"))],
        "input_timeline": [{k: r.get(k, "") for k in ("ms", "event", "page_name", "a", "b")}
                           for r in events if r["event"] in ("INPUT_PAGE", "KEY_KANA", "KANA_SELECT")],
        "send_timeline": [{k: r.get(k, "") for k in ("ms", "event", "view", "page", "delivery", "tag", "id", "seq", "ack", "fragments", "a", "b", "rtt_ms", "view_name", "page_name", "delivery_name", "wait_reason", "wait_ms")}
                          for r in events if r["event"].startswith(("SEND_", "ENTER_", "DELIVERY_", "AUTO_POSITION_", "RETRY_"))],
        "policy_decisions": dict(collections.Counter(r["decision"] for r in radio if r["event"] == "POLICY")),
    }
    return report, tx, rx


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folders", nargs="+", type=Path)
    a = p.parse_args()
    data = [summarize(d) for d in a.folders]
    output = {"devices": [d[0] for d in data],
              "note": "Missing matching logs are not proof of RF loss; resets or incomplete logs may explain gaps."}
    if len(data) == 2:
        output["cross_check"] = [
            {"direction": f'{data[i][0]["local"]}->{data[1-i][0]["local"]}',
             "tx_done_unique": len(data[i][1]),
             "matching_rx_unique": len(data[i][1] & data[1-i][2]),
             "no_matching_rx_log": len(data[i][1] - data[1-i][2])}
            for i in (0, 1)]
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
