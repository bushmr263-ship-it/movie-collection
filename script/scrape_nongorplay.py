import urllib.request
import urllib.error
import re
import json
import time
import sys
import math
import os
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

BASE_URL = "https://www.nongorplay.live"
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
    'Referer': 'https://www.nongorplay.live/movies'
}

INDEX_FILE = "movies.json"
FILTERS_FILE = "filters.json"


def get_movie_key(movie):
    mid = movie.get('id')
    slug = movie.get('slug')
    title = movie.get('title') or movie.get('name') or ''
    if mid is not None and str(mid).strip() != "":
        return f"id:{str(mid).strip().lower()}"
    if slug and str(slug).strip() != "":
        return f"slug:{str(slug).strip().lower()}"
    return f"title:{str(title).strip().lower()}"


def load_existing_movies():
    if not os.path.exists(INDEX_FILE):
        return []
    try:
        with open(INDEX_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
            if isinstance(data, dict) and isinstance(data.get("movies"), list):
                return data["movies"]
    except Exception as e:
        print(f"Warning: could not read existing {INDEX_FILE}: {e}")
    return []


def clean_val(match):
    if not match:
        return None
    val = match.group(1).replace('\\/', '/').strip()
    if val in ["null", "undefined", ""]:
        return None
    return val


def fetch_watch_details(movie):
    slug = movie.get('slug')
    if not slug:
        movie['stream_url_1080p'] = None
        movie['stream_url_720p'] = None
        movie['stream_url_480p'] = None
        return movie

    url = f"{BASE_URL}/watch/{slug}"
    html = None

    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=8) as res:
                html = res.read().decode('utf-8', errors='replace')
                break
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(1.5)
            else:
                break
        except Exception:
            time.sleep(0.25)

    if html:
        m1080 = re.search(r'\\?"download_url\\?":\\?"([^"]+?)\\?"', html)
        m720 = re.search(r'\\?"download_url_720\\?":\\?"([^"]+?)\\?"', html)
        m480 = re.search(r'\\?"download_url_480\\?":\\?"([^"]+?)\\?"', html)

        movie['stream_url_1080p'] = clean_val(m1080)
        movie['stream_url_720p'] = clean_val(m720)
        movie['stream_url_480p'] = clean_val(m480)
    else:
        movie['stream_url_1080p'] = None
        movie['stream_url_720p'] = None
        movie['stream_url_480p'] = None

    return movie


def get_movies_from_page(page_num):
    url = f"{BASE_URL}/api/movies?page={page_num}&sort=year_desc"
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=8) as res:
                data = json.loads(res.read().decode('utf-8'))
                return data.get('movies', []), data.get('total', 0)
        except Exception as e:
            print(f"Page {page_num} retry {attempt+1}: {e}")
            time.sleep(0.6)
    return [], 0


def fetch_and_save_filters():
    url = f"{BASE_URL}/api/movies/filters"
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=8) as res:
            filters = json.loads(res.read().decode('utf-8'))
            with open(FILTERS_FILE, "w", encoding="utf-8") as f:
                json.dump(filters, f, indent=2, ensure_ascii=False)
            print(f"Saved {FILTERS_FILE}")
    except Exception as e:
        print(f"Filter fetch warning: {e}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pages", type=int, default=None, help="Max pages to scan")
    parser.add_argument("--all", action="store_true", help="Scan all pages")
    parser.add_argument("--full", action="store_true", help="Force full rescrape even if movies.json exists")
    args, _ = parser.parse_known_args()

    start_time = time.time()
    print("=== NongorPlay Incremental Scraper Started ===")
    fetch_and_save_filters()

    existing_movies = [] if args.full else load_existing_movies()
    existing_keys = set()
    for m in existing_movies:
        k = get_movie_key(m)
        if k:
            existing_keys.add(k)

    print(f"Existing movies in {INDEX_FILE}: {len(existing_movies)}")

    first_page_movies, total_movies = get_movies_from_page(1)
    if not total_movies and not first_page_movies:
        print("Failed to fetch initial page.")
        sys.exit(1)

    per_page = max(1, len(first_page_movies)) if first_page_movies else 18
    total_movies = total_movies or len(first_page_movies)
    total_pages = max(1, math.ceil(total_movies / per_page))

    if args.full or not existing_movies:
        max_pages = min(args.pages, total_pages) if args.pages is not None else total_pages
        stop_on_known = False
    else:
        max_pages = min(args.pages, total_pages) if args.pages is not None else total_pages
        stop_on_known = True

    print(f"Site total: {total_movies} | Max pages to check: {max_pages} | Incremental mode: {stop_on_known}")

    new_movies = []
    seen_in_run = set()
    empty_new_pages = 0

    for page in range(1, max_pages + 1):
        movies = first_page_movies if (page == 1 and first_page_movies) else get_movies_from_page(page)[0]
        if not movies:
            break

        page_new_count = 0
        for m in movies:
            key = get_movie_key(m)
            if not key or key in seen_in_run:
                continue
            seen_in_run.add(key)

            if stop_on_known and key in existing_keys:
                continue

            m['_index'] = len(new_movies)
            new_movies.append(m)
            page_new_count += 1

        print(f"Page {page}/{max_pages}: +{page_new_count} new movie(s)")

        if stop_on_known:
            if page_new_count == 0:
                empty_new_pages += 1
                # Stop early once 3 consecutive pages have no new movies
                if empty_new_pages >= 3:
                    print("No new movies on 3 consecutive pages. Stopping early.")
                    break
            else:
                empty_new_pages = 0

    if not new_movies and existing_movies and not args.full:
        print("No new movies found. Existing movies.json is already up to date.")
        return

    print(f"Fetching stream URLs for {len(new_movies)} movie(s)...")
    processed_new = []
    done = 0

    with ThreadPoolExecutor(max_workers=12) as executor:
        futures = {executor.submit(fetch_watch_details, m): m for m in new_movies}
        for future in as_completed(futures):
            try:
                processed_new.append(future.result(timeout=10))
            except Exception:
                processed_new.append(futures[future])
            done += 1
            if done % 25 == 0 or done == len(new_movies):
                print(f"Processed new movies: {done}/{len(new_movies)}")

    processed_new.sort(key=lambda x: x.get('_index', 0))
    for m in processed_new:
        m.pop('_index', None)

    if args.full or not existing_movies:
        final_movies = processed_new
    else:
        # Prepend new movies so latest additions appear first, without duplicating old ones
        final_movies = processed_new + existing_movies

    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump(final_movies, f, indent=2, ensure_ascii=False)

    elapsed = round(time.time() - start_time, 1)
    print(f"Done in {elapsed}s! Added {len(processed_new)} new -> Total {len(final_movies)} in {INDEX_FILE}")


if __name__ == "__main__":
    main()
