import logging
from datetime import date

import httpx
import pytest
from helpers import ALEX, KIT, SAM, message, preview, share

from recap.parser import posts_from
from recap.puzzle_date import Known, date_posts, read_previews, share_page_titles, with_year
from recap.ranking import posts_for_day
from recap.window import Window

D23, D24, D25 = date(2026, 12, 23), date(2026, 12, 24), date(2026, 12, 25)


def dates(messages, **kwargs):
    return [(p.result.game, p.puzzle_date) for p in date_posts(posts_from(messages), messages, **kwargs)]


@pytest.mark.parametrize("title", ["PlayerOne scored 1,399 on Older Than You Think #73 (Thu 24 D...", "PlayerOne sc..."])
def test_title_cut_off_inside_the_date_is_not_misread(title):
    assert read_previews([title], D24) == []


def no_fetch(url):
    raise AssertionError("the share page should not be needed")


@pytest.mark.parametrize(
    "text, expected",
    [
        ("PlayerOne scored 243 on Uncommet #73 (Thu 24 Dec). Can you beat it?", Known("Uncommet", 73, D24)),
        ("Score to beat: 4,466 on Dejahue #63 (Tue 15 Dec).", Known("Dejahue", 63, date(2026, 12, 15))),
        ("Score to beat: 1,399 on Older Than You Think #73 (Thu 24 Dec, Standard). The same puzzle for everyone.",
         Known("Older Than You Think", 73, D24)),
        ("PlayerOne scored 1,399 on Older Than You Think #73 (Thu 24 Dec, Sta...", Known("Older Than You Think", 73, D24)),
        ("Sam on Fire scored 1,399 on Older Than You Think #73 (Thu 24 Dec). Can you beat it?",
         Known("Older Than You Think", 73, D24)),
    ],
)  # fmt: skip
def test_preview_wording(text, expected):
    assert read_previews([text], D24) == [expected]


@pytest.mark.parametrize(
    "day, month, posted, expected",
    [
        (31, "Dec", date(2027, 1, 1), date(2026, 12, 31)),
        (1, "Jan", date(2027, 1, 1), date(2027, 1, 1)),
        (1, "Jan", date(2026, 12, 31), date(2027, 1, 1)),
        (29, "Feb", date(2028, 3, 1), date(2028, 2, 29)),
        (29, "Feb", date(2026, 3, 1), None),
        (3, "Xyz", date(2026, 3, 1), None),
    ],
)
def test_year(day, month, posted, expected):
    assert with_year(day, month, posted) == expected


def test_new_year_posts_end_to_end():
    text = share("Uncommet", 80, "243", "aa") + "\n" + share("Uncommet", 81, "250", "bb")
    m = message("2027-01-01 02:00", text,
                previews=[preview("Uncommet", 80, "Thu 31 Dec"), preview("Uncommet", 81, "Fri 1 Jan")])  # fmt: skip
    assert dates([m], fetch_titles=no_fetch) == [
        ("Uncommet", date(2026, 12, 31)),
        ("Uncommet", date(2027, 1, 1)),
    ]


def test_date_from_own_preview_when_a_message_holds_several():
    text = share("Uncommet", 73, "243", "aa") + "\n" + share("Echomost", 72, "724", "bb")
    m = message("2026-12-24 09:00", text,
                previews=[preview("Echomost", 72, "Thu 24 Dec"), preview("Uncommet", 73, "Thu 24 Dec")])  # fmt: skip
    assert dates([m], fetch_titles=no_fetch) == [("Uncommet", D24), ("Echomost", D24)]


def test_date_from_another_posts_preview():
    ms = [
        message("2026-12-24 09:00", share("Uncommet", 73, "243", "aa")),
        message("2026-12-24 10:00", share("uncommet", 74, "300", "bb"), SAM,
                previews=[preview("Uncommet", 74, "Fri 25 Dec")]),
    ]  # fmt: skip
    assert dates(ms, fetch_titles=no_fetch) == [("Uncommet", D24), ("uncommet", D25)]


def test_date_from_previous_recap():
    ms = [message("2026-12-24 09:00", share("Uncommet", 73, "243", "aa"))]
    assert dates(ms, from_recap=[Known("Uncommet", 72, D23)], fetch_titles=no_fetch) == [("Uncommet", D24)]


def test_date_from_share_page_is_reused():
    asked = []

    def fetch(url):
        asked.append(url)
        return [preview("Uncommet", 73, "Thu 24 Dec")]

    ms = [
        message("2026-12-24 09:00", share("Uncommet", 73, "243", "aa")),
        message("2026-12-24 10:00", share("Uncommet", 72, "300", "bb"), SAM),
    ]
    assert dates(ms, fetch_titles=fetch) == [("Uncommet", D24), ("Uncommet", D23)]
    assert asked == ["https://gamefinity.io/s/aa"]


@pytest.mark.parametrize("titles", [[], ["Page not found"], [preview("Dejahue", 73, "Thu 24 Dec")]])
def test_skipped_with_a_warning_when_all_fail(titles, caplog):
    m = message("2026-12-24 09:00", share("Uncommet", 73, "243", "aa"))
    with caplog.at_level(logging.WARNING):
        assert dates([m], fetch_titles=lambda url: titles) == []
    assert str(m.id) in caplog.text and "Uncommet" not in caplog.text


def test_preview_beats_a_disagreeing_number(caplog):
    ms = [message(f"2026-12-24 0{h}:00", share("Uncommet", 73, "243", "aa"), a,
                  previews=[preview("Uncommet", 73, "Thu 24 Dec")]) for h, a in ((8, ALEX), (9, SAM))]  # fmt: skip
    odd = message("2026-12-24 10:00", share("Uncommet", 70, "9", "cc"), KIT,
                  previews=[preview("Uncommet", 70, "Thu 24 Dec")])  # fmt: skip
    with caplog.at_level(logging.WARNING):
        assert dates([*ms, odd]) == [("Uncommet", D24)] * 3
    assert "disagree" in caplog.text and str(odd.id) in caplog.text


def test_impossible_number_does_not_crash():
    m = message("2026-12-24 09:00", share("Uncommet", 99999999, "243", "aa"))
    assert dates([m], from_recap=[Known("Uncommet", 72, D23)]) == []


def test_different_numbers_same_date_kept_and_old_puzzle_dropped():
    ms = [
        message("2026-12-24 09:00", share("Uncommet", 73, "243", "aa"), previews=[preview("Uncommet", 73, "Thu 24 Dec")]),
        message("2026-12-24 09:01", share("Echomost", 72, "724", "bb"), previews=[preview("Echomost", 72, "Thu 24 Dec")]),
        message("2026-12-24 09:02", share("Dejahue", 63, "4,466", "cc"), previews=[preview("Dejahue", 63, "Tue 15 Dec")]),
    ]
    kept = posts_for_day(date_posts(posts_from(ms), ms), Window(D24))
    assert [(p.result.game, p.result.number) for p in kept] == [("Uncommet", 73), ("Echomost", 72)]


@pytest.mark.parametrize(
    "puzzle, when, recap_day",
    [  # every row of the table in section 1 of the plan
        ((73, "Thu 24 Dec"), "2026-12-24 01:00", D24),
        ((73, "Thu 24 Dec"), "2026-12-24 23:00", D24),
        ((73, "Thu 24 Dec"), "2026-12-25 02:00", D24),
        ((74, "Fri 25 Dec"), "2026-12-25 02:00", D25),
        ((73, "Thu 24 Dec"), "2026-12-25 06:30", None),
    ],
)
def test_which_recap_a_post_goes_in(puzzle, when, recap_day):
    number, label = puzzle
    ms = [message(when, share("Uncommet", number, "243", "aa"), previews=[preview("Uncommet", number, label)])]
    posts = date_posts(posts_from(ms), ms)
    counted = [d for d in (D23, D24, D25) if posts_for_day(posts, Window(d))]
    assert counted == ([recap_day] if recap_day else [])


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_share_page_titles():
    page = (
        "<html><head><title>PlayerOne scored 243 on Uncommet #73 (Thu 24 Dec) &amp; more</title>"
        '<meta property="og:description" content="Score to beat: 243 on Uncommet #73 (Thu 24 Dec).">'
    )
    with client(lambda request: httpx.Response(200, text=page)) as c:
        titles = share_page_titles(c, "https://gamefinity.io/s/aa")
    assert titles[0].endswith("(Thu 24 Dec) & more")
    assert read_previews(titles, D24) == [Known("Uncommet", 73, D24)] * 2


def test_share_page_failures_give_nothing():
    def broken(request):
        raise httpx.ConnectError("down")

    for handler in (broken, lambda request: httpx.Response(404, text="<title>Page not found</title>")):
        with client(handler) as c:
            assert share_page_titles(c, "https://gamefinity.io/s/aa") == []
