from datetime import date, datetime, timedelta, timezone

import pytest
from helpers import et, message

from recap.window import Window, latest_window, posted_at, snowflake

D24 = Window(date(2026, 12, 24))


@pytest.mark.parametrize(
    "now, day",
    [
        ("2026-12-25 06:04", date(2026, 12, 24)),  # normal
        ("2026-12-25 06:00", date(2026, 12, 24)),  # exactly the cutoff
        ("2026-12-25 05:59", date(2026, 12, 23)),  # just before it
        ("2026-12-25 14:30", date(2026, 12, 24)),  # hours late
        ("2026-12-25 23:59", date(2026, 12, 24)),
        ("2027-01-01 06:04", date(2026, 12, 31)),
        ("2026-03-08 06:04", date(2026, 3, 7)),  # clocks go forward that morning
        ("2026-11-01 06:04", date(2026, 10, 31)),  # clocks go back that morning
    ],
)
def test_latest_day(now, day):
    assert latest_window(et(now)).day == day
    assert latest_window(et(now).astimezone(timezone.utc)).day == day


@pytest.mark.parametrize(
    "day, start_utc, end_utc, hours",
    [
        (date(2026, 12, 24), "2026-12-24T05:00", "2026-12-25T11:00", 30),
        (date(2026, 7, 4), "2026-07-04T04:00", "2026-07-05T10:00", 30),
        # Clocks go forward 8 Mar 2026: the hour is lost at 2 AM on that day,
        # which falls inside both the 7 Mar and 8 Mar windows.
        (date(2026, 3, 7), "2026-03-07T05:00", "2026-03-08T10:00", 29),
        (date(2026, 3, 8), "2026-03-08T05:00", "2026-03-09T10:00", 29),
        # Clocks go back 1 Nov 2026.
        (date(2026, 10, 31), "2026-10-31T04:00", "2026-11-01T11:00", 31),
        (date(2026, 11, 1), "2026-11-01T04:00", "2026-11-02T11:00", 31),
    ],
)
def test_window_ends(day, start_utc, end_utc, hours):
    w = Window(day)
    start, end = w.start.astimezone(timezone.utc), w.end.astimezone(timezone.utc)
    assert start.strftime("%Y-%m-%dT%H:%M") == start_utc
    assert end.strftime("%Y-%m-%dT%H:%M") == end_utc
    assert end - start == timedelta(hours=hours)


def test_edges():
    assert D24.contains(message("2026-12-24 00:00").id)
    assert not D24.contains(message("2026-12-24 00:00").id - 1)
    assert not D24.contains(message("2026-12-25 06:00").id)
    assert D24.contains(message("2026-12-25 06:00").id - 1)


def test_snowflake_round_trip():
    # The worked example in Discord's API documentation.
    when = datetime(2016, 4, 30, 11, 18, 25, 796000, tzinfo=timezone.utc)
    assert posted_at(175928847299117063) == when
    assert snowflake(when) == 175928847299117063 >> 22 << 22
