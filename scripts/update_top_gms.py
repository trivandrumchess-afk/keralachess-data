 #!/usr/bin/env python3
"""Build two JSON files from FIDE's official monthly standard rating list:

  top-india-gms.json   Top 10 active Indian grandmasters
  kerala-top-10.json   Your hand-picked Kerala players (from kerala-players.json),
                       with live FIDE title and rating, sorted by rating

Runs daily from GitHub Actions. FIDE publishes new ratings once a month,
so the files only change when a new list comes out.
"""
import io
import json
import os
import sys
import time
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

# Tried in this order. Both contain the standard rating in the <rating> tag.
URLS = [
    "https://ratings.fide.com/download/standard_rating_list_xml.zip",
    "https://ratings.fide.com/download/players_list_xml.zip",
]
COUNTRY = "IND"
TITLE = "GM"
TOP_N = 10
OUT = "top-india-gms.json"
ROSTER = "kerala-players.json"
KERALA_OUT = "kerala-top-10.json"


def fetch_zip():
    local = os.environ.get("FIDE_ZIP_PATH")  # for offline testing
    if local:
        with open(local, "rb") as f:
            return f.read()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept": "application/zip,application/octet-stream,*/*",
        "Referer": "https://ratings.fide.com/download_lists.phtml",
    }
    last_error = None
    for url in URLS:
        for attempt in range(1, 4):
            try:
                print(f"Downloading {url} (attempt {attempt})", flush=True)
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=180) as r:
                    data = r.read()
                if data[:2] != b"PK":
                    raise ValueError("Response is not a zip file (first bytes: %r)" % data[:20])
                print(f"Downloaded {len(data) / 1e6:.1f} MB", flush=True)
                return data
            except Exception as e:  # noqa: BLE001
                last_error = f"{url}: {type(e).__name__}: {e}"
                print("Failed:", last_error, flush=True)
                time.sleep(5 * attempt)
    sys.exit("Could not download the FIDE rating list. Last error: " + str(last_error))


def pretty_name(raw):
    # FIDE stores "Surname, Given names"
    if raw and ", " in raw:
        last, first = raw.split(", ", 1)
        return (first + " " + last).strip()
    return raw or ""


def load_roster():
    try:
        with open(ROSTER, encoding="utf-8") as f:
            return json.load(f).get("players", [])
    except (FileNotFoundError, ValueError):
        return []


def write_if_changed(path, players, title, source):
    try:
        with open(path, encoding="utf-8") as f:
            if json.load(f).get("players") == players:
                print("No change in", path)
                return
    except (FileNotFoundError, ValueError):
        pass
    data = {
        "title": title,
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "source": source,
        "players": players,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("Wrote", path)


def main():
    roster = load_roster()
    wanted = {str(r.get("fideid", "")).strip(): r for r in roster if str(r.get("fideid", "")).strip()}
    found = {}
    zf = zipfile.ZipFile(io.BytesIO(fetch_zip()))
    xml_name = next(n for n in zf.namelist() if n.lower().endswith(".xml"))
    players = []
    with zf.open(xml_name) as f:
        for _, el in ET.iterparse(f, events=("end",)):
            if el.tag != "player":
                continue
            fid = (el.findtext("fideid") or "").strip()
            if fid in wanted:
                found[fid] = {"title": (el.findtext("title") or "").strip(),
                              "rating": (el.findtext("rating") or "").strip()}
            if el.findtext("country") == COUNTRY and el.findtext("title") == TITLE:
                flag = (el.findtext("flag") or "").lower()
                rating = (el.findtext("rating") or "").strip()
                if "i" not in flag and rating.isdigit():  # skip inactive players
                    players.append({
                        "name": pretty_name(el.findtext("name")),
                        "fideid": (el.findtext("fideid") or "").strip(),
                        "rating": int(rating),
                        "birth_year": (el.findtext("birthday") or "").strip(),
                    })
            el.clear()

    if len(players) < TOP_N:
        sys.exit(f"Only found {len(players)} active {TITLE} players for {COUNTRY}; not overwriting {OUT}")

    players.sort(key=lambda p: (-p["rating"], p["name"]))
    top = players[:TOP_N]
    for i, p in enumerate(top, 1):
        p["rank"] = i

    write_if_changed(OUT, top, "Top 10 Indian Grandmasters (FIDE standard rating)",
                     "https://ratings.fide.com/top_lists.phtml")

    kerala = []
    for order, r in enumerate(roster):
        fid = str(r.get("fideid", "")).strip()
        info = found.get(fid, {})
        rating = int(info["rating"]) if info.get("rating", "").isdigit() and int(info["rating"]) > 0 else None
        kerala.append({
            "name": r.get("name", ""),
            "fideid": fid,
            "title": info.get("title") or r.get("title", ""),
            "rating": rating,
            "city": r.get("city", ""),
            "photo": r.get("photo", ""),
            "_order": order,
        })
    kerala.sort(key=lambda p: (p["rating"] is None, -(p["rating"] or 0), p["_order"]))
    kerala = kerala[:TOP_N]
    for i, p in enumerate(kerala, 1):
        p["rank"] = i
        del p["_order"]
    if kerala:
        write_if_changed(KERALA_OUT, kerala, "Top Kerala players (FIDE standard rating)",
                         "https://ratings.fide.com")


if __name__ == "__main__":
    main()
