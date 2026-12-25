"""Shared builders for tests. All players and share links are made up."""

from datetime import date, datetime

from recap.models import Message, Post, Result
from recap.window import EASTERN, snowflake

ALEX, SAM, KIT, JO, MAX = 101, 102, 103, 104, 105
NAMES = {ALEX: "Alex", SAM: "Sam", KIT: "Kit", JO: "Jo", MAX: "Max"}


def et(text: str) -> datetime:
    """'2026-12-24 01:00' as Eastern time."""
    return datetime.fromisoformat(text).replace(tzinfo=EASTERN)


def message(when: str, content: str = "", author: int = ALEX, *, bot=False, previews=(), nth=0):
    return Message(
        id=snowflake(et(when)) + nth,
        author_id=author,
        content=content,
        is_bot=bot,
        preview_texts=tuple(previews),
    )


def post(
    author: int,
    score: int,
    when: str = "2026-12-24 12:00",
    *,
    game="Uncommet",
    number=73,
    icon="🚀",
    row="🟥🟨🟩",
    link="aaaa",
    day: date | None = date(2026, 12, 24),
    index=0,
) -> Post:
    result = Result(icon, game, number, row, score, f"https://gamefinity.io/s/{link}")
    return Post(result, snowflake(et(when)), author, index, day)


def share(game: str, number: int, score: str, link: str, icon="🚀", row="🟥🟨🟩") -> str:
    """A result in layout A."""
    return f"{icon} {game} #{number}\n{row}\n{score} https://gamefinity.io/s/{link}"


def preview(game: str, number: int, when: str, score="243") -> str:
    return f"PlayerOne scored {score} on {game} #{number} ({when}). Can you beat it?"
