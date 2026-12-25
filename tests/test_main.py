"""The whole dry run, against a pretend Discord."""

import logging
import re
from datetime import date

import pytest
from fake_discord import CHANNEL, ENV, FakeDiscord
from helpers import ALEX, KIT, SAM, et, preview, share

from recap import __main__ as app

NOW = et("2026-12-25 09:00")
AT = "2026-12-25 09:00"


@pytest.fixture
def chat():
    d = FakeDiscord()
    d.say("2026-12-23 23:59", share("Uncommet", 72, "999", "old"), SAM)  # before the window
    d.say("2026-12-24 01:00", share("Uncommet", 73, "243", "aa"), ALEX, [preview("Uncommet", 73, "Thu 24 Dec")])
    d.say("2026-12-24 09:00", "private chatter", KIT)
    d.say("2026-12-24 10:00", share("Uncommet", 73, "412", "bb"), KIT)
    d.say("2026-12-24 11:00", share("Uncommet", 73, "9,999", "cc"), 900, bot=True)
    d.say("2026-12-24 12:00", share("Echomost", 72, "724", "dd", icon="🏞️"), ALEX, [preview("Echomost", 72, "Thu 24 Dec")])
    d.say("2026-12-25 02:00", share("Uncommet", 74, "500", "ee"), SAM, [preview("Uncommet", 74, "Fri 25 Dec")])
    d.say("2026-12-25 02:05", share("Mystery", 9, "1", "ff"), SAM)
    d.say("2026-12-25 07:00", share("Uncommet", 73, "5,000", "gg"), SAM, [preview("Uncommet", 73, "Thu 24 Dec")])
    return d


def test_full_preview(chat, capsys):
    chat.run(AT, SHOW_RECAP_IN_LOG="true")
    out = capsys.readouterr().out
    assert "Messages from people: 6" in out
    assert "Results found: 5" in out
    assert "for this day's puzzles: 3" in out
    assert "for another day's puzzle: 1" in out
    assert "skipped, no date found: 1" in out
    assert out.split("-" * 60 + "\n")[1] == (
        "## Gamefinity Stats for Thurs Dec 24\nHere are yesterday's games:\n"
        "### 🚀  Uncommet #73\n"
        "-# 🔥 2-day group streak · [Play](<https://gamefinity.io/s/bb>)\n"
        "🥇 🟥🟨🟩 **412** @user103\n"
        "🥈 🟥🟨🟩 **243** @Al_ex\n"
        "### 🏞️  Echomost #72\n"
        "-# 🔥 1-day group streak · [Play](<https://gamefinity.io/s/dd>)\n"
        "🥇 🟥🟨🟩 **724** Al\\_ex\n"
    )


@pytest.mark.parametrize("show", ["", "false"])
def test_log_has_only_counts_by_default(show, chat, capsys, caplog):
    with caplog.at_level(logging.INFO):
        chat.run(AT, SHOW_RECAP_IN_LOG=show)
    said = capsys.readouterr().out + caplog.text
    assert "Uncommet #73: 2 player(s), streak 2" in said and "Echomost #72: 1 player(s), streak 1" in said
    for private in ("private chatter", "Al_ex", "Sammy", "user103", "gamefinity.io", "243", "412", str(ALEX), str(KIT)):
        assert private not in re.sub(r"Message \d+", "", said)


def test_earlier_day(chat, capsys):
    chat.run(AT, RECAP_DATE="2026-12-23")
    out = capsys.readouterr().out
    assert "Recap day: Wed 23 Dec 2026" in out


def test_empty_day(capsys):
    FakeDiscord().run(AT, SHOW_RECAP_IN_LOG="true")
    out = capsys.readouterr().out
    assert "Nothing to post" in out and "Gamefinity Stats" not in out


def test_hint_when_the_message_content_intent_is_off(chat, caplog):
    chat.messages = [m | {"content": "", "embeds": []} for m in chat.messages]
    chat.run(AT)
    assert "Message Content Intent" in caplog.text


@pytest.mark.parametrize(
    "change, problem",
    [
        ({"DISCORD_BOT_TOKEN": ""}, "TOKEN is not set"),
        ({"DISCORD_BOT_TOKEN": "se cret"}, "characters"),
        ({"DISCORD_BOT_TOKEN": "“secret”"}, "characters"),
        ({"DISCORD_CHANNEL_ID": ""}, "CHANNEL_ID"),
        ({"DISCORD_CHANNEL_ID": "general"}, "CHANNEL_ID"),
        ({"MODE": "other"}, "dry-run or post"),
        ({"RECAP_DATE": "24 Dec"}, "2026-12-24"),
        ({"RECAP_DATE": "2026-12-25"}, "not finished"),
    ],
)
def test_bad_settings(change, problem):
    with pytest.raises(app.ConfigError, match=problem) as caught:
        app.read_config(ENV | change, NOW)
    assert "secret" not in str(caught.value) and "general" not in str(caught.value)


def test_settings():
    config = app.read_config(ENV | {"DISCORD_BOT_TOKEN": " made.up-token_1\n"}, NOW)
    assert (config.token, config.channel_id) == ("made.up-token_1", CHANNEL)
    assert config.window.day == date(2026, 12, 24) and config.is_yesterday
    assert not config.post and not config.show_recap
    older = app.read_config(ENV | {"RECAP_DATE": "2026-12-20", "MODE": "post"}, NOW)
    assert older.window.day == date(2026, 12, 20) and older.post and not older.is_yesterday


def test_main_reports_problems_and_silences_request_logs(monkeypatch, capsys):
    for name in ("DISCORD_BOT_TOKEN", "DISCORD_CHANNEL_ID", "MODE", "RECAP_DATE"):
        monkeypatch.delenv(name, raising=False)
    assert app.main() == 1
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)
    assert not logging.getLogger("httpcore").isEnabledFor(logging.INFO)


def test_dry_run_never_posts_and_says_what_posting_would_do(chat, capsys):
    chat.run(AT)
    assert not [p for p in chat.paths if p.startswith("POST")]
    assert "No earlier recap to reply to." in capsys.readouterr().out
    chat.post("2026-12-24 06:04")
    chat.post("2026-12-25 06:04")
    chat.paths.clear()
    chat.run(AT)
    out = capsys.readouterr().out
    assert "It would reply to the recap for Wed 23 Dec." in out and "posting would do nothing" in out
    assert not [p for p in chat.paths if p.startswith("POST")]


@pytest.fixture
def crashing(monkeypatch, chat):
    """main() against the pretend Discord, with a bug that quotes everything it was given."""

    def boom(*args, **kwargs):
        raise ValueError(f"unexpected value: {args!r}")

    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    for name in ("MODE", "RECAP_DATE", "SHOW_RECAP_IN_LOG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MODE", "post")
    monkeypatch.setenv("RECAP_DATE", "2026-12-24")
    chat.now = et(AT)
    monkeypatch.setattr(app, "Discord", lambda token: chat.client())
    return lambda step: monkeypatch.setattr(app, step, boom)


@pytest.mark.parametrize("step", ["render", "publish", "rank_games", "player_names", "print_counts", "date_posts"])
def test_a_crash_never_puts_private_details_in_a_public_log(step, crashing, chat, capsys, caplog):
    crashing(step)
    assert app.main() == 1
    printed = capsys.readouterr()
    said = printed.out + printed.err + caplog.text
    assert "Unexpected ValueError at __main__.py:" in said
    for private in ("unexpected value", "Al_ex", "user103", "private chatter", "412", "gamefinity.io", "<@"):
        assert private not in re.sub(r"Message \d+", "", said)


def test_a_crash_is_shown_in_full_on_your_own_computer(crashing, monkeypatch):
    crashing("render")
    monkeypatch.setenv("SHOW_RECAP_IN_LOG", "true")
    with pytest.raises(ValueError, match="unexpected value"):
        app.main()
