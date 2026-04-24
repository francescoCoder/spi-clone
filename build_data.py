"""
build_data.py — gira su GitHub Actions ogni notte.

Cosa fa:
1. Se non esiste data/ratings.json, scarica lo storico 538 e calibra Elo iniziale.
2. Scarica i risultati nuovi da football-data.co.uk per la stagione corrente.
3. Aggiorna i rating Elo.
4. Genera data/ratings.json e data/fixtures.json (prossime partite + previsioni).

Output finali letti dalla SPA:
  data/ratings.json   — rating di tutte le squadre
  data/fixtures.json  — previsioni 1X2 prossimi 14 giorni
  data/meta.json      — timestamp ultimo aggiornamento, statistiche
"""

import csv
import io
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from math import exp

DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)

# ------------------- Configurazione -------------------

LEAGUES = {
    "E0": "Premier League", "E1": "Championship", "E2": "League One", "E3": "League Two",
    "SC0": "Scottish Premiership",
    "D1": "Bundesliga", "D2": "2. Bundesliga",
    "I1": "Serie A", "I2": "Serie B",
    "SP1": "La Liga", "SP2": "La Liga 2",
    "F1": "Ligue 1", "F2": "Ligue 2",
    "N1": "Eredivisie", "B1": "Pro League",
    "P1": "Primeira Liga", "T1": "Süper Lig", "G1": "Super League Greece",
}

K = 20            # learning rate Elo
HOME_ADV = 65     # vantaggio campo in punti Elo
DRAW_FACTOR = 0.28

NAME_FIX = {
    "Man United": "Manchester United", "Man City": "Manchester City",
    "Tottenham": "Tottenham Hotspur", "Wolves": "Wolverhampton",
    "Newcastle": "Newcastle United", "Nott'm Forest": "Nottingham Forest",
    "Leeds": "Leeds United", "Leicester": "Leicester City",
    "West Ham": "West Ham United", "Brighton": "Brighton and Hove Albion",
    "Inter": "Internazionale", "Roma": "AS Roma", "Milan": "AC Milan",
    "Napoli": "SSC Napoli",
    "Ath Madrid": "Atletico Madrid", "Ath Bilbao": "Athletic Bilbao",
    "Paris SG": "Paris Saint-Germain",
    "Bayern Munich": "Bayern Munich", "Dortmund": "Borussia Dortmund",
    "Leverkusen": "Bayer Leverkusen", "M'gladbach": "Borussia Monchengladbach",
    "Ein Frankfurt": "Eintracht Frankfurt",
}


def normalize(name: str) -> str:
    return NAME_FIX.get(name.strip(), name.strip())


# ------------------- HTTP -------------------

def http_get(url: str, timeout: int = 30) -> str | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", errors="ignore")
    except Exception as exc:
        print(f"  HTTP error {url[:60]}...: {exc}")
        return None


# ------------------- Bootstrap dati storici 538 -------------------

def bootstrap_from_538() -> dict:
    """Inizializza ratings dal repo GitHub di FiveThirtyEight (snapshot finale)."""
    print("Bootstrap iniziale da FiveThirtyEight...")
    base = "https://projects.fivethirtyeight.com/soccer-api/club"
    rankings_csv = http_get(f"{base}/spi_global_rankings.csv")
    matches_csv = http_get(f"{base}/spi_matches.csv")

    teams = {}
    if rankings_csv:
        for row in csv.DictReader(io.StringIO(rankings_csv)):
            teams[row["name"].strip()] = {
                "league": row["league"].strip(),
                "spi": float(row.get("spi", 50)),
                "elo": 1500.0,
                "matches_played": 0,
            }
        print(f"  caricate {len(teams)} squadre dal ranking 538")

    if matches_csv:
        n = 0
        for row in csv.DictReader(io.StringIO(matches_csv)):
            home, away = row["team1"].strip(), row["team2"].strip()
            s1, s2 = row.get("score1", ""), row.get("score2", "")
            if not s1 or not s2:
                continue
            try:
                s1, s2 = int(float(s1)), int(float(s2))
            except ValueError:
                continue
            for t in (home, away):
                if t not in teams:
                    teams[t] = {"league": row["league"].strip(), "spi": 50.0,
                                "elo": 1500.0, "matches_played": 0}
            apply_match(teams, home, away, s1, s2)
            n += 1
        print(f"  Elo calibrato su {n} match storici")

    if not teams:
        print("  Bootstrap fallito — parto da zero.")
    return teams


# ------------------- Logica Elo -------------------

def apply_match(teams: dict, home: str, away: str, s1: int, s2: int):
    r_home = teams[home]["elo"] + HOME_ADV
    r_away = teams[away]["elo"]
    exp_home = 1 / (1 + 10 ** ((r_away - r_home) / 400))
    actual = 1.0 if s1 > s2 else 0.0 if s1 < s2 else 0.5
    diff = abs(s1 - s2)
    if diff <= 1:
        mult = 1.0
    elif diff == 2:
        mult = 1.5
    else:
        mult = (11 + diff) / 8
    delta = K * mult * (actual - exp_home)
    teams[home]["elo"] += delta
    teams[away]["elo"] -= delta
    teams[home]["matches_played"] += 1
    teams[away]["matches_played"] += 1


def predict(teams: dict, home: str, away: str) -> dict | None:
    if home not in teams or away not in teams:
        return None
    elo_h = teams[home]["elo"] + HOME_ADV
    elo_a = teams[away]["elo"]
    diff = elo_h - elo_a
    p_home_no_draw = 1 / (1 + 10 ** (-diff / 400))
    p_draw = DRAW_FACTOR * exp(-((diff / 350) ** 2))
    p_home = p_home_no_draw * (1 - p_draw)
    p_away = (1 - p_home_no_draw) * (1 - p_draw)
    s = p_home + p_draw + p_away
    return {
        "p_home": p_home / s, "p_draw": p_draw / s, "p_away": p_away / s,
        "elo_home": round(teams[home]["elo"], 1),
        "elo_away": round(teams[away]["elo"], 1),
    }


# ------------------- Update da football-data.co.uk -------------------

def current_season_codes() -> list[str]:
    """Stagione attuale e quella appena finita (per coprire transizioni)."""
    today = datetime.utcnow()
    if today.month >= 7:
        a, b = today.year, today.year + 1
    else:
        a, b = today.year - 1, today.year
    return [f"{a % 100:02d}{b % 100:02d}", f"{(a-1) % 100:02d}{a % 100:02d}"]


def update_from_results(teams: dict, processed: set) -> tuple[int, list[dict]]:
    """Scarica risultati e fixture future. Restituisce (n_new_matches, fixtures)."""
    new_count = 0
    fixtures = []
    today = datetime.utcnow().date()
    horizon = today + timedelta(days=14)

    for season in current_season_codes():
        for code, league_name in LEAGUES.items():
            url = f"https://www.football-data.co.uk/mmz4281/{season}/{code}.csv"
            text = http_get(url, timeout=15)
            if not text:
                continue
            played = 0
            future = 0
            for row in csv.DictReader(io.StringIO(text)):
                date_str = row.get("Date", "")
                home = normalize(row.get("HomeTeam", ""))
                away = normalize(row.get("AwayTeam", ""))
                if not (home and away and date_str):
                    continue
                # parse data
                d = None
                for fmt in ("%d/%m/%y", "%d/%m/%Y"):
                    try:
                        d = datetime.strptime(date_str, fmt).date()
                        break
                    except ValueError:
                        continue
                if not d:
                    continue

                sh, sa = row.get("FTHG", ""), row.get("FTAG", "")
                if sh and sa:
                    # match giocata
                    match_id = f"{code}|{season}|{date_str}|{home}|{away}"
                    if match_id in processed:
                        continue
                    try:
                        s1, s2 = int(float(sh)), int(float(sa))
                    except ValueError:
                        continue
                    for t in (home, away):
                        if t not in teams:
                            teams[t] = {"league": league_name, "spi": 50.0,
                                        "elo": 1500.0, "matches_played": 0}
                    apply_match(teams, home, away, s1, s2)
                    processed.add(match_id)
                    played += 1
                    new_count += 1
                else:
                    # match futura entro 14 giorni
                    if today <= d <= horizon:
                        pred = predict(teams, home, away)
                        if pred:
                            fixtures.append({
                                "date": d.isoformat(),
                                "league": league_name,
                                "home": home, "away": away,
                                **pred,
                            })
                            future += 1
            if played or future:
                print(f"  [{code}] {league_name}: +{played} risultati, {future} fixture")
    fixtures.sort(key=lambda f: (f["date"], f["league"], f["home"]))
    return new_count, fixtures


# ------------------- Persistenza -------------------

def load_state() -> tuple[dict, set]:
    rpath = os.path.join(DATA_DIR, "ratings.json")
    ppath = os.path.join(DATA_DIR, "processed.json")
    if os.path.exists(rpath):
        with open(rpath, encoding="utf-8") as f:
            payload = json.load(f)
        teams = payload.get("teams", payload)  # back-compat
    else:
        teams = bootstrap_from_538()
    processed = set()
    if os.path.exists(ppath):
        with open(ppath, encoding="utf-8") as f:
            processed = set(json.load(f))
    return teams, processed


def save_state(teams: dict, processed: set, fixtures: list[dict], n_new: int):
    # ratings.json: include teams + meta per la SPA
    ratings_payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_teams": len(teams),
        "teams": teams,
    }
    with open(os.path.join(DATA_DIR, "ratings.json"), "w", encoding="utf-8") as f:
        json.dump(ratings_payload, f, ensure_ascii=False, separators=(",", ":"))

    # fixtures.json
    fixtures_payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "horizon_days": 14,
        "n_fixtures": len(fixtures),
        "fixtures": fixtures,
    }
    with open(os.path.join(DATA_DIR, "fixtures.json"), "w", encoding="utf-8") as f:
        json.dump(fixtures_payload, f, ensure_ascii=False, separators=(",", ":"))

    # processed.json (interno, non letto dalla SPA)
    with open(os.path.join(DATA_DIR, "processed.json"), "w", encoding="utf-8") as f:
        json.dump(sorted(processed), f, separators=(",", ":"))

    # meta.json: snapshot leggero per la SPA (loading veloce)
    meta = {
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_teams": len(teams),
        "n_fixtures": len(fixtures),
        "n_new_matches_this_run": n_new,
        "leagues_covered": sorted({t["league"] for t in teams.values()}),
    }
    with open(os.path.join(DATA_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


def main():
    print(f"=== build_data.py — {datetime.utcnow().isoformat()} ===")
    teams, processed = load_state()
    print(f"Stato attuale: {len(teams)} squadre, {len(processed)} match processati")
    n_new, fixtures = update_from_results(teams, processed)
    save_state(teams, processed, fixtures, n_new)
    print(f"\nFatto. +{n_new} match nuovi, {len(fixtures)} fixture future generate.")


if __name__ == "__main__":
    main()
