"""CLI runner: Stage 4 — Render Connected 9:16 Short + 16:9 Clean Movie Episode -> GitHub Releases -> Telegram."""
import os
import sys
import json
import argparse
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.categories import CATEGORIES
from engine.showrunner import write_episode_storyboard
from engine.art_engine import generate_square_panel
from engine.voice_engine import generate_act_audio
from engine.compositor import render_episode_dual
from engine.releases_store import ensure_season_release, upload_release_asset, update_catalog
from engine.key_pool import send_telegram_message


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season-id", required=True)
    ap.add_argument("--ep", type=int, default=0, help="0 = auto-pick next unrendered episode")
    ap.add_argument("--count", type=int, default=1, help="Batch ahead-render count (1-5)")
    args = ap.parse_args()
    if args.count > 1:
        import subprocess
        n_batch = max(1, min(5, int(args.count)))
        for step in range(n_batch):
            ep_arg = str(args.ep + step) if args.ep > 0 else "0"
            print(f"[Batch Render {step+1}/{n_batch}] season={args.season_id} ep={ep_arg}")
            r = subprocess.run([sys.executable, __file__, "--season-id", args.season_id, "--ep", ep_arg, "--count", "1"])
            if r.returncode != 0:
                raise SystemExit(r.returncode)
        return

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(root, "data")
    cat_path = os.path.join(data_dir, "catalog.json")
    catalog = json.load(open(cat_path, encoding="utf-8")) if os.path.exists(cat_path) else {"seasons": {}}

    ep_num = args.ep
    if ep_num <= 0:
        rendered = {int(e["ep"]) for e in catalog.get("seasons", {}).get(args.season_id, {}).get("episodes", [])}
        ep_num = 1
        while ep_num in rendered and ep_num <= 30:
            ep_num += 1
        if ep_num > 30:
            print(f"[Render] All 30 episodes of {args.season_id} are already rendered!")
            return

    print(f"[Render] Starting {args.season_id} EP {ep_num:02d}")
    sb = write_episode_storyboard(args.season_id, ep_num, data_dir)
    cat_cfg = CATEGORIES.get(sb.get("category", "action_romance"), CATEGORIES["action_romance"])

    work_dir = os.path.join(root, "_work", f"{args.season_id}_ep{ep_num:02d}")
    os.makedirs(work_dir, exist_ok=True)

    # 1. Generate 20 Option A Square Master Panels (1 new photo every 2-3s) (1024x1024) with deterministic Character Seeds
    char_a_seed = int(sb.get("char_a", {}).get("seed", 424242))
    char_b_seed = int(sb.get("char_b", {}).get("seed", 848484))
    panel_paths = {}
    for idx, panel in enumerate(sb.get("panels", [])[:28], start=1):
        pid = panel.get("id") or f"p{idx}"
        focus = (panel.get("focus_char") or "A").upper()
        base_seed = char_b_seed if focus == "B" else char_a_seed
        p_out = os.path.join(work_dir, f"{pid}.png")
        generate_square_panel(
            prompt=panel.get("prompt", cat_cfg["art_style"]),
            out_path=p_out,
            seed=base_seed + idx,
            accent_rgb=cat_cfg["accent_rgb"],
        )
        panel_paths[pid] = p_out

    # 2. Generate 2-Speaker Hinglish Anime Dub (Act 1 + Act 2)
    spk_a = sb.get("char_a", {}).get("name", "KAEL")
    spk_b = sb.get("char_b", {}).get("name", "AIRA")
    act1_wav = os.path.join(work_dir, "act1.wav")
    act2_wav = os.path.join(work_dir, "act2.wav")
    generate_act_audio(
        sb.get("act1_dialogue", []),
        spk_a, cat_cfg["voices"]["A"],
        spk_b, cat_cfg["voices"]["B"],
        cat_cfg["edge_voices"]["A"], cat_cfg["edge_voices"]["B"],
        act1_wav,
    )
    generate_act_audio(
        sb.get("act2_dialogue", []),
        spk_a, cat_cfg["voices"]["A"],
        spk_b, cat_cfg["voices"]["B"],
        cat_cfg["edge_voices"]["A"], cat_cfg["edge_voices"]["B"],
        act2_wav,
    )

    # 3. Render BOTH 9:16 Vertical Short AND 16:9 Full-Screen Clean Movie Episode
    out_9 = os.path.join(work_dir, f"{args.season_id}_ep{ep_num:02d}_9x16.mp4")
    out_16 = os.path.join(work_dir, f"{args.season_id}_ep{ep_num:02d}_16x9.mp4")
    clean_dur, short_dur = render_episode_dual(sb, panel_paths, act1_wav, act2_wav, out_9, out_16, work_dir)

    # 4. Upload to GitHub Releases (₹0 permanent storage) & update catalog.json
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    url_9, url_16 = "", ""
    if repo and os.environ.get("GITHUB_TOKEN"):
        rel = ensure_season_release(repo, args.season_id, sb.get("season_title", args.season_id))
        url_9 = upload_release_asset(repo, rel, out_9, os.path.basename(out_9))
        url_16 = upload_release_asset(repo, rel, out_16, os.path.basename(out_16))

    entry = {
        "ep": ep_num,
        "title": sb.get("episode_title", f"Episode {ep_num}"),
        "youtube_title": sb.get("youtube_title", ""),
        "caption_hashtags": sb.get("caption_hashtags", ""),
        "short_9x16_url": url_9,
        "movie_16x9_url": url_16,
        "short_duration_s": short_dur,
        "clean_duration_s": clean_dur,
        "rendered_at": datetime.now(timezone.utc).isoformat(),
    }
    update_catalog(data_dir, args.season_id, sb.get("season_title", args.season_id), sb.get("category", "action_romance"), entry)

    # 5. Send ready-to-upload notification to Telegram!
    tg_text = (
        f"🔥 {sb.get('season_title')} — EP {ep_num:02d} READY! ({short_dur}s)\n\n"
        f"📌 Title:\n{sb.get('youtube_title', '')}\n\n"
        f"📝 Caption & Hashtags:\n{sb.get('caption_hashtags', '')}\n\n"
        f"📱 Download 9:16 Short (YT Shorts / IG Reels):\n{url_9 or '(Uploaded to GitHub Releases)'}\n\n"
        f"🎬 Saved 16:9 Movie Cut for Full Movie Compiler!"
    )
    send_telegram_message(tg_text)
    print(f"[Render] COMPLETE: {args.season_id} EP {ep_num:02d}")


if __name__ == "__main__":
    main()
