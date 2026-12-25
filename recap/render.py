"""Write the recap text.

The heading and the game lines are also the bot's only memory: the next run
reads them back to work out streaks. If their wording changes here, the
patterns that read them must change too.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from .ranking import Entry, GameRanking

MESSAGE_LIMIT = 2000
MAX_ROW = 1000  # a longer "emoji row" is not a real one, and would not fit

_WEEKDAYS = "Mon Tues Wed Thurs Fri Sat Sun".split()
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}

NOT_PLAYED = "No one played this today."


@dataclass(frozen=True)
class UnplayedGame:
    icon: str
    game: str


@dataclass(frozen=True)
class OutgoingMessage:
    content: str
    mention_ids: tuple[int, ...]  # the only users this message may notify


@dataclass(frozen=True)
class _Piece:
    """Some text that must stay in one message, and who it mentions."""

    text: str
    mention_ids: tuple[int, ...] = ()


def heading(day: date, part: int = 1, total: int = 1) -> str:
    suffix = f" ({part}/{total})" if total > 1 else ""
    return (
        f"**Group Stats for {_WEEKDAYS[day.weekday()]} "
        f"{_MONTHS[day.month - 1]} {day.day}{suffix}**"
    )


# Keycap emoji (*️⃣) contain a real asterisk, which must be left alone.
_MARKDOWN = re.compile(r"[\\*_~`|\[\]<>](?!\ufe0f?\u20e3)")
_BIDI = re.compile(r"[\u202a-\u202e\u2066-\u2069]")  # can reverse the rest of a line


def escape(text: str) -> str:
    """Make text from a player show as written, with no formatting, pings or links."""
    text = _MARKDOWN.sub(r"\\\g<0>", _BIDI.sub("", text))
    return text.replace("@", "@\u200b").replace("://", ":\u200b//")


def unescape(text: str) -> str:
    """Undo escape(), for reading a game name back out of a recap."""
    return re.sub(r"\\([\\*_~`|\[\]<>])", r"\1", text.replace("\u200b", ""))


def length(text: str) -> int:
    """Length in UTF-16 units, the strictest way Discord could count."""
    return len(text.encode("utf-16-le")) // 2


def render(
    day: date,
    games: Sequence[GameRanking],
    streaks: Mapping[str, int],
    names: Mapping[int, str],
    unplayed: Iterable[UnplayedGame] = (),
) -> list[OutgoingMessage]:
    """The whole recap, as one or more messages. Empty if there is nothing to say.

    `streaks` is keyed by game_key(); `names` maps Discord user IDs to nicknames.
    """
    room = MESSAGE_LIMIT - length(heading(day, 99, 99)) - len("\n\n")
    mentioned: set[int] = set()

    blocks: list[_Piece] = []
    for game in games:
        blocks += _game_blocks(game, streaks[game.entries[0].post.result.key], names, mentioned, room)
    for game in sorted(unplayed, key=lambda g: g.game.casefold()):
        blocks.append(_Piece(f"{game.icon} **{escape(game.game)}**\n{NOT_PLAYED}"))

    parts = _pack(blocks, "\n\n", room)
    return [
        OutgoingMessage(f"{heading(day, i, len(parts))}\n\n{part.text}", part.mention_ids)
        for i, part in enumerate(parts, start=1)
    ]


def _game_blocks(
    game: GameRanking, streak: int, names: Mapping[int, str], mentioned: set[int], room: int
) -> list[_Piece]:
    """One game as one block, or several if it is too long for a single message."""
    title = f"{game.icon} **{escape(game.game)} #{game.number}**"
    pieces = [_entry(e, names, mentioned) for e in game.entries]
    pieces.append(_Piece(f"▶ Play: <{game.link}>"))

    # Without the streak, a "(continued)" line is not read back as a second game.
    more = f"{title} (continued)"
    chunks = _pack(pieces, "\n", room - length(f"{title} · 🔥 {streak}-day group streak\n"))
    return [
        _Piece(
            f"{f'{title} · 🔥 {streak}-day group streak' if i == 0 else more}\n{chunk.text}",
            chunk.mention_ids,
        )
        for i, chunk in enumerate(chunks)
    ]


def _entry(entry: Entry, names: Mapping[int, str], mentioned: set[int]) -> _Piece:
    player, result = entry.post.author_id, entry.post.result
    if player in mentioned:
        name, ids = escape(" ".join(names.get(player, "").split())) or "Unknown player", ()
    else:
        name, ids = f"<@{player}>", (player,)
        mentioned.add(player)

    # "4\." shows as "4." but stops Discord treating it as a list, which it would
    # renumber, turning a tie for 4th (4, 4, 6) into 4, 5, 6.
    place = _MEDALS.get(entry.rank, f"{entry.rank}\\.")
    line = f"{place} {name}: **{result.score:,}**"
    row = escape(result.row)
    if row and length(row) <= MAX_ROW:
        line += ("\n" if "\n" in row else " ") + row
    return _Piece(line, ids)


def _pack(pieces: Iterable[_Piece], separator: str, room: int) -> list[_Piece]:
    """Join pieces into as few chunks as possible, in order, none longer than `room`."""
    chunks: list[_Piece] = []
    for piece in pieces:
        if chunks:
            joined = chunks[-1].text + separator + piece.text
            if length(joined) <= room:
                chunks[-1] = _Piece(joined, chunks[-1].mention_ids + piece.mention_ids)
                continue
        chunks.append(piece)
    return chunks
