"""Run the recap: python -m recap

Settings come from environment variables:
  DISCORD_BOT_TOKEN, DISCORD_CHANNEL_ID   required
  MODE                "dry-run" (default) posts nothing; "post" posts the recap
  RECAP_DATE          the puzzle date, YYYY-MM-DD; blank means the latest finished day
  SHOW_RECAP_IN_LOG   "true" makes a dry run print the full recap, not just counts
"""

import logging
import os
import re
import sys
import traceback
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from .discord_api import Discord, DiscordError
from .models import Message, Post
from .parser import posts_from
from .publish import publish
from .puzzle_date import date_posts, share_page_titles
from .ranking import GameRanking, posts_for_day, rank_games
from .render import UnplayedGame, render
from .streaks import DAYS_BACK, has_day_before, next_day, read_recaps, streaks_before, unplayed
from .window import Window, latest_window, snowflake

log = logging.getLogger("recap")
# At INFO, httpx logs every URL it requests, and those contain user IDs.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)


class ConfigError(Exception):
    """A setting is missing or wrong. The text never repeats the value."""


@dataclass(frozen=True)
class Config:
    token: str
    channel_id: int
    window: Window
    is_yesterday: bool  # False when an older day was asked for
    post: bool
    show_recap: bool


def may_show_details(env: Mapping[str, str]) -> bool:
    """True only where nobody else can read the log."""
    return env.get("SHOW_RECAP_IN_LOG", "").strip().lower() == "true"


def read_config(env: Mapping[str, str], now: datetime) -> Config:
    token = env.get("DISCORD_BOT_TOKEN", "").strip()
    if not token:
        raise ConfigError("DISCORD_BOT_TOKEN is not set")
    if not re.fullmatch(r"[A-Za-z0-9._\-]+", token):
        raise ConfigError("DISCORD_BOT_TOKEN has characters a bot token never has; copy it again")

    channel = env.get("DISCORD_CHANNEL_ID", "").strip()
    if not re.fullmatch(r"[0-9]{15,20}", channel):
        raise ConfigError("DISCORD_CHANNEL_ID is missing or is not a channel ID (a long number)")

    mode = env.get("MODE", "").strip() or "dry-run"
    if mode not in ("dry-run", "post"):
        raise ConfigError("MODE must be dry-run or post")

    window = latest = latest_window(now)
    chosen = env.get("RECAP_DATE", "").strip()
    if chosen:
        try:
            day = date.fromisoformat(chosen)
        except ValueError:
            raise ConfigError("RECAP_DATE must look like 2026-12-24") from None
        if day > window.day:
            raise ConfigError("RECAP_DATE is not finished yet; a day closes at 6 AM Eastern the next day")
        window = Window(day)

    return Config(
        token=token,
        channel_id=int(channel),
        window=window,
        is_yesterday=window == latest,
        post=mode == "post",
        show_recap=may_show_details(env),
    )


def player_names(discord: Discord, guild_id: int, games: list[GameRanking], messages: list[Message]) -> dict[int, str]:
    """Each player's nickname, or the name on their message if they have left."""
    from_messages = {m.author_id: m.author_name for m in messages}
    players = {e.post.author_id for g in games for e in g.entries}
    return {p: discord.nickname(guild_id, p) or from_messages.get(p, "") for p in sorted(players)}


def run(config: Config, discord: Discord, fetch_titles: Callable[[str], list[str]]) -> None:
    window, channel = config.window, config.channel_id
    guild_id, bot_id = discord.server_of(channel), discord.bot_id()

    fetched = discord.messages_after(channel, snowflake(window.start) - 1)
    recaps = read_recaps(fetched, bot_id)
    already = recaps.get(window.day)
    if config.post and already and already.complete:
        print(f"The recap for {window.day:%a %d %b %Y} is already posted. Nothing to do.")
        return
    if not has_day_before(window.day, recaps):
        log.info("No complete recap for the day before, so streaks come from the past week's messages")
        oldest = Window(window.day - timedelta(days=DAYS_BACK))
        fetched = discord.messages_after(channel, snowflake(oldest.start) - 1)
        recaps = read_recaps(fetched, bot_id)

    messages = [m for m in fetched if m.id < snowflake(window.end)]
    found = posts_from(messages)
    known = [k for day in sorted(recaps) for k in recaps[day].numbers()]
    dated = date_posts(found, messages, known, fetch_titles)

    games = rank_games(posts_for_day(dated, window))
    before = streaks_before(window.day, recaps, lambda day: rank_games(posts_for_day(dated, Window(day))))
    streaks = {key: s.days for key, s in next_day(before, games).items()}
    missed = unplayed(before, games)
    print_counts(window, messages, found, dated, games, streaks, missed)

    if not games and not missed:
        print("Nothing to post: no results, and none the day before either.")
        return

    earlier = max((day for day in recaps if day < window.day), default=None)
    if not config.post:
        print("\nDry run: nothing was posted.")
        if already:
            effect = "do nothing" if already.complete else "add only the missing messages"
            print(f"This day's recap is already in the channel, so posting would {effect}.")
        print(f"It would reply to the recap for {earlier:%a %d %b}." if earlier else "No earlier recap to reply to.")
        if not config.show_recap:
            return

    names = player_names(discord, guild_id, games, messages)
    recap = render(window.day, games, streaks, names, missed, config.is_yesterday)
    if config.post:
        reply_to = recaps[earlier].first_id if earlier else None
        after = snowflake(window.end) - 1
        sent = publish(discord, channel, bot_id, window.day, recap, already, reply_to, after)
        print(f"Posted {sent} message(s).")
        return
    for part in recap:
        print("\n" + "-" * 60)
        # Discord shows a mention as @Name; do the same so it can be read here.
        print(re.sub(r"<@(\d+)>", lambda m: "@" + names.get(int(m[1]), "?"), part.content))


def print_counts(
    window: Window,
    messages: list[Message],
    found: list[Post],
    dated: list[Post],
    games: list[GameRanking],
    streaks: Mapping[str, int],
    missed: list[UnplayedGame],
) -> None:
    """Numbers only: this is the part that is safe in a public log."""
    from_people = [m for m in messages if window.contains(m.id) and not m.is_bot]
    if from_people and not any(m.content for m in from_people):
        log.warning("Every message came back without text. Is Message Content Intent turned on for the bot?")
    in_window = [p for p in found if window.contains(p.message_id)]
    with_date = [p for p in dated if window.contains(p.message_id)]
    this_day = posts_for_day(dated, window)

    print(f"Recap day: {window.day:%a %d %b %Y}")
    print(f"Messages from people: {len(from_people)}")
    print(f"Results found: {len(in_window)}")
    print(f"  for this day's puzzles: {len(this_day)}")
    print(f"  for another day's puzzle: {len(with_date) - len(this_day)}")
    print(f"  skipped, no date found: {len(in_window) - len(with_date)}")
    for game in games:
        print(f"{game.game} #{game.number}: {len(game.entries)} player(s), streak {streaks[game.key]}")
    for game in missed:
        print(f"{game.game}: not played")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s", stream=sys.stdout)
    try:
        config = read_config(os.environ, datetime.now(timezone.utc))
        # A separate client, so the bot token is never sent to Gamefinity.
        with Discord(config.token) as discord, httpx.Client(headers={"User-Agent": "gamefinity-recap"}) as web:
            run(config, discord, lambda url: share_page_titles(web, url))
    except (ConfigError, DiscordError) as error:
        log.error("%s", error)
        return 1
    except Exception as error:  # a bug, or an answer nobody expected
        if may_show_details(os.environ):
            raise
        # The error's own text can quote a name or a message, so say only where it was.
        steps = traceback.extract_tb(error.__traceback__)
        where = " > ".join(f"{Path(s.filename).name}:{s.lineno}" for s in steps)
        log.error("Unexpected %s at %s", type(error).__name__, where)
        log.error("Run Fini on your own computer with SHOW_RECAP_IN_LOG=true to see the details")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
