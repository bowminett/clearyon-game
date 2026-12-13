"""Turning what someone typed into a player.

Deliberately NOT an autocomplete: it never lists players. It either recognises the
name, offers ONE close spelling ("Did you mean ...?"), or says it doesn't know it. That
way it can't be used to browse who fits a question.

Pure functions over (id, name) pairs, so they're quick to test and tune.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from rapidfuzz import fuzz, process

# How similar (0-100) a typo must be to the real name to offer it as a suggestion.
SUGGEST_THRESHOLD = 80
MIN_LENGTH = 3


def normalize(name: str) -> str:
    """Case, accents, apostrophes, hyphens and extra spaces don't matter.

    "Va'a Semu" -> "vaa semu", "Kalani Leuluai-Going" -> "kalani leuluai going",
    "  José  Smith " -> "jose smith"
    """
    decomposed = unicodedata.normalize("NFKD", name)
    no_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    lowered = no_accents.lower().replace("-", " ")
    letters = re.sub(r"[^a-z0-9 ]", "", lowered)
    return " ".join(letters.split())


class MatchKind(StrEnum):
    EXACT = "exact"
    SUGGESTION = "suggestion"
    NONE = "none"


@dataclass(frozen=True)
class NameMatch:
    kind: MatchKind
    # EXACT: every player with this name (usually one; two for e.g. "Sione Katoa").
    player_ids: tuple[int, ...] = ()
    # SUGGESTION: the real name to offer back to the user.
    suggestion: str | None = None


def match_name(typed: str, players: Iterable[tuple[int, str]]) -> NameMatch:
    query = normalize(typed)
    if len(query) < MIN_LENGTH:
        return NameMatch(MatchKind.NONE)

    by_normalized: dict[str, list[tuple[int, str]]] = {}
    for player_id, name in players:
        by_normalized.setdefault(normalize(name), []).append((player_id, name))

    exact = by_normalized.get(query)
    if exact:
        # dict.fromkeys drops repeats (a player listed under their name and an alias).
        return NameMatch(MatchKind.EXACT, player_ids=tuple(dict.fromkeys(pid for pid, _ in exact)))

    # token_sort_ratio ignores word order, so "hughes jahrome" still matches.
    best = process.extractOne(
        query, by_normalized.keys(), scorer=fuzz.token_sort_ratio, score_cutoff=SUGGEST_THRESHOLD
    )
    if best is None:
        return NameMatch(MatchKind.NONE)
    return NameMatch(MatchKind.SUGGESTION, suggestion=by_normalized[best[0]][0][1])
