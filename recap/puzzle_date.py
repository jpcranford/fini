"""Find the date of each result's puzzle.

Puzzle numbers differ between games, so a number alone says nothing. The date
comes from, in order: Discord's preview of the link, another known number for
the same game, or the share page. If all three fail the result is left out.
"""

import html
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date

import httpx

from .models import Message, Post, game_key
from .window import posted_at

log = logging.getLogger(__name__)

# "PlayerOne scored 243 on Uncommet #73 (Thu 24 Dec). Can you beat it?"
# "Score to beat: 4,466 on Dejahue #63 (Tue 15 Dec)."
# "Score to beat: 1,399 on Older Than You Think #73 (Thu 24 Dec, Standard)."
# Discord cuts long titles short ("(Thu 24 Dec, Sta..."); the description is whole.
# Requiring the score before "on" keeps a player called "Sam on Fire" from
# being read as part of the game name.
_PREVIEW = re.compile(
    r"\d on (?P<game>[^\n#]+?) #(?P<num>\d[\d,]*) "
    r"\([A-Z][a-z]+ (?P<day>\d{1,2}) (?P<mon>[A-Z][a-z]{2})[a-z]*[,)]"
)
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def with_year(day: int, month: str, near: date) -> date | None:
    """Add the missing year, choosing the one that lands closest to `near`."""
    if month[:3] not in _MONTHS:
        return None
    options = []
    for year in (near.year - 1, near.year, near.year + 1):
        try:
            options.append(date(year, _MONTHS.index(month[:3]) + 1, day))
        except ValueError:  # 29 Feb in a non-leap year
            pass
    return min(options, key=lambda d: abs((d - near).days), default=None)


@dataclass(frozen=True)
class Known:
    """A puzzle number whose date is certain."""

    game: str
    number: int
    date: date

    @property
    def day_zero(self) -> int:
        """Numbers go up by one per day, so this is the same for a game's every puzzle."""
        return self.date.toordinal() - self.number


def read_previews(texts: Iterable[str], near: date) -> list[Known]:
    found = []
    for text in texts:
        for m in _PREVIEW.finditer(text):
            when = with_year(int(m["day"]), m["mon"], near)
            if when:
                found.append(Known(m["game"], int(m["num"].replace(",", "")), when))
    return found


def _find(known: Iterable[Known], post: Post) -> date | None:
    for k in known:
        if game_key(k.game) == post.result.key and k.number == post.result.number:
            return k.date
    return None


def date_posts(
    posts: Iterable[Post],
    messages: Iterable[Message],
    from_recap: Iterable[Known] = (),
    fetch_titles: Callable[[str], list[str]] = lambda url: [],
) -> list[Post]:
    """Fill in each post's puzzle date, dropping posts whose date can't be found.

    `from_recap` holds numbers read from the bot's own previous recap.
    `fetch_titles` returns the title texts of a share page.
    """
    previews: dict[int, list[Known]] = {}
    day_zeros: Mapping[str, Counter[int]] = defaultdict(Counter)
    for message in messages:
        if message.is_bot:
            continue
        previews[message.id] = read_previews(message.preview_texts, posted_at(message.id).date())
        # A preview's title and description repeat each other; count them once.
        for k in set(previews[message.id]):
            day_zeros[game_key(k.game)][k.day_zero] += 1
    recap_day_zeros = {game_key(k.game): k.day_zero for k in from_recap}

    dated = []
    sources: Counter[str] = Counter()
    for post in posts:
        key, number = post.result.key, post.result.number
        if day_zeros[key]:
            day_zero = day_zeros[key].most_common(1)[0][0]
        else:
            day_zero = recap_day_zeros.get(key)
        by_number = _from_ordinal(day_zero + number) if day_zero is not None else None

        when = _find(previews.get(post.message_id, ()), post)
        source = "preview" if when else "known number"
        if when and by_number and when != by_number:
            log.warning(
                "Message %d: the preview date and the puzzle number disagree; using the preview",
                post.message_id,
            )
        when = when or by_number
        if not when:
            source = "share page"
            near = posted_at(post.message_id).date()
            when = _find(read_previews(fetch_titles(post.result.url), near), post)
            if when:
                day_zeros[key][Known(post.result.game, number, when).day_zero] += 1
        if not when:
            log.warning("Message %d: no puzzle date found, so a result was skipped", post.message_id)
            continue
        sources[source] += 1
        dated.append(replace(post, puzzle_date=when))
    if sources:
        log.info("Puzzle dates found by: %s", ", ".join(f"{s} {n}" for s, n in sources.most_common()))
    return dated


def _from_ordinal(ordinal: int) -> date | None:
    try:
        return date.fromordinal(ordinal)
    except (ValueError, OverflowError):  # a made-up puzzle number
        return None


_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_META = re.compile(r"<meta\b[^>]*\bcontent=(\"[^\"]*\"|'[^']*')[^>]*>", re.I)


def share_page_titles(client: httpx.Client, url: str) -> list[str]:
    """The title and preview texts of a share page, or nothing if it can't be read."""
    try:
        response = client.get(url, follow_redirects=True, timeout=10)
    except httpx.HTTPError:
        return []
    if response.status_code != 200:
        return []
    texts = _TITLE.findall(response.text) + [c[1:-1] for c in _META.findall(response.text)]
    return [" ".join(html.unescape(t).split()) for t in texts]
