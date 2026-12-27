"""CLI runner: Per-Channel Scheduled Autopilot Tick (checks IST clock vs each channel's schedule_time_ist)."""
import os
import sys
import json
import subprocess
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.key_pool import send_telegram_message

IST = timezone(timedelta(hours=5, minutes=30))


def _hhmm_to_min(hhmm: str) -> int:
    try:
        h, m = hhmm.strip().split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return 18 * 60


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(root, "data")
    ch_path = os.path.join(data_dir, "channels.json")
    cat_path = os.path.join(data_dir, "catalog.json")

    if not os.path.exists(ch_path):
        print("[Autopilot] data/channels.json missing, exiting.")
        return

    now_ist = datetime.now(IST)
    today_ist = now_ist.strftime("%Y-%m-%d")
    now_mins = now_ist.hour * 60 + now_ist.minute
    print(f"[Autopilot] Tick at {now_ist.strftime('%Y-%m-%d %H:%M IST')} ({now_mins} mins)")

    doc = json.load(open(ch_path, encoding="utf-8"))
    catalog = json.load(open(cat_path, encoding="utf-8")) if os.path.exists(cat_path) else {"seasons": {}}

    rendered_any = False
    for ch in doc.get("channels", []):
        cid = ch.get("id")
        sid = ch.get("active_series_id", "")
        if not sid:
            continue
        if not ch.get("bible_approved") or not ch.get("autopilot_enabled") or ch.get("status") != "active_autopilot":
            continue
        if ch.get("last_auto_render_date_ist") == today_ist:
            print(f"[Autopilot] {cid} already rendered today ({today_ist}), skipping.")
            continue

        sched_str = ch.get("schedule_time_ist", "18:00")
        sched_mins = _hhmm_to_min(sched_str)
        if now_mins < sched_mins:
            print(f"[Autopilot] {cid} scheduled for {sched_str} IST (not due yet).")
            continue

        # Find next unrendered episode (1..10)
        rendered_eps = {int(e["ep"]) for e in catalog.get("seasons", {}).get(sid, {}).get("episodes", [])}
        next_ep = 1
        while next_ep in rendered_eps and next_ep <= 10:
            next_ep += 1

        if next_ep > 10:
            ch["status"] = "completed"
            ch["autopilot_enabled"] = False
            send_telegram_message(
                f"🏆 ALL 10 EPISODES COMPLETE!\n"
                f"📺 {ch.get('name')} · {ch.get('active_series_title')}\n"
                f"🍿 Ab app me jaake 1-Tap 'Compile 10-Min 16:9 Movie' dabao!"
            )
            continue

        print(f"[Autopilot] DUE! Rendering {cid} -> {sid} EP {next_ep:02d} (scheduled {sched_str} IST)")
        cmd = [sys.executable, os.path.join(root, "scripts", "run_render_episode.py"), "--season-id", sid, "--ep", str(next_ep)]
        res = subprocess.run(cmd)
        if res.returncode == 0:
            ch["last_auto_render_date_ist"] = today_ist
            rendered_any = True
            if next_ep >= 10:
                ch["status"] = "completed"
                ch["autopilot_enabled"] = False
                send_telegram_message(
                    f"🏆 SEASON FINALE RENDERED (EP 10/10)!\n"
                    f"📺 {ch.get('name')} · {ch.get('active_series_title')}\n"
                    f"🍿 10-Min 16:9 Full Movie compile karne ke liye ready hai!"
                )
            # Save progress immediately after each channel render
            with open(ch_path, "w", encoding="utf-8") as f:
                json.dump(doc, f, indent=2, ensure_ascii=False)
            catalog = json.load(open(cat_path, encoding="utf-8")) if os.path.exists(cat_path) else {"seasons": {}}
        else:
            print(f"[Autopilot] Render failed for {cid} ({sid} EP {next_ep:02d}) with exit code {res.returncode}")

    with open(ch_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)

    print(f"[Autopilot] Tick finished. Rendered any: {rendered_any}")


if __name__ == "__main__":
    main()
