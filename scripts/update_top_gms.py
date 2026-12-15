#!/usr/bin/env python3
"""Build top-india-gms.json from FIDE's official monthly standard rating list.

Runs daily from GitHub Actions. FIDE publishes new ratings once a month,
so the file only changes when a new list comes out (or a player's status changes).
"""
import io
import json
import os
import sys
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

URL = "https://ratings.fide.com/download/standard_rating_list_xml.zip"
COUNTRY = "IND"
TITLE = "GM"
TOP_N = 10
OUT = "top-india-gms.json"


def fetch_zip():
    local = os.environ.get("FIDE_ZIP_PATH")  # for offline testing
    if local:
        with open(local, "rb") as f:
            return f.read()
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (KeralaChess top GMs updater)"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return r.read()


def pretty_name(raw):
    # FIDE stores "Surname, Given names"
    if raw and ", " in raw:
        last, first = raw.split(", ", 1)
        return (first + " " + last).strip()
    return raw or ""


def main():
    zf = zipfile.ZipFile(io.BytesIO(fetch_zip()))
    xml_name = next(n for n in zf.namelist() if n.lower().endswith(".xml"))
    players = []
    with zf.open(xml_name) as f:
        for _, el in ET.iterparse(f, events=("end",)):
            if el.tag != "player":
                continue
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

    try:
        with open(OUT, encoding="utf-8") as f:
            if json.load(f).get("players") == top:
                print("No change in top list.")
                return
    except (FileNotFoundError, ValueError):
        pass

    data = {
        "title": "Top 10 Indian Grandmasters (FIDE standard rating)",
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "source": "https://ratings.fide.com/top_lists.phtml",
        "players": top,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("Wrote", OUT)


if __name__ == "__main__":
    main()
