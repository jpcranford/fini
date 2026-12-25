from helpers import ALEX, JO, KIT, SAM, post

from recap.ranking import rank_games


def table(ranking):
    return [(e.rank, e.post.author_id, e.post.result.score) for e in ranking.entries]


def test_first_post_wins_even_if_a_later_score_is_higher():
    (g,) = rank_games([
        post(ALEX, 900, "2026-12-24 15:00", link="late"),
        post(ALEX, 100, "2026-12-24 09:00", link="early"),
        post(SAM, 500, "2026-12-24 12:00", link="sam"),
    ])  # fmt: skip
    assert table(g) == [(1, SAM, 500), (2, ALEX, 100)]


def test_first_result_within_one_message_wins():
    (g,) = rank_games([post(ALEX, 900, index=1), post(ALEX, 100, index=0)])
    assert table(g) == [(1, ALEX, 100)]


def test_ties_share_a_rank_and_link_to_the_earliest_post():
    (g,) = rank_games([
        post(ALEX, 500, "2026-12-24 15:00", link="late"),
        post(SAM, 500, "2026-12-24 09:00", link="early"),
        post(KIT, 100, "2026-12-24 08:00", link="third"),
        post(JO, 100, "2026-12-24 08:30", link="fourth"),
    ])  # fmt: skip
    assert table(g) == [(1, SAM, 500), (1, ALEX, 500), (3, KIT, 100), (3, JO, 100)]
    assert g.link.endswith("/early")


def test_game_order_and_case_insensitive_names():
    games = rank_games([
        post(ALEX, 1, game="Uncommet"),
        post(ALEX, 1, game="echomost", number=72),
        post(ALEX, 1, game="Zed"),
        post(SAM, 1, game="Zed"),
        post(SAM, 2, game="Echomost", number=72),
        post(KIT, 3, game="Echomost", number=72),
        post(ALEX, 1, game="Canoedle"),
    ])  # fmt: skip
    assert [(g.game, len(g.entries)) for g in games] == [
        ("Echomost", 3), ("Zed", 2), ("Canoedle", 1), ("Uncommet", 1),
    ]  # fmt: skip


def test_nothing_posted():
    assert rank_games([]) == []
