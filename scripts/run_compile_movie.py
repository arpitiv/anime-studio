"""CLI runner: 1-Tap 10-Episode 16:9 Full-Screen Manga Movie Compiler from GitHub Releases (v2.8)."""
import os
import sys
import json
import argparse
import requests
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.categories import CATEGORIES
from engine.movie_compiler import compile_season_movie
from engine.releases_store import ensure_season_release, upload_release_asset, update_catalog
from engine.key_pool import send_telegram_message


def fmt_ts(sec: float) -> str:
    sec = int(sec)
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season-id", required=True)
    args = ap.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(root, "data")
    cat_path = os.path.join(data_dir, "catalog.json")
    catalog = json.load(open(cat_path, encoding="utf-8"))
    s_obj = catalog.get("seasons", {}).get(args.season_id)
    if not s_obj or not s_obj.get("episodes"):
        raise RuntimeError(f"No rendered episodes found for season {args.season_id}")

    eps = sorted(s_obj["episodes"], key=lambda x: int(x["ep"]))
    work_dir = os.path.join(root, "_work", f"movie_{args.season_id}")
    os.makedirs(work_dir, exist_ok=True)

    local_files = []
    ep_titles = []
    for ep in eps:
        url = ep.get("movie_16x9_url")
        if not url:
            continue
        p = os.path.join(work_dir, f"ep_{int(ep['ep']):02d}_16x9.mp4")
        print(f"[Movie] Downloading EP {int(ep['ep']):02d} 16:9...")
        r = requests.get(url, timeout=180, stream=True)
        r.raise_for_status()
        with open(p, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 256):
                if chunk:
                    f.write(chunk)
        local_files.append(p)
        ep_titles.append(ep.get("title") or f"Episode {int(ep['ep']):02d}")

    if not local_files:
        raise RuntimeError("No 16:9 episode files available to stitch.")

    cat_cfg = CATEGORIES.get(s_obj.get("category", "action_romance"), CATEGORIES["action_romance"])
    accent_rgb = tuple(cat_cfg.get("accent_rgb", [255, 196, 54]))
    movie_out = os.path.join(work_dir, f"{args.season_id}_FULL_MOVIE_16x9.mp4")
    meta = compile_season_movie(
        season_title=s_obj.get("title", args.season_id),
        episode_paths=local_files,
        out_movie_mp4=movie_out,
        episode_titles=ep_titles,
        accent_rgb=accent_rgb,
        include_chapter_cards=True,
    )

    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    movie_url = ""
    if repo and os.environ.get("GITHUB_TOKEN"):
        rel = ensure_season_release(repo, args.season_id, s_obj.get("title", args.season_id))
        movie_url = upload_release_asset(repo, rel, movie_out, os.path.basename(movie_out))

    chapters_text = meta.get("youtube_chapters", "")
    total_dur = float(meta.get("duration_sec", 0.0))
    movie_entry = {
        "title": f"{s_obj.get('title', args.season_id)} — Full 10-Ep Manga Movie (16:9)",
        "episode_count": len(local_files),
        "total_duration_s": round(total_dur, 1),
        "movie_16x9_url": movie_url,
        "chapters": chapters_text,
        "compiled_at": datetime.now(timezone.utc).isoformat(),
    }
    update_catalog(data_dir, args.season_id, s_obj.get("title", args.season_id), s_obj.get("category", ""), movie_entry, is_movie=True)

    send_telegram_message(
        f"FULL 16:9 MANGA MOVIE COMPILED!\n\n"
        f"Title: {movie_entry['title']}\n"
        f"Episodes Stitched: {len(local_files)} ({fmt_ts(total_dur)})\n\n"
        f"Download Full Movie MP4:\n{movie_url}\n\n"
        f"YouTube Chapters (Copy-Paste):\n{chapters_text[:2500]}"
    )
    print(f"[Movie v2.8] COMPLETE -> {movie_out}")


if __name__ == "__main__":
    main()
