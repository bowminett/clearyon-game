"""Fake data shaped like the real thing, for tests and for trying ideas quickly.

Deterministic (fixed random seed): the same call always builds the same dataset,
which keeps tests and bug reports reproducible.
"""

import random

from sqlalchemy.orm import Session

from clearyon.pipeline.ingest import SeasonRow, load_rows

CLUBS = [
    "Broncos",
    "Bulldogs",
    "Cowboys",
    "Dolphins",
    "Dragons",
    "Eels",
    "Knights",
    "Panthers",
    "Rabbitohs",
    "Raiders",
    "Roosters",
    "Sea Eagles",
    "Sharks",
    "Storm",
    "Titans",
    "Warriors",
    "Wests Tigers",
]
POSITIONS = [
    "Fullback",
    "Winger",
    "Centre",
    "Five-Eighth",
    "Halfback",
    "Prop",
    "Hooker",
    "2nd Row",
    "Lock",
]
FIRST = ["Jack", "Josh", "Liam", "Nathan", "Daniel", "Mitch", "Tom", "Ryan", "Isaah", "Sione"]
LAST = ["Smith", "Walker", "Fifita", "Brown", "Taylor", "Kelly", "Tupou", "Hodges", "Moses", "Hunt"]


def fake_rows(
    n_players: int = 600, seasons: range = range(2018, 2027), seed: int = 42
) -> list[SeasonRow]:
    rng = random.Random(seed)
    rows: list[SeasonRow] = []
    for i in range(n_players):
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)} {i}"  # suffix keeps names unique
        position = rng.choice(POSITIONS)
        debut = rng.choice(seasons)
        # Most careers are short and a few are long: that long tail is what makes rarity work.
        career_len = min(int(rng.expovariate(1 / 3)) + 1, seasons.stop - debut)
        club = rng.choice(CLUBS)
        for year in range(debut, debut + career_len):
            if rng.random() < 0.2:
                club = rng.choice(CLUBS)
            games = max(1, min(27, int(rng.gauss(14, 7))))
            tries = sum(rng.random() < 0.15 for _ in range(games))
            rows.append(SeasonRow(name, name, position, club, year, games, tries))
    return rows


def seed(session: Session, n_players: int = 600) -> int:
    return load_rows(session, fake_rows(n_players))
