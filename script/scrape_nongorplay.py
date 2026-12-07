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

# Set console encoding to UTF-8 for Windows compatibility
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

# Save directly in repo root so GitHub Actions updates root movies.json cleanly
PARENT_DIR = "."
MOVIES_DIR = os.path.join(PARENT_DIR, "dudemove", "movies")
FILTERS_FILE = os.path.join(PARENT_DIR, "filters.json")
INDEX_FILE = os.path.join(PARENT_DIR, "movies.json")
SAVE_INDIVIDUAL_FILES = False  # Set True if you also want dudemove/movies/*.json files


def clean_val(match):
    if not match:
        return None
    val = match.group(1)
    val = val.replace('\\/', '/')
    if val in ["null", "undefined", ""]:
        return None
    return val


def fetch_watch_details(movie):
    """
    Fetches the watch page for a movie and extracts the streaming URLs.
    Includes retry logic to handle rate limits (HTTP 429) and timeouts.
    """
    slug = movie.get('slug')
    movie_id = movie.get('id')
    if not slug:
        movie['stream_url_1080p'] = None
        movie['stream_url_720p'] = None
        movie['stream_url_480p'] = None
        return movie

    url = f"{BASE_URL}/watch/{slug}"
    retries = 3
    delay = 1
    html = None

    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            time.sleep(0.3)
            with urllib.request.urlopen(req, timeout=15) as res:
                html = res.read().decode('utf-8', errors='replace')
                break
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait_time = delay * (attempt + 1) * 2
                time.sleep(wait_time)
            else:
                time.sleep(0.5)
        except Exception:
            time.sleep(0.5)

    if html:
        try:
            download_url_match = re.search(r'\\?"download_url\\?":\\?"([^"]+?)\\?"', html)
            download_720_match = re.search(r'\\?"download_url_720\\?":\\?"([^"]+?)\\?"', html)
            download_480_match = re.search(r'\\?"download_url_480\\?":\\?"([^"]+?)\\?"', html)

            movie['stream_url_1080p'] = clean_val(download_url_match)
            movie['stream_url_720p'] = clean_val(download_720_match)
            movie['stream_url_480p'] = clean_val(download_480_match)
        except Exception as e:
            print(f"\nError parsing watch details for '{movie.get('title')}': {e}")
            movie['stream_url_1080p'] = None
            movie['stream_url_720p'] = None
            movie['stream_url_480p'] = None
    else:
        movie['stream_url_1080p'] = None
        movie['stream_url_720p'] = None
        movie['stream_url_480p'] = None

    if SAVE_INDIVIDUAL_FILES and movie_id:
        os.makedirs(MOVIES_DIR, exist_ok=True)
        individual_file = os.path.join(MOVIES_DIR, f"{movie_id}.json")
        with open(individual_file, "w", encoding="utf-8") as ind_f:
            json.dump(movie, ind_f, indent=2, ensure_ascii=False)

    return movie


def get_movies_from_page(page_num):
    """
    Fetches a page of movies from the API with retry logic for rate limits.
    """
    url = f"{BASE_URL}/api/movies?page={page_num}&sort=year_desc"
    retries = 5
    delay = 1
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=15) as res:
                data = json.loads(res.read().decode('utf-8'))
                return data.get('movies', []), data.get('total', 0)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait_time = delay * (attempt + 1) * 2
                print(f"\n[Rate Limit] Page {page_num} returned 429. Retrying in {wait_time}s...")
                time.sleep(wait_time)
            else:
                print(f"\nError fetching list page {page_num} (Attempt {attempt+1}/{retries}): {e}")
                time.sleep(1)
        except Exception as e:
            print(f"\nError fetching list page {page_num} (Attempt {attempt+1}/{retries}): {e}")
            time.sleep(1)

    print(f"\nFailed to fetch list page {page_num} after {retries} attempts.")
    return [], 0


def fetch_and_save_filters():
    """
    Fetches the filter options (genres, countries, languages) and saves them as JSON.
    """
    url = f"{BASE_URL}/api/movies/filters"
    print("Fetching movie filters from API...")
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as res:
            filters = json.loads(res.read().decode('utf-8'))
            with open(FILTERS_FILE, "w", encoding="utf-8") as f:
                json.dump(filters, f, indent=2, ensure_ascii=False)
            print(f"Saved filter options to: {FILTERS_FILE}")
            return filters
    except Exception as e:
        print(f"Error fetching filter options: {e}")
        return None


def main():
    parser = argparse.ArgumentParser(description="Scrape movies and stream links into movies.json.")
    parser.add_argument("--pages", type=int, help="Number of pages to scrape.")
    parser.add_argument("--all", action="store_true", help="Scrape all available pages.")
    args, _ = parser.parse_known_args()

    print("=" * 60)
    print("         NongorPlay Movie & Streaming URL Scraper         ")
    print("=" * 60)

    fetch_and_save_filters()

    print("\nConnecting to API to count movies...")
    first_page_movies, total_movies = get_movies_from_page(1)

    if not total_movies and not first_page_movies:
        print("Failed to fetch initial data. Check internet connection or if the site blocked you.")
        sys.exit(1)

    movies_per_page = max(1, len(first_page_movies)) if first_page_movies else 18
    total_movies = total_movies or len(first_page_movies)
    total_pages = max(1, math.ceil(total_movies / movies_per_page))

    print(f"Total Movies found on site: {total_movies}")
    print(f"Total Pages available: {total_pages} (~{movies_per_page} movies per page)")

    if args.all:
        max_pages = total_pages
    elif args.pages is not None:
        max_pages = args.pages
    elif not sys.stdin.isatty():
        # Non-interactive environment (e.g., GitHub Actions): scrape all pages automatically
        max_pages = total_pages
        print("\nNon-interactive mode detected. Scraping all pages automatically.")
    else:
        try:
            limit_input = input("\nEnter number of pages to scrape (Press Enter for ALL): ").strip()
            max_pages = int(limit_input) if limit_input else total_pages
        except Exception:
            max_pages = total_pages

    max_pages = min(max_pages, total_pages)
    print(f"Starting scrape for {max_pages} page(s)...")

    all_movies = []
    for page in range(1, max_pages + 1):
        print(f"[{page}/{max_pages}] Fetching movie list...")
        if page == 1 and first_page_movies:
            movies = first_page_movies
        else:
            movies, _ = get_movies_from_page(page)
        all_movies.extend(movies)
        time.sleep(0.5)

    # Deduplicate by id or slug while preserving order
    seen = set()
    unique_movies = []
    for idx, movie in enumerate(all_movies):
        key = movie.get('id') or movie.get('slug') or f"idx_{idx}"
        if key not in seen:
            seen.add(key)
            movie['_index'] = len(unique_movies)
            unique_movies.append(movie)

    print(f"\nCollected metadata for {len(unique_movies)} unique movies.")
    print("Now fetching streaming/source URLs...")

    completed_count = 0
    final_movies = []

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {executor.submit(fetch_watch_details, movie): movie for movie in unique_movies}
        for future in as_completed(futures):
            movie = future.result()
            final_movies.append(movie)
            completed_count += 1
            sys.stdout.write(f"\rProgress: {completed_count}/{len(unique_movies)} movies processed...")
            sys.stdout.flush()

    final_movies.sort(key=lambda x: x.get('_index', 0))
    for movie in final_movies:
        movie.pop('_index', None)

    print("\n\nScraping completed!")

    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump(final_movies, f, indent=2, ensure_ascii=False)

    print(f"Saved {len(final_movies)} movies with streaming links to: {INDEX_FILE}")
    print("=" * 60)


if __name__ == "__main__":
    main()
