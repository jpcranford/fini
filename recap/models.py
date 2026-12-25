"""Plain data passed between the steps. No logic that depends on Discord."""

from dataclasses import dataclass
from datetime import date


def game_key(name: str) -> str:
    """The form of a game name used for matching: case and spacing are ignored."""
    return " ".join(name.replace("\u200b", "").split()).casefold()


@dataclass(frozen=True)
class Message:
    """The parts of a Discord message that the recap uses."""

    id: int
    author_id: int
    content: str
    is_bot: bool = False
    author_name: str = ""  # used only if the player has since left the server
    # Title and description of each link preview, as plain strings.
    preview_texts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Result:
    """One shared game result, as written in a message."""

    icon: str
    game: str
    number: int
    row: str  # emoji row(s) exactly as posted; may be empty or several lines
    score: int
    url: str

    @property
    def key(self) -> str:
        return game_key(self.game)


@dataclass(frozen=True)
class Post:
    """A result, plus who posted it and when."""

    result: Result
    message_id: int
    author_id: int
    index: int = 0  # position within the message, when it holds several results
    puzzle_date: date | None = None

    @property
    def order(self) -> tuple[int, int]:
        """Sorts posts from earliest to latest."""
        return (self.message_id, self.index)
