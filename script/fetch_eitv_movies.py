import json
import os
import re
import sys
import urllib.request
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

SOURCE_URL = "https://raw.githubusercontent.com/eishakilei-bd08/eitv/refs/heads/main/movie.m3u"

FOLDERS = {
    "bangla_movie": "bangla movie",
    "english_movie": "english movie",
    "hindi_movie": "hindi movie",
    "bangla_natok": "bangla natok",
    "sejon": "sejon folder",
    "other": "other movies",
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}


def download_m3u(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as res:
        return res.read().decode("utf-8", errors="replace")


def parse_m3u(text: str) -> list[dict]:
    items = []
    current_extinf = None
    current_opts = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            current_extinf = line
            current_opts = []
        elif line.startswith("#EXTVLCOPT") or line.startswith("#EXTHTTP"):
            current_opts.append(line)
        elif line.startswith("#"):
            continue
        elif current_extinf and line.lower().startswith("http"):
            title = current_extinf.split(",", 1)[-1].strip() if "," in current_extinf else "Untitled"
            logo_m = re.search(r'tvg-logo="([^"]*)"', current_extinf)
            group_m = re.search(r'group-title="([^"]*)"', current_extinf)
            items.append({
                "title": title,
                "group": group_m.group(1).strip() if group_m else "Movies",
                "logo": logo_m.group(1).strip() if logo_m else "",
                "extinf": current_extinf,
                "opts": current_opts,
                "url": line,
            })
            current_extinf = None
            current_opts = []

    seen = set()
    unique_items = []
    for item in items:
        if item["url"] not in seen:
            seen.add(item["url"])
            unique_items.append(item)
    return unique_items


def classify_item(item: dict) -> str:
    title = item.get("title", "").lower()
    group = item.get("group", "").lower()
    url = item.get("url", "").lower()
    combined = f"{title} {group} {url}"

    # ১) বাংলা নাটক / টেলিফিল্ম
    if re.search(r"\b(natok|telefilm|drama)\b|নাটক|টেলিফিল্ম", combined):
        return "bangla_natok"

    # ২) সিজন / সিরিজ / পর্ব
    if re.search(r"\b(season|s\d{1,2}|ep\d{1,3}|episode)\b|সিজন|পর্ব", f"{title} {group}"):
        return "sejon"

    # ৩) বাংলা মুভি (Indian Bangla / Bangla / Bengali)
    if (
        "/indianbangla/" in url
        or "/bangla/" in url
        or "/bengali/" in url
        or re.search(r"\b(bangla|bengali|indian\s*bangla|dhallywood|tollywood)\b|বাংলা|হাতীম|হাতিম", combined)
    ):
        return "bangla_movie"

    # ৪) হিন্দি মুভি
    if (
        "/hindi/" in url
        or "/bollywood/" in url
        or re.search(r"\b(hindi|bollywood)\b|হিন্দি", combined)
    ):
        return "hindi_movie"

    # ৫) ইংলিশ মুভি
    if (
        "/english/" in url
        or "/hollywood/" in url
        or re.search(r"\b(english|hollywood|eng)\b", f"{title} {group}")
        or re.search(r"\b(webrip|bluray|brrip|hdrip|web-dl|x264|x265|hevc|yts|1080p|720p)\b", title)
    ):
        return "english_movie"

    return "other"


def load_json_list(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def merge_unique_by_url(base_list: list[dict], extra_list: list[dict]) -> list[dict]:
    merged = list(base_list)
    seen = {x.get("url") for x in merged if x.get("url")}
    for item in extra_list:
        u = item.get("url")
        if u and u not in seen:
            seen.add(u)
            merged.append(item)
    return merged


def write_playlist_and_json(folder: str, items: list[dict], label: str):
    os.makedirs(folder, exist_ok=True)
    m3u_path = os.path.join(folder, "playlist.m3u")
    json_path = os.path.join(folder, "movies.json")

    lines = [
        "#EXTM3U",
        f"# Category: {label} | Total: {len(items)} | Updated: {datetime.now():%Y-%m-%d %H:%M}",
    ]
    for item in items:
        lines.append(item["extinf"])
        lines.extend(item.get("opts", []))
        lines.append(item["url"])

    with open(m3u_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + ("\n" if items else ""))

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2, ensure_ascii=False)


def main():
    print("Downloading movie.m3u ...")
    text = download_m3u(SOURCE_URL)
    fetched_items = parse_m3u(text)
    print(f"Total unique links found: {len(fetched_items)}")

    current_by_cat = {}
    for key, folder in FOLDERS.items():
        current_by_cat[key] = load_json_list(os.path.join(folder, "movies.json"))

    grouped_fetched = {key: [] for key in FOLDERS}
    for item in fetched_items:
        cat = classify_item(item)
        grouped_fetched[cat].append(item)

    for key, folder in FOLDERS.items():
        merged = merge_unique_by_url(current_by_cat[key], grouped_fetched[key])
        write_playlist_and_json(folder, merged, folder)
        print(f"{folder:<16}: {len(merged)} items")


if __name__ == "__main__":
    main()
