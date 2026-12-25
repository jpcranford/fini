import logging

import pytest
from helpers import ALEX, message, share

from recap.parser import has_unused_link, parse, posts_from

LAYOUT_A = "🚀 Uncommet #73\n🟥🟨🟨🟨🟥🟥🟥🟨\n243 https://gamefinity.io/s/exampleaaaa"
LAYOUT_B = "https://gamefinity.io/s/examplebbbb 🏞️ Echomost #72\n⭐⭐🟩🟩🟩⭐⭐⭐\n724"
LAYOUT_B_WRAPPED = "https://gamefinity.io/s/examplebbbb 🏞️\nEchomost #72\n⭐⭐🟩🟩🟩⭐⭐⭐\n724"


def brief(text):
    return [(r.game, r.number, r.score, r.url.rsplit("/", 1)[1]) for r in parse(text)]


UNCOMMET = ("Uncommet", 73, 243, "exampleaaaa")
ECHOMOST = ("Echomost", 72, 724, "examplebbbb")


def test_layout_a():
    (r,) = parse(LAYOUT_A)
    assert (r.icon, r.row) == ("🚀", "🟥🟨🟨🟨🟥🟥🟥🟨")
    assert brief(LAYOUT_A) == [UNCOMMET]


@pytest.mark.parametrize("text", [LAYOUT_B, LAYOUT_B_WRAPPED])
def test_layout_b(text):
    (r,) = parse(text)
    assert (r.icon, r.row) == ("🏞️", "⭐⭐🟩🟩🟩⭐⭐⭐")
    assert brief(text) == [ECHOMOST]


def test_windows_line_endings():
    assert brief(LAYOUT_A.replace("\n", "\r\n")) == [UNCOMMET]


@pytest.mark.parametrize(
    "before",
    [
        "Have you guys tried the color one\n",
        "Nice one!\n",
        "So close...\n",
        "lol 😂\n",
        "lol 😂 ",
        "Ha! ",
        "lol 😂 beat this ",
        "lol 😂 beat this: ",
        "Beat me 😂 at this one\n\n",
        "I'm #1 😎\n",
        "https://example.com/page\n",
    ],
)
@pytest.mark.parametrize("layout, expected", [(LAYOUT_A, UNCOMMET), (LAYOUT_B, ECHOMOST)])
def test_text_before(before, layout, expected):
    assert brief(before + layout) == [expected]
    assert parse(before + layout)[0].icon in ("🚀", "🏞️")


@pytest.mark.parametrize("after", ["\nHave you guys tried the color one", " so hard today", "\n\n😂 #1"])
@pytest.mark.parametrize("layout, expected", [(LAYOUT_A, UNCOMMET), (LAYOUT_B, ECHOMOST)])
def test_text_after(after, layout, expected):
    assert brief(layout + after) == [expected]


@pytest.mark.parametrize("gap", ["\n", "\n\n", "\nand\n", " "])
@pytest.mark.parametrize(
    "first, second, expected",
    [
        (LAYOUT_A, LAYOUT_B, [UNCOMMET, ECHOMOST]),
        (LAYOUT_B, LAYOUT_A, [ECHOMOST, UNCOMMET]),
        (LAYOUT_A, LAYOUT_A.replace("Uncommet", "Loomlarge"), [UNCOMMET, ("Loomlarge", *UNCOMMET[1:])]),
        (LAYOUT_B, LAYOUT_B.replace("Echomost", "Dejahue"), [ECHOMOST, ("Dejahue", *ECHOMOST[1:])]),
    ],
)
def test_two_results_in_one_message(first, second, expected, gap):
    assert brief(first + gap + second) == expected


@pytest.mark.parametrize(
    "game, number, score, value",
    [
        ("Dejahue", 63, "4,466", 4466),
        ("Uncommet", 71, "265", 265),
        ("Loomlarge", 73, "1,715", 1715),
        ("Uncommet", 73, "243", 243),
        ("Canoedle", 73, "1,957", 1957),
        ("Echomost", 72, "724", 724),
        ("Older Than You Think", 73, "1,399", 1399),
        ("Word Search Rush", 73, "19,676", 19676),
    ],
)
def test_real_samples(game, number, score, value):
    layout_a = share(game, number, score, "abcd")
    layout_b = f"https://gamefinity.io/s/abcd 🎲 {game} #{number}\n🟩🟥\n{score}"
    assert brief(layout_a) == brief(layout_b) == [(game, number, value, "abcd")]


@pytest.mark.parametrize(
    "text",
    [
        "Wordle 1,283 4/6\n\n⬛🟨⬛⬛⬛\n🟩🟩🟩🟩🟩",
        "https://gamefinity.io/s/exampleaaaa",
        "try this 😂 https://gamefinity.io/s/exampleaaaa",
        "good morning everyone",
        "I scored 243 on Uncommet #73!",
        "🚀 Uncommet #73\n🟥🟨\n243",  # no link
        "",
    ],
)
def test_not_a_result(text):
    assert parse(text) == []


@pytest.mark.parametrize("name", ["What's That?", "Rock & Roll: Part 2", "Café–Quiz", "Who’s Who", "24/7", "Q"])
def test_punctuation_in_game_names(name):
    assert [r.game for r in parse(share(name, 73, "50", "abcd"))] == [name]


def test_multi_line_and_missing_rows():
    (r,) = parse(share("Letter Grid", 73, "50", "abcd", row="🟩🟥\n🟨🟨\n⬛⬛"))
    assert r.row == "🟩🟥\n🟨🟨\n⬛⬛"
    (r,) = parse("🚀 Uncommet #73\n243 https://gamefinity.io/s/abcd")
    assert (r.row, r.score) == ("", 243)


def test_keycap_emoji_in_icon_and_row():
    (r,) = parse(share("Number Game", 73, "50", "abcd", icon="1️⃣", row="1️⃣2️⃣*️⃣"))
    assert (r.icon, r.row) == ("1️⃣", "1️⃣2️⃣*️⃣")


@pytest.mark.parametrize(
    "link", ["<https://gamefinity.io/s/abcd>", "https://www.gamefinity.io/s/abcd?ref=x", "http://gamefinity.io/s/abcd/"]
)
def test_link_variants_are_tidied(link):
    (r,) = parse(f"🚀 Uncommet #73\n🟥\n243 {link}")
    assert r.url == "https://gamefinity.io/s/abcd"


def test_unused_link():
    assert not has_unused_link(LAYOUT_A, parse(LAYOUT_A))
    assert has_unused_link("https://gamefinity.io/s/other\n" + LAYOUT_A, parse(LAYOUT_A))


def test_posts_from_skips_bots_and_warns_by_id_only(caplog):
    good = message("2026-12-24 09:00", LAYOUT_A + "\n" + LAYOUT_B)
    bot = message("2026-12-24 09:01", LAYOUT_A, 900, bot=True)
    odd = message("2026-12-24 09:02", "secret text https://gamefinity.io/s/zzzz")
    with caplog.at_level(logging.WARNING):
        posts = posts_from([odd, bot, good])
    assert [(p.message_id, p.author_id, p.index) for p in posts] == [(good.id, ALEX, 0), (good.id, ALEX, 1)]
    assert str(odd.id) in caplog.text
    assert "secret" not in caplog.text and "zzzz" not in caplog.text


def test_long_junk_is_quick():
    import time

    started = time.perf_counter()
    for junk in ("🚀" * 4000, "🚀 " * 2000, "🚀 a #1\n" * 500, "🚀 " + "a " * 2000, "🚀 a #1\n" + "🟥\n" * 2000):
        parse(junk)
    assert time.perf_counter() - started < 2
