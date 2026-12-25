from datetime import date, timedelta

import pytest
from fake_discord import BOT, FakeDiscord
from helpers import ALEX, JO, KIT, NAMES, SAM, message, post

from recap.ranking import rank_games
from recap.render import UnplayedGame, render
from recap.streaks import Streak, read_recaps

D24 = date(2026, 12, 24)


def day(offset: int) -> date:
    return D24 + timedelta(days=offset)


def streak(recap: str, game="Uncommet") -> int:
    lines = recap.split("\n")
    title = next(i for i, line in enumerate(lines) if line.startswith("### ") and f" {game} #" in line)
    return int(lines[title + 1].removeprefix("-# 🔥 ").split("-day")[0])


# --- reading a recap back ---


@pytest.mark.parametrize("games", [1, 3, 40])
@pytest.mark.parametrize("on", [D24, date(2026, 12, 31), date(2027, 1, 1)])
def test_round_trip(games, on):
    names = [f"Game {i:02} *A_B* & Co" for i in range(games)]
    ranked = rank_games(
        post(p, 100 - p % 7, game=n, number=1200 + i, icon="🏞️", row="🟩" * 20)
        for i, n in enumerate(names) for p in (ALEX, SAM, KIT, JO)
    )  # fmt: skip
    days = {n.casefold(): 3 * i + 1 for i, n in enumerate(names)}
    sent = render(on, ranked, days, NAMES, [UnplayedGame("🎨", "Dejahue")])
    assert (len(sent) > 1) == (games == 40)

    morning = f"{on + timedelta(days=1)} 06:04"
    recaps = read_recaps([message(morning, m.content, BOT, bot=True, nth=i) for i, m in enumerate(sent)], BOT)
    assert list(recaps) == [on]
    assert recaps[on].complete
    assert recaps[on].streaks() == {n.casefold(): Streak("🏞️", n, days[n.casefold()]) for n in names}
    assert {(k.game, k.number, k.date) for k in recaps[on].numbers()} == {(n, 1200 + i, on) for i, n in enumerate(names)}


def test_one_long_game_is_read_back_once():
    sent = render(D24, rank_games(post(10**17 + i, 5000 - i, row="🟩" * 30) for i in range(80)), {"uncommet": 4}, {})
    recap = read_recaps([message("2026-12-25 06:04", m.content, BOT, nth=i) for i, m in enumerate(sent)], BOT)[D24]
    assert len(sent) > 1 and recap.complete
    assert recap.streaks() == {"uncommet": Streak("🚀", "Uncommet", 4)}


def test_only_the_bots_own_recaps_count():
    text = render(D24, rank_games([post(ALEX, 1)]), {"uncommet": 99}, NAMES)[0].content
    assert read_recaps([message("2026-12-25 06:04", text, ALEX)], BOT) == {}
    assert read_recaps([message("2026-12-25 06:04", "hello\n" + text, BOT)], BOT) == {}


# --- day after day, through the whole program ---


def test_continue_reset_and_new_game():
    d = FakeDiscord()
    for offset in (0, 1, 2, 4):
        d.play(day(offset))
    d.play(day(1), "Echomost", 73, SAM)
    seen = [d.post_morning_after(day(i)) for i in range(5)]
    assert [streak(r[0]) for r in (seen[0], seen[1], seen[2], seen[4])] == [1, 2, 3, 1]
    assert streak(seen[1][0], "Echomost") == 1
    assert "### 🚀  Echomost\n-# No one played this yesterday." in seen[2][0]
    assert "Echomost" not in seen[3][0]


def test_not_played_shows_once_then_nothing_is_posted():
    d = FakeDiscord()
    d.play(day(0))
    d.post_morning_after(day(0))
    (only_unplayed,) = d.post_morning_after(day(1))
    assert only_unplayed == (
        "## Gamefinity Stats for Fri Dec 25\nHere are yesterday's games:\n"
        "### 🚀  Uncommet\n-# No one played this yesterday."
    )
    assert d.post_morning_after(day(2)) == []
    assert d.post_morning_after(day(3)) == []
    d.play(day(4))
    assert streak(d.post_morning_after(day(4))[0]) == 1


def test_game_names_match_whatever_their_case():
    d = FakeDiscord()
    d.play(day(0), "Word Search Rush")
    d.post_morning_after(day(0))
    d.play(day(1), "WORD search rush")
    (recap,) = d.post_morning_after(day(1))
    assert streak(recap, "WORD search rush") == 2 and "No one played" not in recap


def test_streak_runs_through_new_year():
    d = FakeDiscord()
    for offset in range(6, 10):  # 30 Dec to 2 Jan
        d.play(day(offset))
    assert [streak(d.post_morning_after(day(i))[0]) for i in range(6, 10)] == [1, 2, 3, 4]


def test_known_number_from_yesterdays_recap_dates_a_post_without_a_preview():
    d = FakeDiscord()
    d.play(day(0))
    d.post_morning_after(day(0))
    d.play(day(1))
    d.messages[-1]["embeds"] = []
    assert streak(d.post_morning_after(day(1))[0]) == 2


# --- recovery ---


def with_history(played, posted):
    """People played on days `played`; the bot managed to post for days `posted`."""
    d = FakeDiscord()
    for offset in range(min(played), max(played) + 1):
        if offset in played:
            d.play(day(offset))
        if offset in posted:
            d.post_morning_after(day(offset))
    return d


@pytest.mark.parametrize("missed", range(1, 8))
def test_streak_survives_up_to_seven_missed_days(missed):
    d = with_history(range(-20, 1), range(-20, -missed))
    # The first ever recap could see 7 earlier days, but nobody had played then.
    assert streak(d.post_morning_after(day(0))[0]) == 21


def test_after_eight_missed_days_it_restarts_from_the_last_week():
    d = with_history(range(-20, 1), range(-20, -8))
    assert streak(d.post_morning_after(day(0))[0]) == 8


def test_first_ever_run_counts_the_week_before():
    assert streak(with_history(range(-20, 1), []).post_morning_after(day(0))[0]) == 8
    assert streak(with_history(range(-2, 1), []).post_morning_after(day(0))[0]) == 3
    assert streak(with_history([-3, -1, 0], []).post_morning_after(day(0))[0]) == 2


def test_recovery_applies_the_usual_rules_to_missed_days():
    d = with_history(range(-10, -3), range(-10, -3))  # daily, then recaps stop
    d.play(day(-3), time="23:59")
    d.play(day(-2), time="00:00")
    d.say(f"{day(0)} 02:00", "chat")
    # Day -1's puzzle, posted at 2 AM the next morning, still counts for day -1.
    d.messages.append(d.messages[-1] | {"id": str(int(d.messages[-1]["id"]) + 1)})
    late = FakeDiscord()
    late.play(day(-1))
    d.messages[-1] |= {k: late.messages[0][k] for k in ("content", "embeds")}
    d.play(day(0))
    assert streak(d.post_morning_after(day(0))[0]) == 11


def test_recovery_notices_a_gap_and_a_game_dropped_yesterday():
    d = with_history([-5, -4, -2, 0], [-5])
    d.play(day(-1), "Echomost", 71)
    (recap,) = d.post_morning_after(day(0))
    assert streak(recap) == 1
    assert "Echomost\n-# No one played this yesterday." in recap


def test_deleted_recap_gives_the_same_streaks():
    d = with_history(range(-4, 1), range(-4, 0))
    d.delete_recap(f"Dec {day(-1).day}\n")
    assert streak(d.post_morning_after(day(0))[0]) == 5


def busy_day(d, offset):
    for i in range(30):
        for author in (ALEX, SAM, KIT, JO):
            d.play(day(offset), f"Game {i:02}", 500 + offset, author, time=f"12:{i:02}", row="🟩" * 20)


def test_recap_with_a_missing_part_is_not_trusted():
    d = FakeDiscord()
    for offset in (-1, 0):
        busy_day(d, offset)
        d.post_morning_after(day(offset))
    d.delete_recap("Dec 24 (2/")
    busy_day(d, 1)
    recaps = d.post_morning_after(day(1))
    assert "".join(recaps).count("3-day group streak") == 30


def test_player_pasting_a_recap_is_ignored():
    d = FakeDiscord()
    d.play(day(0))
    d.play(day(1))
    fake = "## Gamefinity Stats for Thurs Dec 24\n### 🚀  Uncommet #73\n-# 🔥 99-day group streak"
    d.say("2026-12-25 06:10", fake, SAM)
    d.say("2026-12-25 06:11", fake, 900, bot=True)
    assert streak(d.post_morning_after(day(1))[0]) == 2
