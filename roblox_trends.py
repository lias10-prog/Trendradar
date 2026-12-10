#!/usr/bin/env python3
"""Trendradar: sammelt Roblox-Spielerzahlen und berechnet das Wachstum.

Einmal pro Tag ausführen (cron, Aufgabenplanung oder GitHub Actions).
Nur Standardbibliothek, kein Roblox-Konto und kein API-Key nötig.

Ablauf:
1. Spiele finden (Suchbegriffe + feste Universe-IDs + schon bekannte Spiele)
2. Aktuelle Spielerzahl abrufen
3. In history.json speichern
4. Wachstum seit ca. 24 Stunden berechnen -> daten.json (gleiche Felder wie die Website)
"""
import json, time, uuid, pathlib, urllib.parse, urllib.request

KEYWORDS = ["obby", "tycoon", "simulator", "horror", "tower defense", "scooter"]
EXTRA_IDS = []          # Universe-IDs, die immer beobachtet werden sollen
MIN_PLAYERS = 200       # darunter ist Wachstum in Prozent nur Rauschen
TOP_N = 30
KEEP_POINTS = 60        # Messpunkte pro Spiel, die behalten werden

HISTORY = pathlib.Path("history.json")
OUT = pathlib.Path("daten.json")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Trendradar/0.1"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def discover():
    """Findet Universe-IDs über die Roblox-Suche."""
    ids = set(EXTRA_IDS)
    for kw in KEYWORDS:
        q = urllib.parse.urlencode(
            {"searchQuery": kw, "sessionId": str(uuid.uuid4()), "pageType": "all"}
        )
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
    """Holt Name, Genre und aktuelle Spielerzahl (100 IDs pro Aufruf)."""
    ids = sorted(ids)
    result = []
    for i in range(0, len(ids), 100):
        chunk = ",".join(map(str, ids[i:i + 100]))
        try:
            data = get("https://games.roblox.com/v1/games?universeIds=" + chunk)
        except Exception as e:
            print(f"Abruf fehlgeschlagen: {e}")
            continue
        result.extend(data.get("data", []))
        time.sleep(1)
    return result


def main():
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else {"games": {}}
    games = history["games"]

    ids = discover() | {int(k) for k in games}
    now = int(time.time())

    for g in details(ids):
        entry = games.setdefault(str(g["id"]), {"points": []})
        entry["name"] = g.get("name", "?")
        entry["genre"] = g.get("genre") or "Spiel"
        entry["points"].append([now, int(g.get("playing", 0))])
        entry["points"] = entry["points"][-KEEP_POINTS:]

    HISTORY.write_text(json.dumps(history, ensure_ascii=False))

    rows = []
    for entry in games.values():
        pts = entry["points"]
        if len(pts) < 2 or pts[-1][1] < MIN_PLAYERS:
            continue
        current = pts[-1][1]
        older = [p for p in pts[:-1] if p[0] <= now - 20 * 3600]
        base = (older[-1] if older else pts[0])[1]
        growth = round((current - base) / max(base, 1) * 100)
        series = [p[1] for p in pts[-7:]]
        series = [series[0]] * (7 - len(series)) + series
        rows.append({"n": entry["name"], "p": "roblox", "t": entry["genre"],
                     "now": current, "g": growth, "s": series})

    rows.sort(key=lambda r: r["g"], reverse=True)
    OUT.write_text(json.dumps(rows[:TOP_N], ensure_ascii=False, indent=1))
    print(f"{len(games)} Spiele beobachtet, {len(rows[:TOP_N])} in daten.json")
    if not rows:
        print("Noch kein Wachstum berechenbar: ab dem zweiten Lauf gibt es Ergebnisse.")


if __name__ == "__main__":
    main()
