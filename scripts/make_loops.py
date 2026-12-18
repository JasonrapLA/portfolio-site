#!/usr/bin/env python3
"""Make short silent tile loops for featured projects.

For each featured project in _projects/, take its first film (or the one named by
`loop_video`, counted from 1), pick a few seconds (from `loop_start`, e.g. "0:42",
or automatically), and write a small MP4 to loops/<slug>.mp4. The project's front
matter gets `loop:` and `loop_key:`; a project whose key is unchanged is skipped.

Usage: python scripts/make_loops.py [--force] [--only SLUG] [--local SLUG=path.mp4]
"""
import argparse, json, os, re, subprocess, sys, tempfile, urllib.request
import numpy as np
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = os.path.join(ROOT, "_projects")
LOOPS = os.path.join(ROOT, "loops")
LENGTH = 4.5          # seconds per loop
W, H = 960, 600       # 16:10, the tile shape


def front_matter(path):
    text = open(path, encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    return (yaml.safe_load(m.group(1)) or {}), m.group(1), m.group(2)


def set_fields(path, fields):
    _, head, body = front_matter(path)
    lines = head.split("\n")
    for key, val in fields.items():
        line = f'{key}: {json.dumps(val, ensure_ascii=False)}'
        idx = next((i for i, l in enumerate(lines) if l.startswith(key + ":")), None)
        if idx is not None:
            lines[idx] = line
        else:
            hero = next((i for i, l in enumerate(lines) if l.startswith("hero:")), len(lines) - 1)
            lines.insert(hero + 1, line)
    with open(path, "w", encoding="utf-8") as f:
        f.write("---\n" + "\n".join(lines) + "\n---\n" + body)


def to_seconds(s):
    if s is None or str(s).strip() == "":
        return None
    parts = [float(p) for p in str(s).strip().split(":")]
    sec = 0.0
    for p in parts:
        sec = sec * 60 + p
    return sec


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", path], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def vimeo_download(url, dest_dir):
    """Official route: the Vimeo API returns file links for videos on the token owner's account."""
    token = "".join(os.environ.get("VIMEO_TOKEN", "").split())
    if not token:
        raise RuntimeError("Vimeo needs a VIMEO_TOKEN secret (see README)")
    vid = re.search(r"vimeo\.com/(?:video/)?(\d+)", url).group(1)
    req = urllib.request.Request(f"https://api.vimeo.com/videos/{vid}?fields=download,files,name",
                                 headers={"Authorization": f"bearer {token}",
                                          "Accept": "application/vnd.vimeo.*+json;version=3.4"})
    try:
        meta = json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Vimeo API said {e.code} for video {vid}")
    opts = [f for f in (meta.get("download") or []) + (meta.get("files") or [])
            if f.get("link") and (f.get("height") or 0) > 0 and "mp4" in (f.get("type") or "video/mp4")]
    if not opts:
        raise RuntimeError(f"no downloadable files for video {vid}: not on your Vimeo account, or your plan doesn't include file access")
    fit = [f for f in opts if f["height"] <= 1080]
    best = max(fit, key=lambda f: f["height"]) if fit else min(opts, key=lambda f: f["height"])
    dest = os.path.join(dest_dir, "src.mp4")
    with urllib.request.urlopen(best["link"], timeout=600) as r, open(dest, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    return dest


def download(url, dest_dir):
    if "vimeo.com" in url:
        return vimeo_download(url, dest_dir)
    out = os.path.join(dest_dir, "src.%(ext)s")
    r = subprocess.run(["yt-dlp", "--no-playlist", "--no-progress",
                        "-f", "bv*[height<=720]/b[height<=720]/bv*/b", "-o", out, url],
                       capture_output=True, text=True)
    files = [f for f in os.listdir(dest_dir) if f.startswith("src.") and not f.endswith(".part")]
    if r.returncode == 0 and files:
        return os.path.join(dest_dir, files[0])
    if "not a bot" in (r.stderr or ""):
        raise RuntimeError("YouTube blocks downloads from GitHub's servers; attach the film file instead")
    err = [l for l in (r.stderr or "").splitlines() if "ERROR" in l] or (r.stderr or "").splitlines()[-2:]
    raise RuntimeError(" / ".join(err)[:300])


def auto_start(path):
    """Pick a lively single shot from the middle of the film."""
    d = duration(path)
    fps = 6
    sw, sh = 64, 36
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf",
                          f"fps={fps},scale={sw}:{sh},format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, np.uint8)
    n = len(frames) // (sw * sh)
    if n < fps * 8:
        return max(0.0, d / 2 - LENGTH / 2)
    frames = frames[: n * sw * sh].reshape(n, sh, sw).astype(np.float32)
    diff = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))      # motion between frames
    bright = frames.mean(axis=(1, 2))
    cut_thr = max(30.0, np.percentile(diff, 98))
    cuts = diff > cut_thr
    win = int(LENGTH * fps)
    lo, hi = int(0.12 * n), int(0.88 * n) - win
    best, best_i = -1e9, None
    for i in range(max(lo, 0), max(hi, lo + 1)):
        seg = slice(i, i + win)
        c = cuts[seg].sum()
        if bright[seg].mean() < 28:           # too dark
            continue
        motion = diff[seg][~cuts[seg]].mean() if (~cuts[seg]).any() else 0
        if motion < 1.0:                      # title cards, freeze frames
            continue
        score = motion - 6.0 * c - 0.02 * abs(i - n / 2) / fps
        if score > best:
            best, best_i = score, i
    if best_i is None:
        return max(0.0, d / 2 - LENGTH / 2)
    return best_i / fps


def encode(src, start, dest):
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
          f"fps=24,format=yuv420p")
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.2f}", "-i", src, "-t", str(LENGTH),
         "-an", "-vf", vf, "-c:v", "libx264", "-preset", "slow", "-crf", "27",
         "-profile:v", "high", "-movflags", "+faststart", dest])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only")
    ap.add_argument("--local", action="append", default=[], help="SLUG=path to use instead of downloading")
    a = ap.parse_args()
    local = dict(x.split("=", 1) for x in a.local)
    os.makedirs(LOOPS, exist_ok=True)
    report = []
    for name in sorted(os.listdir(PROJECTS)):
        if not name.endswith(".md"):
            continue
        slug = name[:-3]
        if a.only and slug != a.only:
            continue
        path = os.path.join(PROJECTS, name)
        fm, _, _ = front_matter(path)
        if not fm.get("featured"):
            continue
        vids = fm.get("videos") or []
        if not vids and fm.get("video"):
            vids = [{"url": fm["video"]}]
        if not vids:
            report.append((slug, "skipped: no film"))
            continue
        pick = int(fm.get("loop_video") or 1)
        url = vids[min(max(pick, 1), len(vids)) - 1]["url"]
        start_req = fm.get("loop_start")
        key = f"{url}|{start_req or 'auto'}"
        out = os.path.join(LOOPS, slug + ".mp4")
        if not a.force and fm.get("loop_key") == key and os.path.exists(out):
            report.append((slug, "unchanged"))
            continue
        try:
            with tempfile.TemporaryDirectory() as tmp:
                src = local.get(slug) or download(url, tmp)
                start = to_seconds(start_req)
                how = "your timecode"
                if start is None:
                    start, how = auto_start(src), "auto"
                encode(src, start, out)
            set_fields(path, {"loop": f"/loops/{slug}.mp4", "loop_key": key})
            mm, ss = divmod(int(round(start)), 60)
            report.append((slug, f"made from {mm}:{ss:02d} ({how}), {os.path.getsize(out)//1024} KB"))
        except Exception as e:  # keep going with the other projects
            report.append((slug, f"FAILED: {e}"))
    lines = ["| Project | Result |", "|---|---|"] + [f"| {s} | {r} |" for s, r in report]
    print("\n".join(lines))
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a") as f:
            f.write("## Tile loops\n\n" + "\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
