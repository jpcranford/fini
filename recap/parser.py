"""Turn message text into results. See section 2 of the plan for the formats."""

import logging
import re
from collections.abc import Iterable

from .models import Message, Post, Result

log = logging.getLogger(__name__)

SHARE_LINK = re.compile(r"https?://(?:www\.)?gamefinity\.io/s/([A-Za-z0-9]+)", re.I)

_URL = r"<?https?://(?:www\.)?gamefinity\.io/s/(?P<id%d>[A-Za-z0-9]+)[^\s>]*>?"

# Emoji only. Leaving out ASCII stops "Nice one!" from being read as an icon.
# Keycap emoji such as 1️⃣ start with an ASCII character, so they are listed first.
_ICON = r"(?:[0-9#*]\ufe0f?\u20e3|[^\w\s\x00-\x7f]){1,20}"

# Letters, digits and ordinary punctuation, but no emoji and no web address.
# Otherwise, after "lol 😂", the 😂 would be taken as the icon and everything up
# to the "#" as the name, including the real icon or the link.
_NAME = r"\w(?:(?!://)[\w \t!\"$-~\u0300-\u036f\u2010-\u2027]){0,79}?"

_HEADING = _ICON + r"\s+\w[^\n#]*#\d"

# The link can be in three places:
#   A. after the score:             243 https://gamefinity.io/s/...
#   B. before the icon:             https://gamefinity.io/s/... 🚀 Uncommet #73
#   C. on its own line, below the score (or, just in case, above the icon)
_RESULT = re.compile(
    r"(?:" + _URL % 1 + r"(?:(?P<b>[ \t]+)|[ \t]*\n\s*))?"
    r"(?P<icon>" + _ICON + r")\s+(?P<game>" + _NAME + r")[ \t]+#(?P<num>\d[\d,]{0,8})(?!\d)[^\n]*\n"
    # Emoji row(s): any line that is not the score and not another game's heading.
    r"(?P<row>(?:(?![\d,]+(?:\s|$))(?![^\n]*#\d)[^\n]*\n){0,8})"
    r"(?P<score>\d[\d,]{0,14})"
    # A link that another game's heading follows may be that game's layout B link.
    # It is, if this result already has one or if the link starts a new line.
    r"(?:[ \t]+" + _URL % 2 + r"(?(id1)(?![ \t]+" + _HEADING + r"))"
    r"|(?(b)(?!))[ \t]*\n\s*" + _URL % 3 + r"(?![ \t]+" + _HEADING + r"))?"
    r"(?=\s|$)",
    re.I,
)


def _number(text: str) -> int:
    return int(text.replace(",", ""))


def parse(text: str) -> list[Result]:
    """Every result in a message, in the order written."""
    text = text.replace("\r\n", "\n")
    results = []
    for m in _RESULT.finditer(text):
        share_id = m["id2"] or m["id3"] or m["id1"]
        if not share_id:
            continue
        results.append(
            Result(
                icon=m["icon"],
                game=" ".join(m["game"].split()),
                number=_number(m["num"]),
                row="\n".join(line.strip() for line in m["row"].split("\n") if line.strip()),
                score=_number(m["score"]),
                url=f"https://gamefinity.io/s/{share_id}",
            )
        )
    return results


def has_unused_link(text: str, results: list[Result]) -> bool:
    """True if the message has a share link that no result uses.

    That is normal for a bare link, but it is also the first sign that
    Gamefinity changed its share format, so the caller logs it.
    """
    used = {r.url.rsplit("/", 1)[1] for r in results}
    return any(share_id not in used for share_id in SHARE_LINK.findall(text))


def posts_from(messages: Iterable[Message]) -> list[Post]:
    """Every result posted by a person, earliest first. Bots are ignored."""
    posts = []
    for message in sorted(messages, key=lambda m: m.id):
        if message.is_bot:
            continue
        results = parse(message.content)
        if has_unused_link(message.content, results):
            log.warning("Message %d has a Gamefinity link with no readable result", message.id)
        posts += [Post(r, message.id, message.author_id, i) for i, r in enumerate(results)]
    return posts
