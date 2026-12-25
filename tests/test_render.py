import re
from datetime import date, timedelta

import pytest
from helpers import ALEX, JO, KIT, NAMES, SAM, post

from recap.ranking import rank_games
from recap.render import UnplayedGame, escape, heading, length, render, unescape

D24 = date(2026, 12, 24)
TOP = "## Gamefinity Stats for Thurs Dec 24\nHere are yesterday's games:\n"


def recap(posts, streaks=None, names=NAMES, unplayed=()):
    games = rank_games(posts)
    streaks = streaks or {g.entries[0].post.result.key: 1 for g in games}
    return render(D24, games, streaks, names, unplayed)


def test_chosen_format():
    (m,) = recap(
        [
            post(ALEX, 412, row="🟩🟨🟩🟨🟥🟩🟩🟨", link="xxxxxxxxxxx"),
            post(SAM, 243, row="🟥🟨🟨🟨🟥🟥🟥🟨", link="zzzz"),
            post(SAM, 1715, game="Loomlarge", icon="📏", row="🟩🟩🟥🟩", link="yyyyyyyyyyy"),
        ],
        {"uncommet": 5, "loomlarge": 1},
        unplayed=[UnplayedGame("🎨", "Dejahue")],
    )
    assert m.content == TOP + (
        "### 🚀  Uncommet #73\n"
        "-# 🔥 5-day group streak · [Play](<https://gamefinity.io/s/xxxxxxxxxxx>)\n"
        "🥇 🟩🟨🟩🟨🟥🟩🟩🟨 **412** <@101>\n"
        "🥈 🟥🟨🟨🟨🟥🟥🟥🟨 **243** <@102>\n"
        "### 📏  Loomlarge #73\n"
        "-# 🔥 1-day group streak · [Play](<https://gamefinity.io/s/yyyyyyyyyyy>)\n"
        "🥇 🟩🟩🟥🟩 **1,715** Sam\n"
        "### 🎨  Dejahue\n"
        "-# No one played this yesterday."
    )
    assert m.mention_ids == (ALEX, SAM)


def test_weekday_names():
    monday = date(2026, 12, 21)
    names = [heading(monday + timedelta(days=i)).split()[4] for i in range(7)]
    assert names == ["Mon", "Tues", "Wed", "Thurs", "Fri", "Sat", "Sun"]
    assert heading(date(2027, 1, 1), 2, 3) == "## Gamefinity Stats for Fri Jan 1 (2/3)"


def test_place_markers():
    scores = [20, 19, 18, 17, 17, 15, 14, 13, 12, 11, 10, 10, 8]
    (m,) = recap([post(1000 + i, score) for i, score in enumerate(scores)])
    places = [line.split(" ")[0] for line in m.content.split("\n")[4:]]
    # The last three are escaped so that Discord doesn't renumber them as a list.
    assert places == "🥇 🥈 🥉 4️⃣ 4️⃣ 6️⃣ 7️⃣ 8️⃣ 9️⃣ 🔟 11\\. 11\\. 13\\.".split()


def test_rows_over_several_lines_missing_or_absurd():
    (m,) = recap([post(ALEX, 3, row="🟩🟥\n🟨🟨"), post(SAM, 2, row=""), post(KIT, 1, row="🟩" * 900)])
    assert m.content.split("\n")[4:] == ["🥇 **3** <@101>", "🟩🟥", "🟨🟨", "🥈 **2** <@102>", "🥉 **1** <@103>"]


def test_only_unplayed_games_and_nothing_at_all():
    (m,) = recap([], unplayed=[UnplayedGame("🚀", "Uncommet"), UnplayedGame("🎨", "Dejahue")])
    assert m.content == TOP + (
        "### 🎨  Dejahue\n-# No one played this yesterday.\n"
        "### 🚀  Uncommet\n-# No one played this yesterday."
    )
    assert m.mention_ids == ()
    assert recap([]) == []


def test_split_between_games():
    posts = [post(p, 100 - p % 7, game=f"Game {g:02}", row="🟩" * 20) for g in range(20) for p in (ALEX, SAM, KIT, JO)]
    messages = recap(posts)
    assert len(messages) > 1
    for i, m in enumerate(messages, start=1):
        assert length(m.content) <= 2000
        intro = "\nHere are yesterday's games:" if i == 1 else ""
        assert m.content.startswith(f"## Gamefinity Stats for Thurs Dec 24 ({i}/{len(messages)}){intro}\n### ")
        assert "(continued)" not in m.content
        # Every game keeps all four of its players in the same message.
        assert m.content.count("group streak") * 4 == m.content.count("🟩" * 20)
    # One mention per player across the whole recap, and only that message may notify them.
    everything = "".join(m.content for m in messages)
    assert sorted(re.findall(r"<@(\d+)>", everything)) == ["101", "102", "103", "104"]
    for m in messages:
        assert re.findall(r"<@(\d+)>", m.content) == [str(i) for i in m.mention_ids]
    assert everything.count("group streak") == everything.count("[Play](<") == 20


def test_one_game_too_long_for_a_message():
    posts = [post(10**17 + i, 5000 - i, row="🟩" * 30) for i in range(80)]
    messages = recap(posts)
    assert len(messages) > 1 and all(length(m.content) <= 2000 for m in messages)
    everything = "\n".join(m.content for m in messages)
    assert everything.count("group streak") == 1
    assert everything.count("### 🚀  Uncommet #73 (continued)\n") == len(messages) - 1
    assert [i for m in messages for i in m.mention_ids] == [10**17 + i for i in range(80)]


def test_largest_possible_entries_still_fit():
    big = [post(10**18 + i, 10**14, game="*" + "W" * 79, icon="🚀" * 20, row="*" * 499) for i in range(4)]
    big += [post(10**18 + i, 1, game="Other", row="") for i in range(4)]
    messages = recap(big, names={10**18 + i: "*" * 32 for i in range(4)})
    assert all(length(m.content) <= 2000 for m in messages)


@pytest.mark.parametrize(
    "nickname, shown",
    [
        ("@everyone", "@\u200beveryone"),
        ("**bold**", r"\*\*bold\*\*"),
        ("<@&55>", "\\<@\u200b&55\\>"),
        ("[x](https://example.com)", "\\[x\\](https:\u200b//example.com)"),
        ("a\nb", "a b"),
        ("\u202eflip", "flip"),
        ("", "Unknown player"),
    ],
)
def test_hostile_nicknames_are_harmless(nickname, shown):
    posts = [post(ALEX, 1, game="A Game"), post(ALEX, 1, game="B Game")]
    (m,) = recap(posts, names={ALEX: nickname})
    assert m.content.endswith(f"🥇 🟥🟨🟩 **1** {shown}")
    assert m.mention_ids == (ALEX,)


def test_row_cannot_fake_part_of_a_recap():
    fake = "## Gamefinity Stats for Fri Dec 25\n### 🚀  Uncommet\n-# 🔥 99-day group streak\n@everyone"
    (m,) = recap([post(ALEX, 1, row=fake)])
    lines = m.content.split("\n")
    for start in ("## ", "### ", "-# "):
        assert len([line for line in lines if line.startswith(start)]) == 1
    assert "@everyone" not in m.content


def test_keycap_emoji_in_a_row_are_left_alone():
    (m,) = recap([post(ALEX, 1, row="#️⃣*️⃣1️⃣\n#️⃣*️⃣1️⃣")])
    assert m.content.endswith("\n#️⃣*️⃣1️⃣\n#️⃣*️⃣1️⃣")


@pytest.mark.parametrize(
    "name", ["Older Than You Think", "A*B_C|D", r"back\slash", "x@y", "[Q] <R>", "*️⃣ Star", "# Hash", "- Dash"]
)
def test_escaped_game_names_can_be_read_back(name):
    assert unescape(escape(name)) == name
