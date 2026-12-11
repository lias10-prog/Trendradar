#!/usr/bin/env python3
"""Trendradar: sammelt Roblox-Spielerzahlen und berechnet das Wachstum.

Läuft automatisch über GitHub Actions (alle 6 Stunden). Nur Standardbibliothek.
Schreibt history.json (alle Messpunkte) und daten.json (Top-Liste für die Seite).
"""
import json, time, uuid, pathlib, urllib.parse, urllib.request

KEYWORDS = ["obby", "tycoon", "simulator", "horror", "tower defense", "scooter",
            "roleplay", "fighting", "anime", "survival", "racing", "brainrot"]
EXTRA_IDS = []          # Universe-IDs, die immer beobachtet werden sollen
MIN_PLAYERS = 200       # darunter ist Wachstum in Prozent nur Rauschen
TOP_N = 40
KEEP_DAYS = 31          # so lange werden Messpunkte aufbewahrt

HISTORY = pathlib.Path("history.json")
OUT = pathlib.Path("daten.json")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Trendradar/0.2"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def discover():
    ids = set(EXTRA_IDS)
    for kw in KEYWORDS:
        q = urllib.parse.urlencode(
            {"searchQuery": kw, "sessionId": str(uuid.uuid4()), "pageType": "all"})
        try:
            data = get("https://apis.roblox.com/search-api/omni-search?" + q)
        except Exception as e:
            print(f"Suche '{kw}' fehlgeschlagen: {e}")
            continue
        for group in data.get("searchResults", []):
            for c in group.get("contents", []):
                if c.get("universeId"):
                    ids.add(int(c["universeId"]))
        time.sleep(1)
    return ids


def details(ids):
    ids = sorted(ids)
    result = []
    for i in range(0, len(ids), 100):
        chunk = ",".join(map(str, ids[i:i + 100]))
        try:
            result.extend(get("https://games.roblox.com/v1/games?universeIds=" + chunk).get("data", []))
        except Exception as e:
            print(f"Abruf fehlgeschlagen: {e}")
        time.sleep(1)
    return result


def main():
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else {"games": {}}
    games = history["games"]
    now = int(time.time())

    for g in details(discover() | {int(k) for k in games}):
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
