import urllib.request
import json
import os
import re
import sys
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

SOURCE_URL = "https://raw.githubusercontent.com/eishakilei-bd08/eitv/refs/heads/main/movie.m3u"

OLD_DIR = "old movei"
NEW_DIR = "new movei"

OLD_M3U = os.path.join(OLD_DIR, "movies.m3u")
OLD_JSON = os.path.join(OLD_DIR, "movies.json")

NEW_M3U = os.path.join(NEW_DIR, "movies.m3u")
NEW_JSON = os.path.join(NEW_DIR, "movies.json")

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

    # Deduplicate by URL while preserving order
    seen = set()
    unique_items = []
    for item in items:
        if item["url"] not in seen:
            seen.add(item["url"])
            unique_items.append(item)
    return unique_items


def load_json_list(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_folder_outputs(folder: str, m3u_path: str, json_path: str, items: list[dict], label: str):
    os.makedirs(folder, exist_ok=True)
    lines = [
        "#EXTM3U",
        f"# Folder: {label} | Total: {len(items)} | Updated: {datetime.now():%Y-%m-%d %H:%M}",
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
    print(f"Total unique movie links found: {len(fetched_items)}")

    existing_old = load_json_list(OLD_JSON)
    existing_new = load_json_list(NEW_JSON)

    # First-time bootstrap: if neither folder has data yet, save all as base in "old movei"
    if not existing_old and not existing_new:
        save_folder_outputs(OLD_DIR, OLD_M3U, OLD_JSON, fetched_items, "old movei")
        save_folder_outputs(NEW_DIR, NEW_M3U, NEW_JSON, [], "new movei")
        print(f"Initial sync complete: {len(fetched_items)} saved in '{OLD_DIR}/', 0 in '{NEW_DIR}/'.")
        return

    known_urls = {x.get("url") for x in existing_old if x.get("url")} | {
        x.get("url") for x in existing_new if x.get("url")
    }

    brand_new = [item for item in fetched_items if item["url"] not in known_urls]

    # Merge any previous "new movei" into "old movei" and put freshly discovered ones in "new movei"
    updated_old = existing_old + [x for x in existing_new if x.get("url") not in {u.get("url") for u in existing_old}]
    updated_new = brand_new

    save_folder_outputs(OLD_DIR, OLD_M3U, OLD_JSON, updated_old, "old movei")
    save_folder_outputs(NEW_DIR, NEW_M3U, NEW_JSON, updated_new, "new movei")

    print(f"Sync complete: +{len(updated_new)} in '{NEW_DIR}/', total {len(updated_old)} in '{OLD_DIR}/'.")


if __name__ == "__main__":
    main()
