"""CLI runner: 1-Tap 16:9 Full-Screen Movie Compiler from GitHub Releases."""
import os
import sys
import json
import argparse
import subprocess
import requests
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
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
    chapters = []
    cursor_s = 0.0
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
        chapters.append(f"{fmt_ts(cursor_s)} Episode {int(ep['ep']):02d} — {ep.get('title', '')}")
        cursor_s += float(ep.get("clean_duration_s", 56.0))

    if not local_files:
        raise RuntimeError("No 16:9 episode files available to stitch.")

    concat_txt = os.path.join(work_dir, "concat.txt")
    with open(concat_txt, "w", encoding="utf-8") as f:
        for p in local_files:
            f.write(f"file '{p}'\n")

    movie_out = os.path.join(work_dir, f"{args.season_id}_FULL_MOVIE_16x9.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt, "-c", "copy", movie_out],
        check=True,
    )

    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    movie_url = ""
    if repo and os.environ.get("GITHUB_TOKEN"):
        rel = ensure_season_release(repo, args.season_id, s_obj.get("title", args.season_id))
        movie_url = upload_release_asset(repo, rel, movie_out, os.path.basename(movie_out))

    chapters_text = "\n".join(chapters)
    movie_entry = {
        "title": f"{s_obj.get('title', args.season_id)} — Full Anime Movie (16:9)",
        "episode_count": len(local_files),
        "total_duration_s": round(cursor_s, 1),
        "movie_16x9_url": movie_url,
        "chapters": chapters_text,
        "compiled_at": datetime.now(timezone.utc).isoformat(),
    }
    update_catalog(data_dir, args.season_id, s_obj.get("title", args.season_id), s_obj.get("category", ""), movie_entry, is_movie=True)

    send_telegram_message(
        f"🎬 FULL 16:9 ANIME MOVIE COMPILED!\n\n"
        f"Title: {movie_entry['title']}\n"
        f"Episodes Stitched: {len(local_files)} ({fmt_ts(cursor_s)})\n\n"
        f"📥 Download Full Movie MP4:\n{movie_url}\n\n"
        f"📑 YouTube Chapters (Copy-Paste):\n{chapters_text[:2500]}"
    )
    print(f"[Movie] COMPLETE -> {movie_out}")


if __name__ == "__main__":
    main()
