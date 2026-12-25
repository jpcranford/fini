"""Group streaks, worked out from the bot's own earlier recaps.

Nothing is saved between runs. Yesterday's recap shows each game's streak, so
today's is one more. If that recap is missing, start from the latest complete
one in the past week and replay the days since then from the players' posts.

The two patterns below must match what render.py writes.
"""

import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from .models import Message, game_key
from .puzzle_date import Known, with_year
from .ranking import GameRanking
from .render import UnplayedGame, unescape
from .window import posted_at

DAYS_BACK = 7  # the most missed days that can be recovered

_HEAD = re.compile(
    r"## Gamefinity Stats for (?:Mon|Tues|Wed|Thurs|Fri|Sat|Sun) "
    r"(?P<mon>[A-Z][a-z]{2}) (?P<day>\d{1,2})"
    r"(?: \((?P<part>\d+)/(?P<total>\d+)\))?(?:\n|$)"
)
_GAME = re.compile(
    r"^### (?P<icon>\S+) +(?P<game>.+) #(?P<num>\d+)\n-# 🔥 (?P<days>\d+)-day group streak", re.M
)


@dataclass(frozen=True)
class Streak:
    icon: str
    game: str
    days: int


def titles(content: str) -> tuple[str, ...]:
    """The game headings in one recap message, played or not."""
    return tuple(line for line in content.split("\n") if line.startswith("### "))


@dataclass(frozen=True)
class Recap:
    """A recap found in the channel, possibly with some of its messages missing."""

    day: date
    total: int  # how many messages it was split into
    parts: Mapping[int, Message]  # by part number, starting at 1

    @property
    def complete(self) -> bool:
        return all(i in self.parts for i in range(1, self.total + 1))

    @property
    def first_id(self) -> int:
        return self.parts[min(self.parts)].id

    def _games(self) -> Iterable[re.Match[str]]:
        for part in sorted(self.parts):
            yield from _GAME.finditer(self.parts[part].content)

    def streaks(self) -> dict[str, Streak]:
        found = (Streak(m["icon"], unescape(m["game"]), int(m["days"])) for m in self._games())
        return {game_key(s.game): s for s in found}

    def numbers(self) -> list[Known]:
        """The puzzle numbers it shows, whose date is the recap's own day."""
        return [Known(unescape(m["game"]), int(m["num"]), self.day) for m in self._games()]


def read_recaps(messages: Iterable[Message], bot_id: int) -> dict[date, Recap]:
    """The bot's own recaps, by day. Look-alikes from anyone else are ignored."""
    found: dict[tuple[date, int], dict[int, Message]] = defaultdict(dict)
    for message in sorted(messages, key=lambda m: m.id):
        head = _HEAD.match(message.content) if message.author_id == bot_id else None
        if not head:
            continue
        day = with_year(int(head["day"]), head["mon"], posted_at(message.id).date())
        if day:
            found[day, int(head["total"] or 1)][int(head["part"] or 1)] = message

    recaps: dict[date, Recap] = {}
    for (day, total), parts in found.items():
        recap, other = Recap(day, total, parts), recaps.get(day)
        # Two versions of one day can only come from tinkering; use the fuller one.
        if not other or (recap.complete, recap.first_id) > (other.complete, other.first_id):
            recaps[day] = recap
    return recaps


def has_day_before(day: date, recaps: Mapping[date, Recap]) -> bool:
    recap = recaps.get(day - timedelta(days=1))
    return bool(recap and recap.complete)


def next_day(before: Mapping[str, Streak], games: Sequence[GameRanking]) -> dict[str, Streak]:
    """Streaks after one more day: a game played again gains a day, a new one starts at 1."""
    return {
        g.key: Streak(g.icon, g.game, before[g.key].days + 1 if g.key in before else 1) for g in games
    }


def streaks_before(
    day: date, recaps: Mapping[date, Recap], games_on: Callable[[date], Sequence[GameRanking]]
) -> dict[str, Streak]:
    """Every streak as it stood at the end of the day before `day`."""
    streaks: dict[str, Streak] = {}
    missed = DAYS_BACK
    for days_missed in range(DAYS_BACK + 1):
        recap = recaps.get(day - timedelta(days=days_missed + 1))
        if recap and recap.complete:
            streaks, missed = recap.streaks(), days_missed
            break
    for days_ago in range(missed, 0, -1):
        streaks = next_day(streaks, games_on(day - timedelta(days=days_ago)))
    return streaks


def unplayed(before: Mapping[str, Streak], games: Sequence[GameRanking]) -> list[UnplayedGame]:
    """Games that had a streak yesterday and were not played today."""
    played = {g.key for g in games}
    return [UnplayedGame(s.icon, s.game) for key, s in before.items() if key not in played]
