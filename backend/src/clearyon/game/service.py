"""Game actions shared by the API and the terminal CLI."""

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from clearyon.config import get_settings
from clearyon.game import names
from clearyon.game.names import NameMatch
from clearyon.game.rarity import (
    BANDS,
    INVALID,
    MATCH_WINNER,
    SCORING_BANDS,
    TIME_UP,
    Band,
    award,
    obscurity_scores,
    rarest_players,
)
from clearyon.game.templates import answer_games
from clearyon.models import (
    DailyPuzzle,
    Guess,
    Player,
    PlayerAlias,
    PuzzleQuestion,
    TierOverride,
)


def today() -> date:
    return datetime.now(get_settings().tz).date()


def next_puzzle_at(now: datetime | None = None) -> datetime:
    """When the next set goes live: the coming midnight in the game's timezone (AEDT)."""
    tz = get_settings().tz
    local = (now or datetime.now(tz)).astimezone(tz)
    return datetime.combine(local.date() + timedelta(days=1), time(), tzinfo=tz)


def get_puzzle(session: Session, puzzle_date: date) -> DailyPuzzle | None:
    return session.scalar(select(DailyPuzzle).where(DailyPuzzle.puzzle_date == puzzle_date))


def match_answer(session: Session, question: PuzzleQuestion, typed: str) -> NameMatch:
    """Recognise a typed name: exact, one "did you mean" suggestion, a last name several
    players share, or nothing."""
    # Every spelling a player has appeared under counts ("Matt Dufty", "Matthew Dufty").
    players = [(pid, name) for pid, name in session.execute(select(Player.id, Player.name))]
    players += [
        (pid, name)
        for pid, name in session.execute(select(PlayerAlias.player_id, PlayerAlias.name))
    ]
    return names.match_answer(typed, players, lambda: answer_scores(session, question).keys())


@dataclass(frozen=True)
class Tiers:
    """One question's valid answers: the algorithm's view plus your hand-made calls."""

    career: dict[int, int]
    relevant: dict[int, int] | None  # count in the question's context, if it has one
    fame: dict[int, float]
    scores: dict[int, float]  # obscurity 0-100, higher = rarer
    chosen: int | None  # hand-picked match winner
    overrides: dict[int, Band]  # hand-picked bands

    def band(self, player_id: int) -> Band:
        return award(player_id, self.scores, self.chosen, self.overrides)

    def auto_band(self, player_id: int) -> Band:
        """What the algorithm alone would give."""
        return award(player_id, self.scores)

    def is_set_by_hand(self, player_id: int) -> bool:
        return player_id in self.overrides or player_id == self.chosen


def question_tiers(session: Session, question: PuzzleQuestion) -> Tiers:
    answers = answer_games(session, question.template_key, question.params)
    career, relevant = answers.career, answers.relevant
    rows = session.execute(
        select(TierOverride.player_id, TierOverride.band).where(
            TierOverride.question_id == question.id
        )
    )
    return Tiers(
        career=career,
        relevant=relevant,
        fame=answers.fame,
        scores=obscurity_scores(relevant, answers.fame),
        chosen=question.match_winner_player_id,
        overrides={pid: BANDS[band] for pid, band in rows if pid in career},
    )


def answer_scores(session: Session, question: PuzzleQuestion) -> dict[int, float]:
    """Every valid answer for a question, mapped to its obscurity (0-100, higher = rarer)."""
    return question_tiers(session, question).scores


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
    tiers = question_tiers(session, question)
    scores = tiers.scores
    if player is None:
        return GuessResult(False, 0, TIME_UP, None, len(scores))
    if player.id not in scores:
        return GuessResult(False, 0, INVALID, player, len(scores))
    return GuessResult(True, round(scores[player.id]), tiers.band(player.id), player, len(scores))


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


# --- Review (after every question is answered) -----------------------------------------------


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


@dataclass(frozen=True)
class Standing:
    players: int  # everyone who finished this set, you included
    rank: int | None  # 1 = top score; equal totals share a rank. None = you haven't finished


def standing(session: Session, puzzle: DailyPuzzle, session_id: str) -> Standing:
    """How your total compares with everyone else who finished the same set."""
    ids = [q.id for q in puzzle.questions]
    rows = session.execute(
        select(Guess.session_id, func.sum(Guess.points), func.count())
        .where(Guess.question_id.in_(ids))
        .group_by(Guess.session_id)
    )
    totals = {sid: total for sid, total, answered in rows if answered == len(ids)}
    mine = totals.pop(session_id, None)
    if mine is None:
        return Standing(players=len(totals), rank=None)
    ahead = sum(total > mine for total in totals.values())
    return Standing(players=len(totals) + 1, rank=ahead + 1)


def _review_question(session: Session, question: PuzzleQuestion, guess: Guess) -> QuestionReview:
    tiers = question_tiers(session, question)
    scores = tiers.scores
    best = sorted(scores, key=lambda pid: (-tiers.band(pid).points, -scores[pid]))[:3]

    return QuestionReview(
        question=question,
        your_answer=session.get(Player, guess.player_id) if guess.player_id else None,
        band=BANDS[guess.band],
        valid_answer_count=len(scores),
        rarest=[(_player(session, pid), tiers.band(pid)) for pid in best],
        most_picked=most_picked(session, question),
    )


def most_picked(session: Session, question: PuzzleQuestion) -> list[tuple[Player, int]]:
    """The three most common answers, each with its % of the correct guesses."""
    picks = Counter(
        session.scalars(
            select(Guess.player_id).where(Guess.question_id == question.id, Guess.is_correct)
        )
    )
    total = sum(picks.values())
    top = [(pid, n) for pid, n in picks.most_common(3) if pid is not None]
    return [(_player(session, pid), round(100 * n / total)) for pid, n in top]


def _player(session: Session, player_id: int) -> Player:
    player = session.get(Player, player_id)
    assert player is not None
    return player


# --- Curation ---------------------------------------------------------------------------


def rarest_tie(session: Session, question: PuzzleQuestion) -> list[Player]:
    """Players tied for rarest when nobody has been chosen yet; empty if no decision needed."""
    if question.match_winner_player_id is not None:
        return []
    tiers = question_tiers(session, question)
    tied = rarest_players({p: s for p, s in tiers.scores.items() if p not in tiers.overrides})
    if len(tied) < 2:
        return []
    return sorted((_player(session, pid) for pid in tied), key=lambda p: p.name)


def set_match_winner(session: Session, question: PuzzleQuestion, player: Player) -> None:
    if player.id not in answer_scores(session, question):
        raise ValueError(f"{player.name} isn't a valid answer to: {question.prompt}")
    question.match_winner_player_id = player.id
    session.commit()


SETTABLE_BANDS = {b.key: b for b in (MATCH_WINNER, *SCORING_BANDS)}


def set_tiers(session: Session, question: PuzzleQuestion, moves: dict[int, str | None]) -> None:
    """Put answers in bands by hand: player id -> band key, or None = the algorithm's call.

    All or nothing: one bad move and none are saved. Only changes scoring for guesses made
    from now on; recorded guesses keep their band.
    """
    if not moves.keys() <= answer_scores(session, question).keys():
        raise ValueError("Not a valid answer to this question")
    if unknown := {b for b in moves.values() if b is not None} - SETTABLE_BANDS.keys():
        raise ValueError(f"Unknown band: {', '.join(sorted(unknown))}")
    winners = [pid for pid, band in moves.items() if band == MATCH_WINNER.key]
    if len(winners) > 1:
        raise ValueError("Only one player can be the match winner")
    _save_tiers(session, question, moves)
    session.commit()


def _save_tiers(session: Session, question: PuzzleQuestion, moves: dict[int, str | None]) -> None:
    session.execute(
        delete(TierOverride).where(
            TierOverride.question_id == question.id, TierOverride.player_id.in_(moves)
        )
    )
    if question.match_winner_player_id in moves:
        question.match_winner_player_id = None
    for player_id, band in moves.items():
        if band == MATCH_WINNER.key:
            question.match_winner_player_id = player_id  # replaces any previous winner
        elif band is not None:
            session.add(TierOverride(question_id=question.id, player_id=player_id, band=band))


def pin_reviewed_tiers(session: Session, start: date) -> list[date]:
    """Fix every answer's current band on days you've sorted by hand, and on `start` (today).

    Run before anything that changes the algorithm's scores, so those days stay exactly as
    you left them. Doesn't commit. Returns the days pinned.
    """
    pinned = []
    for puzzle in session.scalars(
        select(DailyPuzzle)
        .where(DailyPuzzle.puzzle_date >= start)
        .order_by(DailyPuzzle.puzzle_date)
    ):
        tiers = {q: question_tiers(session, q) for q in puzzle.questions}
        if puzzle.puzzle_date > start and not any(
            t.overrides or t.chosen is not None for t in tiers.values()
        ):
            continue  # untouched and not started: the new scores can apply
        for question, t in tiers.items():
            _save_tiers(session, question, {pid: t.band(pid).key for pid in t.scores})
        pinned.append(puzzle.puzzle_date)
    session.flush()
    return pinned
