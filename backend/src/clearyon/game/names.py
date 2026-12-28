"""Turning what someone typed into a player.

Deliberately NOT an autocomplete: it never lists players. It either recognises the
name, offers ONE close spelling ("Did you mean ...?"), or says it doesn't know it. That
way it can't be used to browse who fits a question.

A last name alone works when it can only mean one player (`match_answer`). Spelling help
is stricter there: last names are short, so a loose match would turn mashed keys into a
player.

Pure functions over (id, name) pairs, so they're quick to test and tune.
"""

import re
import unicodedata
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from enum import StrEnum

from rapidfuzz import fuzz, process
from rapidfuzz.distance import OSA

# How similar (0-100) a typo must be to the real name to offer it as a suggestion.
SUGGEST_THRESHOLD = 80
MIN_LENGTH = 3
# Typos allowed in a last name typed alone: (at least this many letters, typos), longest
# first. Shorter than all of these must be spelled right. A swapped pair counts as one.
SURNAME_TYPOS = ((8, 2), (5, 1))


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
    SEVERAL = "several"  # a last name that could mean more than one player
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


def _surnames(name: str) -> set[str]:
    """Everything after the first name, and the last word of it: "Jack de Belin" can be
    typed as "de belin" or "belin". Hyphenated names stay whole."""
    words = name.split()[1:]
    return {normalize(" ".join(words)), normalize(words[-1])} if words else set()


def _typos_allowed(surname: str) -> int:
    return next((typos for length, typos in SURNAME_TYPOS if len(surname) >= length), 0)


def _closest_surname(query: str, surnames: Collection[str]) -> str | None:
    """The surname typed, allowing small typos. None if nothing is close, or two are as close."""
    if query in surnames:
        return query
    found: dict[str, int] = {}
    for surname in surnames:
        # The first letter must be right: people rarely miss it, and mashed keys usually do.
        if surname[0] != query[0] or surname.count(" ") != query.count(" "):
            continue
        # Judged on the shorter of the two, so "hunt" can't stretch into "hunte".
        limit = _typos_allowed(min(surname, query, key=len))
        distance = OSA.distance(query, surname, score_cutoff=limit)
        if distance <= limit:
            found[surname] = distance
    best = [s for s, d in found.items() if d == min(found.values())]
    return best[0] if len(best) == 1 else None


def match_answer(
    typed: str, players: Iterable[tuple[int, str]], fitting: Callable[[], Collection[int]]
) -> NameMatch:
    """Like `match_name`, but a last name alone also works if it can only mean one player.

    That's the only player with that last name, or else the only one who fits the question.
    Otherwise SEVERAL, whether two or none of them fit, so it doesn't give away which.
    `fitting` returns the ids that fit; it's only called for a shared last name.
    """
    players = list(players)
    query = normalize(typed)
    full = match_name(typed, players)
    if full.kind is MatchKind.EXACT or len(query) < MIN_LENGTH:
        return full

    by_surname: dict[str, dict[int, str]] = {}
    for player_id, name in players:
        for surname in _surnames(name):
            # setdefault: a player's main name comes first, their other spellings after.
            by_surname.setdefault(surname, {}).setdefault(player_id, name)
    if full.kind is MatchKind.SUGGESTION and query not in by_surname:
        return full
    surname = _closest_surname(query, by_surname.keys())
    if surname is None:
        return full

    sharing = by_surname[surname]
    # By name, not id: two Sione Katoas are one answer to offer.
    names = set(sharing.values())
    if len(names) > 1:
        fits = fitting()
        names = {name for player_id, name in sharing.items() if player_id in fits}
    if len(names) != 1:
        return NameMatch(MatchKind.SEVERAL)
    return NameMatch(MatchKind.SUGGESTION, suggestion=names.pop())
