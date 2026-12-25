"""The whole dry run, against a pretend Discord."""

import logging
from datetime import date

import httpx
import pytest
from helpers import ALEX, KIT, SAM, et, preview, share

from recap import __main__ as app
from recap.discord_api import Discord
from recap.window import snowflake

CHANNEL = 111111111111111111
ENV = {"DISCORD_BOT_TOKEN": "made.up-token_1", "DISCORD_CHANNEL_ID": str(CHANNEL)}
NOW = et("2026-12-25 09:00")
NICKNAMES = {ALEX: "Al_ex", SAM: "Sammy"}  # Kit has left the server


def raw(when, content, author, previews=(), bot=False):
    return {
        "id": str(snowflake(et(when))),
        "content": content,
        "author": {"id": str(author), "username": f"user{author}", "bot": bot},
        "embeds": [{"title": p, "description": None} for p in previews],
    }


CHAT = [
    raw("2026-12-23 23:59", share("Uncommet", 72, "999", "old"), SAM),  # before the window
    raw("2026-12-24 01:00", share("Uncommet", 73, "243", "aa"), ALEX, [preview("Uncommet", 73, "Thu 24 Dec")]),
    raw("2026-12-24 09:00", "private chatter", KIT),
    raw("2026-12-24 10:00", share("Uncommet", 73, "412", "bb"), KIT),
    raw("2026-12-24 11:00", share("Uncommet", 73, "9,999", "cc"), 900, bot=True),
    raw("2026-12-24 12:00", share("Echomost", 72, "724", "dd", icon="🏞️"), ALEX, [preview("Echomost", 72, "Thu 24 Dec")]),
    raw("2026-12-25 02:00", share("Uncommet", 74, "500", "ee"), SAM, [preview("Uncommet", 74, "Fri 25 Dec")]),
    raw("2026-12-25 02:05", share("Mystery", 9, "1", "ff"), SAM),
    raw("2026-12-25 07:00", share("Uncommet", 73, "5,000", "gg"), SAM, [preview("Uncommet", 73, "Thu 24 Dec")]),
]


def server(chat):
    def handler(request):
        assert request.method == "GET", "a dry run must not change anything"
        path = request.url.path.removeprefix("/api/v10/")
        if path == f"channels/{CHANNEL}":
            return httpx.Response(200, json={"guild_id": "55"})
        if path == f"channels/{CHANNEL}/messages":
            after = int(request.url.params["after"])
            return httpx.Response(200, json=[m for m in reversed(chat) if int(m["id"]) > after][-100:])
        player = int(path.removeprefix("guilds/55/members/"))
        if player in NICKNAMES:
            return httpx.Response(200, json={"nick": NICKNAMES[player]})
        return httpx.Response(404)

    return Discord("t", transport=httpx.MockTransport(handler), sleep=lambda s: None)


def dry_run(chat, **env):
    app.run(app.read_config(ENV | env, NOW), server(chat), lambda url: [])


def test_full_preview(capsys):
    dry_run(CHAT, SHOW_RECAP_IN_LOG="true")
    out = capsys.readouterr().out
    assert "Messages from people: 6" in out
    assert "Results found: 5" in out
    assert "for this day's puzzles: 3" in out
    assert "for another day's puzzle: 1" in out
    assert "skipped, no date found: 1" in out
    assert out.split("-" * 60 + "\n")[1] == (
        "## Gamefinity Stats for Thurs Dec 24\nHere are yesterday's games:\n"
        "### 🚀  Uncommet #73\n"
        "-# 🔥 1-day group streak · [Play](<https://gamefinity.io/s/bb>)\n"
        "🥇 🟥🟨🟩 **412** @user103\n"
        "🥈 🟥🟨🟩 **243** @Al_ex\n"
        "### 🏞️  Echomost #72\n"
        "-# 🔥 1-day group streak · [Play](<https://gamefinity.io/s/dd>)\n"
        "🥇 🟥🟨🟩 **724** Al\\_ex\n"
    )


@pytest.mark.parametrize("show", ["", "false"])
def test_log_has_only_counts_by_default(show, capsys, caplog):
    with caplog.at_level(logging.INFO):
        dry_run(CHAT, SHOW_RECAP_IN_LOG=show)
    said = capsys.readouterr().out + caplog.text
    assert "Uncommet #73: 2 player(s)" in said and "Echomost #72: 1 player(s)" in said
    for private in ("private chatter", "Al_ex", "Sammy", "user103", "gamefinity.io", "243", "412", str(ALEX), str(KIT)):
        assert private not in said.replace(str(CHAT[7]["id"]), "")


def test_earlier_day(capsys):
    dry_run(CHAT, RECAP_DATE="2026-12-23")
    out = capsys.readouterr().out
    assert "Recap day: Wed 23 Dec 2026" in out


def test_empty_day(capsys):
    dry_run([], SHOW_RECAP_IN_LOG="true")
    out = capsys.readouterr().out
    assert "No results for this day." in out and "Gamefinity Stats" not in out


def test_hint_when_the_message_content_intent_is_off(caplog):
    dry_run([m | {"content": "", "embeds": []} for m in CHAT])
    assert "Message Content Intent" in caplog.text


@pytest.mark.parametrize(
    "change, problem",
    [
        ({"DISCORD_BOT_TOKEN": ""}, "TOKEN is not set"),
        ({"DISCORD_BOT_TOKEN": "se cret"}, "characters"),
        ({"DISCORD_BOT_TOKEN": "“secret”"}, "characters"),
        ({"DISCORD_CHANNEL_ID": ""}, "CHANNEL_ID"),
        ({"DISCORD_CHANNEL_ID": "general"}, "CHANNEL_ID"),
        ({"MODE": "post"}, "not built yet"),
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
    assert config.window.day == date(2026, 12, 24) and not config.show_recap
    assert app.read_config(ENV | {"RECAP_DATE": "2026-12-20"}, NOW).window.day == date(2026, 12, 20)


def test_main_reports_problems_and_silences_request_logs(monkeypatch, capsys):
    for name in ("DISCORD_BOT_TOKEN", "DISCORD_CHANNEL_ID", "MODE", "RECAP_DATE"):
        monkeypatch.delenv(name, raising=False)
    assert app.main() == 1
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)
    assert not logging.getLogger("httpcore").isEnabledFor(logging.INFO)
