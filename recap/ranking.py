"""Pick the posts that count for a day and rank them, game by game."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from .models import Post
from .window import Window


@dataclass(frozen=True)
class Entry:
    rank: int
    post: Post


@dataclass(frozen=True)
class GameRanking:
    icon: str
    game: str
    number: int
    entries: tuple[Entry, ...]  # best first; tied players in the order they posted

    @property
    def key(self) -> str:
        return self.entries[0].post.result.key

    @property
    def link(self) -> str:
        """The winner's link. On a tie, the one posted first."""
        return self.entries[0].post.result.url


def posts_for_day(posts: Iterable[Post], window: Window) -> list[Post]:
    """That day's puzzles, posted before that day's cutoff."""
    return [p for p in posts if p.puzzle_date == window.day and window.contains(p.message_id)]


def rank_games(posts: Iterable[Post]) -> list[GameRanking]:
    """Rank one day's posts. Most-played games come first, then alphabetical."""
    first: dict[tuple[str, int], Post] = {}
    for post in sorted(posts, key=lambda p: p.order):
        first.setdefault((post.result.key, post.author_id), post)

    by_game: dict[str, list[Post]] = defaultdict(list)
    for (key, _), post in first.items():
        by_game[key].append(post)

    ordered = sorted(by_game.items(), key=lambda item: (-len(item[1]), item[0]))
    return [_rank(game_posts) for _, game_posts in ordered]


def _rank(posts: list[Post]) -> GameRanking:
    ordered = sorted(posts, key=lambda p: (-p.result.score, p.order))
    entries: list[Entry] = []
    for position, post in enumerate(ordered, start=1):
        tied = entries and entries[-1].post.result.score == post.result.score
        entries.append(Entry(entries[-1].rank if tied else position, post))

    def usual(values: Iterable) -> object:
        return Counter(values).most_common(1)[0][0]

    return GameRanking(
        icon=usual(p.result.icon for p in posts),
        game=usual(p.result.game for p in posts),
        number=usual(p.result.number for p in posts),
        entries=tuple(entries),
    )
