"""Game actions shared by the API and the terminal CLI."""

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.config import get_settings
from clearyon.game import names
from clearyon.game.names import NameMatch
from clearyon.game.rarity import (
    BANDS,
    INVALID,
    TIME_UP,
    Band,
    award,
    rarest_players,
    static_scores,
)
from clearyon.game.templates import TEMPLATES
from clearyon.models import DailyPuzzle, Guess, Player, PlayerAlias, PuzzleQuestion


def today() -> date:
    return datetime.now(get_settings().tz).date()


def get_puzzle(session: Session, puzzle_date: date) -> DailyPuzzle | None:
    return session.scalar(select(DailyPuzzle).where(DailyPuzzle.puzzle_date == puzzle_date))


def match_name(session: Session, typed: str) -> NameMatch:
    """Recognise a typed name: exact, one "did you mean" suggestion, or nothing."""
    # Every spelling a player has appeared under counts ("Matt Dufty", "Matthew Dufty").
    players = [(pid, name) for pid, name in session.execute(select(Player.id, Player.name))]
    players += [
        (pid, name)
        for pid, name in session.execute(select(PlayerAlias.player_id, PlayerAlias.name))
    ]
    return names.match_name(typed, players)


def answer_games(session: Session, question: PuzzleQuestion) -> dict[int, int]:
    """Every valid answer for a question, mapped to that player's career games."""
    valid = TEMPLATES[question.template_key].valid_player_ids(session, question.params)
    rows = session.execute(select(Player.id, Player.career_games).where(Player.id.in_(valid)))
    return {pid: games for pid, games in rows}


# --- Guessing ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GuessResult:
    correct: bool
    score: int  # rarity 0-100
    band: Band
    player: Player | None  # None = time ran out
    valid_answer_count: int

    @property
    def timed_out(self) -> bool:
        return self.player is None


class AlreadyGuessedError(Exception):
    pass


class InvalidAnswerError(Exception):
    """A real player who doesn't fit the question. Nothing is recorded; the clock runs on."""

    def __init__(self, result: GuessResult):
        super().__init__(result.player.name if result.player else "")
        self.result = result


def score_guess(session: Session, question: PuzzleQuestion, player: Player | None) -> GuessResult:
    """Validate a guess and score it. Pure read: nothing is saved."""
    games = answer_games(session, question)
    if player is None:
        return GuessResult(False, 0, TIME_UP, None, len(games))
    if player.id not in games:
        return GuessResult(False, 0, INVALID, player, len(games))
    band = award(player.id, games, question.match_winner_player_id)
    return GuessResult(True, static_scores(games)[player.id], band, player, len(games))


def best_guess(session: Session, question: PuzzleQuestion, candidates: list[Player]) -> GuessResult:
    """Score a name that belongs to several players (e.g. two Sione Katoas).

    The guesser gets whichever reading of their answer scores best: they typed a real
    name that fits, so they shouldn't lose points to a namesake.
    """
    results = [score_guess(session, question, p) for p in candidates]
    return max(results, key=lambda r: (r.band.points, r.correct))


def submit_guess(
    session: Session, question: PuzzleQuestion, candidates: list[Player] | None, session_id: str
) -> GuessResult:
    """Record an answer. candidates None = time ran out.

    Raises InvalidAnswerError (and records nothing) if no candidate fits.
    """
    already = session.scalar(
        select(Guess.id).where(Guess.question_id == question.id, Guess.session_id == session_id)
    )
    if already is not None:
        raise AlreadyGuessedError
    if candidates is None:
        result = score_guess(session, question, None)
    else:
        result = best_guess(session, question, candidates)
        if not result.correct:
            raise InvalidAnswerError(result)
    player = result.player
    session.add(
        Guess(
            question_id=question.id,
            player_id=player.id if player else None,
            session_id=session_id,
            is_correct=result.correct,
            score=result.score,
            band=result.band.key,
            points=result.band.points,
        )
    )
    session.commit()
    return result


# --- Review (after all five are answered) -----------------------------------------------


class NotFinishedError(Exception):
    pass


@dataclass(frozen=True)
class QuestionReview:
    question: PuzzleQuestion
    your_answer: Player | None
    band: Band
    valid_answer_count: int
    rarest: list[tuple[Player, Band]]  # best answers you could have given
    most_picked: list[tuple[Player, int]]  # (player, % of correct guesses)


def review(session: Session, puzzle: DailyPuzzle, session_id: str) -> list[QuestionReview]:
    guesses = {
        g.question_id: g
        for g in session.scalars(
            select(Guess).where(
                Guess.session_id == session_id,
                Guess.question_id.in_([q.id for q in puzzle.questions]),
            )
        )
    }
    # Answers are only revealed once you can't use them any more.
    if len(guesses) < len(puzzle.questions):
        raise NotFinishedError
    return [_review_question(session, q, guesses[q.id]) for q in puzzle.questions]


def _review_question(session: Session, question: PuzzleQuestion, guess: Guess) -> QuestionReview:
    games = answer_games(session, question)
    chosen = question.match_winner_player_id
    best = sorted(games, key=lambda pid: (award(pid, games, chosen).points * -1, games[pid]))[:3]

    picks = Counter(
        session.scalars(
            select(Guess.player_id).where(Guess.question_id == question.id, Guess.is_correct)
        )
    )
    total = sum(picks.values())
    top_picks = [(pid, n) for pid, n in picks.most_common(3) if pid is not None]

    return QuestionReview(
        question=question,
        your_answer=session.get(Player, guess.player_id) if guess.player_id else None,
        band=BANDS[guess.band],
        valid_answer_count=len(games),
        rarest=[(_player(session, pid), award(pid, games, chosen)) for pid in best],
        most_picked=[(_player(session, pid), round(100 * n / total)) for pid, n in top_picks],
    )


def _player(session: Session, player_id: int) -> Player:
    player = session.get(Player, player_id)
    assert player is not None
    return player


# --- Curation ---------------------------------------------------------------------------


def rarest_tie(session: Session, question: PuzzleQuestion) -> list[Player]:
    """Players tied for rarest when nobody has been chosen yet; empty if no decision needed."""
    if question.match_winner_player_id is not None:
        return []
    tied = rarest_players(answer_games(session, question))
    if len(tied) < 2:
        return []
    return sorted((_player(session, pid) for pid in tied), key=lambda p: p.name)


def set_match_winner(session: Session, question: PuzzleQuestion, player: Player) -> None:
    if player.id not in answer_games(session, question):
        raise ValueError(f"{player.name} isn't a valid answer to: {question.prompt}")
    question.match_winner_player_id = player.id
    session.commit()
