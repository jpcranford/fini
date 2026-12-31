"""Posting: replies, notifications, and never posting anything twice."""

import logging
from datetime import timedelta

import pytest
from fake_discord import BOT, FakeDiscord
from helpers import ALEX, KIT, SAM, et
from test_streaks import busy_day, day, streak

from recap.discord_api import DiscordError


@pytest.fixture
def played():
    d = FakeDiscord()
    d.play(day(0))
    return d


def test_running_twice_posts_once(played, capsys):
    assert len(played.post_morning_after(day(0))) == 1
    assert played.post("2026-12-25 06:30") == []
    assert played.post("2026-12-25 22:00") == []
    assert "already posted" in capsys.readouterr().out


def test_split_recap_twice_posts_once():
    d = FakeDiscord()
    busy_day(d, 0)
    assert len(d.post_morning_after(day(0))) > 2
    assert d.post("2026-12-25 07:00") == []


def test_only_missing_parts_are_posted():
    d = FakeDiscord()
    busy_day(d, 0)
    first = d.post_morning_after(day(0))
    d.delete_recap("(2/")
    assert d.post("2026-12-25 07:00") == [first[1]]
    assert d.post("2026-12-25 07:01") == []


def test_refuses_to_mix_two_versions_of_a_recap():
    d = FakeDiscord()
    busy_day(d, 0)
    d.post_morning_after(day(0))
    d.delete_recap("(2/")
    d.messages = [m for m in d.messages if "Game 03" not in m["content"] or m["author"]["id"] == str(BOT)]
    before = len(d.messages)
    with pytest.raises(DiscordError, match="no longer matches"):
        d.post("2026-12-25 07:00")
    assert len(d.messages) == before


@pytest.mark.parametrize(
    "trouble", [["lost"], ["stored"], ["dropped"], ["limited"], ["lost", "lost"], ["lost", "dropped"], ["limited", "stored"]]
)
def test_a_failed_send_never_duplicates_or_loses_the_recap(played, trouble):
    played.trouble = trouble
    played.post_morning_after(day(0))
    assert len(played.recaps) == 1


def test_trouble_in_the_middle_of_a_split_recap():
    d, calm = FakeDiscord(), FakeDiscord()
    busy_day(d, 0)
    busy_day(calm, 0)
    d.trouble = ["", "dropped", "lost"]
    d.post_morning_after(day(0))
    calm.post_morning_after(day(0))
    assert d.recaps == calm.recaps


def test_gives_up_when_discord_stays_down_and_the_next_run_finishes(played):
    played.trouble = ["lost"] * 3
    with pytest.raises(DiscordError, match="run it again"):
        played.post_morning_after(day(0))
    assert played.recaps == []
    assert len(played.post("2026-12-25 07:00")) == 1


def test_refusal_is_not_retried(played):
    played.trouble = ["forbidden"]
    with pytest.raises(DiscordError, match="Send Messages"):
        played.post_morning_after(day(0))
    assert played.recaps == []


def reply_target(d, body):
    wanted = body.get("message_reference", {}).get("message_id")
    return next((m["content"].split("\n")[0] for m in d.messages if m["id"] == wanted), None)


def test_each_recap_replies_to_the_one_before():
    d = FakeDiscord()
    busy_day(d, 0)
    d.post_morning_after(day(0))
    parts = len(d.posts)
    d.play(day(1))
    d.post_morning_after(day(1))
    d.play(day(4))
    d.post_morning_after(day(4))  # nothing was posted for days 2 and 3
    assert all("message_reference" not in body for body in d.posts[:parts])
    assert reply_target(d, d.posts[parts]) == f"## Gamefinity Stats for Thurs Dec 24 (1/{parts})"
    assert reply_target(d, d.posts[parts + 1]) == "## Gamefinity Stats for Fri Dec 25"
    assert d.posts[parts]["message_reference"]["fail_if_not_exists"] is False


def test_only_the_first_part_is_a_reply(played):
    played.post_morning_after(day(0))
    busy_day(played, 1)
    played.post_morning_after(day(1))
    assert ["message_reference" in body for body in played.posts[1:]] == [True] + [False] * (len(played.posts) - 2)


def test_only_first_mentions_can_notify():
    d = FakeDiscord()
    d.play(day(0), "Uncommet", author=ALEX)
    d.play(day(0), "Uncommet", author=SAM, time="12:01")
    d.play(day(0), "Echomost", 72, author=ALEX, time="12:02")
    d.post_morning_after(day(0))
    assert d.posts[0]["allowed_mentions"] == {"parse": [], "users": [str(ALEX), str(SAM)], "replied_user": False}


def test_filling_in_an_older_day():
    d = FakeDiscord()
    for offset in range(-3, 1):
        d.play(day(offset))
    d.play(day(-2), "Echomost", 70, KIT, time="13:00")
    d.post_morning_after(day(-3))
    d.post_morning_after(day(-2))
    d.post_morning_after(day(0))
    (recap,) = d.post("2026-12-25 09:00", RECAP_DATE="2026-12-23")
    assert recap.startswith("## Gamefinity Stats for Wed Dec 23\n### 🚀  Uncommet #72\n")
    assert streak(recap) == 3
    assert recap.endswith("### 🚀  Echomost\n-# No one played this.")
    assert reply_target(d, d.posts[-1]) == "## Gamefinity Stats for Tues Dec 22"


def test_post_log_has_no_private_details(played, capsys, caplog):
    played.play(day(0), author=SAM, score="412", time="13:00")
    with caplog.at_level(logging.INFO):
        played.run("2026-12-25 06:04", MODE="post", SHOW_RECAP_IN_LOG="true")
    said = capsys.readouterr().out + caplog.text
    assert "Posted 1 message(s)." in said
    for private in ("Al_ex", "Sammy", "gamefinity.io", "412", "<@", str(ALEX)):
        assert private not in said


def test_hourly_runs_post_each_recap_once_right_after_the_cutoff():
    d = FakeDiscord()
    for offset in (0, 1, 4):  # nobody plays on days 2 and 3
        d.play(day(offset))
    posted = []
    start = et("2026-12-24 07:04")
    for hour in range(6 * 24):
        now = start + timedelta(hours=hour)
        for recap in d.post(f"{now:%Y-%m-%d %H:%M}"):
            posted.append((f"{now:%d %b %H:%M}", recap.split("\n")[0].removeprefix("## Gamefinity Stats for ")))
    assert posted == [
        ("25 Dec 06:04", "Thurs Dec 24"),
        ("26 Dec 06:04", "Fri Dec 25"),
        ("27 Dec 06:04", "Sat Dec 26"),  # only "No one played this yesterday."
        ("29 Dec 06:04", "Mon Dec 28"),
        ("30 Dec 06:04", "Tues Dec 29"),  # only "No one played this yesterday."
    ]
