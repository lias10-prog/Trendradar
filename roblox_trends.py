#!/usr/bin/env python3
"""Trendradar: sammelt Roblox-Spielerzahlen und berechnet das Wachstum.

Läuft automatisch über GitHub Actions (alle 6 Stunden). Nur Standardbibliothek.
Schreibt history.json (alle Messpunkte) und daten.json (Top-Liste für die Seite).
"""
import json, sys, time, uuid, pathlib, urllib.error, urllib.parse, urllib.request

# Charts-Listen von Roblox (Trending, aufstrebende Spiele usw.)
SORTS = ["top-trending", "up-and-coming", "top-playing-now",
         "top-revisited", "fun-with-friends"]
# Zusätzliche Suchbegriffe (die Suche wird von Roblox schnell gebremst)
KEYWORDS = ["obby", "tycoon", "simulator", "horror", "anime", "brainrot"]
EXTRA_IDS = []          # Universe-IDs, die immer beobachtet werden sollen
MIN_PLAYERS = 200       # darunter ist Wachstum in Prozent nur Rauschen
TOP_N = 40
KEEP_DAYS = 31          # so lange werden Messpunkte aufbewahrt
CHUNK = 50              # so viele Spiele pro Abfrage

EXPLORE = "https://apis.roblox.com/explore-api/v1/"
HISTORY = pathlib.Path("history.json")
OUT = pathlib.Path("daten.json")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Trendradar/0.4"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def collect(obj, found):
    """Sucht überall in der Antwort nach universeId-Feldern."""
    if isinstance(obj, dict):
        if obj.get("universeId"):
            try:
                found.add(int(obj["universeId"]))
            except (TypeError, ValueError):
                pass
        for v in obj.values():
            collect(v, found)
    elif isinstance(obj, list):
        for v in obj:
            collect(v, found)


def discover():
    ids = set(EXTRA_IDS)
    base = "sessionId=" + str(uuid.uuid4()) + "&device=computer&country=all"

    try:
        collect(get(EXPLORE + "get-sorts?" + base), ids)
    except Exception as e:
        print(f"get-sorts fehlgeschlagen: {e}")
    for sort in SORTS:
        try:
            collect(get(EXPLORE + "get-sort-content?" + base + "&sortId=" + sort), ids)
        except Exception as e:
            print(f"Chart '{sort}' fehlgeschlagen: {e}")
        time.sleep(1)
    print(f"Charts: {len(ids)} Spiele gefunden")

    for kw in KEYWORDS:
        q = urllib.parse.urlencode(
            {"searchQuery": kw, "sessionId": str(uuid.uuid4()), "pageType": "all"})
        try:
            collect(get("https://apis.roblox.com/search-api/omni-search?" + q), ids)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                print("Suche wird von Roblox gebremst (429), der Rest wird übersprungen.")
                break
            print(f"Suche '{kw}' fehlgeschlagen: {e}")
        except Exception as e:
            print(f"Suche '{kw}' fehlgeschlagen: {e}")
        time.sleep(3)
    print(f"Gesamt nach Suche: {len(ids)} Spiele")
    return ids


def fetch_ids(ids):
    """Holt Spieldaten; bei Fehler 400 wird die Gruppe halbiert."""
    url = "https://games.roblox.com/v1/games?universeIds=" + ",".join(map(str, ids))
    try:
        data = get(url).get("data", [])
        time.sleep(1)
        return data
    except urllib.error.HTTPError as e:
        if e.code == 400 and len(ids) > 1:
            mid = len(ids) // 2
            return fetch_ids(ids[:mid]) + fetch_ids(ids[mid:])
        print(f"Abruf fehlgeschlagen ({len(ids)} Spiele): {e}")
        return []
    except Exception as e:
        print(f"Abruf fehlgeschlagen ({len(ids)} Spiele): {e}")
        return []


def details(ids):
    ids = sorted(ids)
    result = []
    for i in range(0, len(ids), CHUNK):
        result.extend(fetch_ids(ids[i:i + CHUNK]))
    return result


def main():
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else {"games": {}}
    games = history["games"]
    now = int(time.time())

    fetched = details(discover() | {int(k) for k in games})
    if not fetched:
        print("FEHLER: Es konnten keine Spieldaten von Roblox abgerufen werden.")
        sys.exit(1)
    print(f"Spielerzahlen von {len(fetched)} Spielen abgerufen")

    for g in fetched:
        e = games.setdefault(str(g["id"]), {"points": []})
        e["name"] = g.get("name", "?")
        e["genre"] = g.get("genre") or "Spiel"
        e["points"].append([now, int(g.get("playing", 0))])
        e["points"] = [p for p in e["points"] if p[0] >= now - KEEP_DAYS * 86400]

    HISTORY.write_text(json.dumps(history, ensure_ascii=False, separators=(",", ":")))

    rows = []
    for uid, e in games.items():
        pts = e["points"]
        if not pts or pts[-1][0] != now or pts[-1][1] < MIN_PLAYERS:
            continue  # nur Spiele, die in diesem Lauf gemessen wurden
        cur = pts[-1][1]
        older = [p for p in pts if p[0] <= now - 20 * 3600]
        growth = None  # None = noch keine Messung von vor ca. 24 Stunden
        if older:
            base = older[-1][1]
            growth = round((cur - base) / max(base, 1) * 100)
        rows.append({"id": int(uid), "n": e["name"], "p": "roblox", "t": e["genre"],
                     "now": cur, "g": growth, "h": pts})

    rows.sort(key=lambda r: (r["g"] is None, -(r["g"] or 0), -r["now"]))
    OUT.write_text(json.dumps({"updated": now, "games": rows[:TOP_N]},
                              ensure_ascii=False, separators=(",", ":")))
    print(f"{len(games)} Spiele beobachtet, {len(rows[:TOP_N])} in daten.json")


if __name__ == "__main__":
    main()
