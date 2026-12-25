"""Work out which Gamefinity day a recap covers and which messages count for it."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")
CUTOFF = time(6)  # a day's puzzles count until 6:00 AM the next day
DISCORD_EPOCH_MS = 1420070400000

_UNIX_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def snowflake(moment: datetime) -> int:
    """The lowest Discord message ID possible at this moment."""
    unix_ms = (moment.astimezone(timezone.utc) - _UNIX_EPOCH) // timedelta(milliseconds=1)
    return (unix_ms - DISCORD_EPOCH_MS) << 22


def posted_at(message_id: int) -> datetime:
    """When a message was posted, in Eastern time."""
    unix_ms = (message_id >> 22) + DISCORD_EPOCH_MS
    return (_UNIX_EPOCH + timedelta(milliseconds=unix_ms)).astimezone(EASTERN)


@dataclass(frozen=True)
class Window:
    """One recap day and the 30 hours of posts that can count for it."""

    day: date

    # Both ends are built from the calendar, not by adding hours, so the days
    # when the clocks change come out right.
    @property
    def start(self) -> datetime:
        return datetime.combine(self.day, time(0), EASTERN)

    @property
    def end(self) -> datetime:
        return datetime.combine(self.day + timedelta(days=1), CUTOFF, EASTERN)

    def contains(self, message_id: int) -> bool:
        """Midnight itself is in; 6:00:00 AM the next day is out."""
        return snowflake(self.start) <= message_id < snowflake(self.end)


def latest_window(now: datetime) -> Window:
    """The most recent day whose 6 AM cutoff has passed."""
    today = now.astimezone(EASTERN).date()
    window = Window(today - timedelta(days=1))
    if now.astimezone(timezone.utc) < window.end.astimezone(timezone.utc):
        window = Window(today - timedelta(days=2))
    return window
