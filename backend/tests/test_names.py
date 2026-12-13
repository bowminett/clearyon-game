import pytest

from clearyon.game.names import MatchKind, match_name, normalize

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
