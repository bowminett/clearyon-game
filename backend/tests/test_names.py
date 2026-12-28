import pytest

from clearyon.game.names import MatchKind, NameMatch, match_answer, match_name, normalize

PLAYERS = [
    (1, "Jahrome Hughes"),
    (2, "Va'a Semu"),
    (3, "Kalani Leuluai-Going"),
    (4, "Sione Katoa"),
    (5, "Sione Katoa"),  # a different player with the same name
    (6, "Cameron Munster"),
]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Va'a Semu", "vaa semu"),
        ("Kalani Leuluai-Going", "kalani leuluai going"),
        ("  JOSÉ   smith ", "jose smith"),
    ],
)
def test_normalize(raw: str, expected: str):
    assert normalize(raw) == expected


@pytest.mark.parametrize("typed", ["jahrome hughes", "JAHROME HUGHES", " Jahrome  Hughes "])
def test_exact_ignores_case_and_spacing(typed: str):
    assert match_name(typed, PLAYERS).player_ids == (1,)


def test_exact_ignores_punctuation():
    assert match_name("vaa semu", PLAYERS).player_ids == (2,)
    assert match_name("kalani leuluai going", PLAYERS).player_ids == (3,)


def test_same_name_returns_every_player():
    match = match_name("sione katoa", PLAYERS)
    assert match.kind is MatchKind.EXACT
    assert set(match.player_ids) == {4, 5}


@pytest.mark.parametrize("typo", ["jahrom hughs", "jarome hughes", "hughes jahrome"])
def test_typo_gets_one_suggestion(typo: str):
    match = match_name(typo, PLAYERS)
    assert (match.kind, match.suggestion) == (MatchKind.SUGGESTION, "Jahrome Hughes")


@pytest.mark.parametrize("typed", ["", "ja", "munster", "smith", "someone else entirely"])
def test_partial_or_unknown_names_reveal_nothing(typed: str):
    # A surname alone isn't enough: otherwise typing fragments would list players.
    assert match_name(typed, PLAYERS).kind is MatchKind.NONE


# --- Last name alone -----------------------------------------------------------------

LEAGUE = [
    *PLAYERS,
    (7, "Cameron Smith"),
    (8, "Brandon Smith"),
    (9, "Jack de Belin"),
    (10, "Alan Hunt"),
    (11, "Matt Dufty"),
    (11, "Matthew Dufty"),  # another spelling of the same player
]


def _answer(typed: str, fits: set[int] | None = None) -> NameMatch:
    return match_answer(typed, LEAGUE, lambda: fits or set())


@pytest.mark.parametrize(
    ("typed", "name"),
    [
        ("munster", "Cameron Munster"),
        ("Leuluai-Going", "Kalani Leuluai-Going"),
        ("de belin", "Jack de Belin"),
        ("belin", "Jack de Belin"),
        ("hunt", "Alan Hunt"),
        ("dufty", "Matt Dufty"),
        ("katoa", "Sione Katoa"),  # two players, but one name to offer
    ],
)
def test_the_only_player_with_a_last_name_is_offered(typed: str, name: str):
    # Offered whether or not they fit, so it gives nothing away.
    assert _answer(typed) == NameMatch(MatchKind.SUGGESTION, suggestion=name)


def test_shared_last_name_offers_the_one_who_fits():
    assert _answer("smith", {8, 1}).suggestion == "Brandon Smith"


def test_shared_last_name_says_the_same_if_none_or_several_fit():
    assert _answer("smith", {1}) == _answer("smith", {7, 8}) == NameMatch(MatchKind.SEVERAL)


@pytest.mark.parametrize("typo", ["munstr", "munsterr", "munsetr"])
def test_small_typo_in_a_last_name(typo: str):
    assert _answer(typo).suggestion == "Cameron Munster"


@pytest.mark.parametrize(
    "typed", ["hint", "hunts", "bunster", "monstar", "asdfgh", "sm", "cameron"]
)
def test_loose_matches_to_a_last_name_are_refused(typed: str):
    assert _answer(typed).kind is MatchKind.NONE


def test_full_names_still_work():
    assert _answer("cameron smith").player_ids == (7,)
    assert _answer("camron smith").suggestion == "Cameron Smith"
