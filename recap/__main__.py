"""Run the recap: python -m recap

Settings come from environment variables:
  DISCORD_BOT_TOKEN, DISCORD_CHANNEL_ID   required
  MODE                dry-run (default), which posts nothing
  RECAP_DATE          the puzzle date, YYYY-MM-DD; blank means the latest finished day
  SHOW_RECAP_IN_LOG   "true" prints the full recap; otherwise only counts are printed
"""

import logging
import os
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone

import httpx

from .discord_api import Discord, DiscordError
from .models import Message
from .parser import posts_from
from .puzzle_date import date_posts, share_page_titles
from .ranking import GameRanking, posts_for_day, rank_games
from .render import render
from .window import Window, latest_window, snowflake

log = logging.getLogger("recap")


class ConfigError(Exception):
    """A setting is missing or wrong. The text never repeats the value."""


@dataclass(frozen=True)
class Config:
    token: str
    channel_id: int
    window: Window
    show_recap: bool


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
    if mode == "post":
        raise ConfigError("posting is not built yet; use dry-run")
    if mode != "dry-run":
        raise ConfigError("MODE must be dry-run or post")

    window = latest_window(now)
    chosen = env.get("RECAP_DATE", "").strip()
    if chosen:
        try:
            day = date.fromisoformat(chosen)
        except ValueError:
            raise ConfigError("RECAP_DATE must look like 2026-12-24") from None
        if day > window.day:
            raise ConfigError("RECAP_DATE is not finished yet; a day closes at 6 AM Eastern the next day")
        window = Window(day)

    return Config(token, int(channel), window, env.get("SHOW_RECAP_IN_LOG", "").strip().lower() == "true")


def player_names(discord: Discord, guild_id: int, games: list[GameRanking], messages: list[Message]) -> dict[int, str]:
    """Each player's nickname, or the name on their message if they have left."""
    from_messages = {m.author_id: m.author_name for m in messages}
    players = {e.post.author_id for g in games for e in g.entries}
    return {p: discord.nickname(guild_id, p) or from_messages.get(p, "") for p in sorted(players)}


def run(config: Config, discord: Discord, fetch_titles: Callable[[str], list[str]]) -> None:
    window = config.window
    guild_id = discord.server_of(config.channel_id)
    fetched = discord.messages_after(config.channel_id, snowflake(window.start) - 1)
    messages = [m for m in fetched if window.contains(m.id)]
    from_people = [m for m in messages if not m.is_bot]
    if from_people and not any(m.content for m in from_people):
        log.warning("Every message came back without text. Is Message Content Intent turned on for the bot?")

    found = posts_from(messages)
    dated = date_posts(found, messages, fetch_titles=fetch_titles)
    counted = posts_for_day(dated, window)
    games = rank_games(counted)

    print(f"Recap day: {window.day:%a %d %b %Y}")
    print(f"Messages from people: {len(from_people)}")
    print(f"Results found: {len(found)}")
    print(f"  for this day's puzzles: {len(counted)}")
    print(f"  for another day's puzzle: {len(dated) - len(counted)}")
    print(f"  skipped, no date found: {len(found) - len(dated)}")
    for game in games:
        print(f"{game.game} #{game.number}: {len(game.entries)} player(s)")

    if not games:
        print("No results for this day.")
        return
    if not config.show_recap:
        return

    names = player_names(discord, guild_id, games, messages)
    streaks = {g.entries[0].post.result.key: 1 for g in games}
    print("\nPreview only, nothing was posted. Streaks are not built yet, so every game shows 1.")
    for part in render(window.day, games, streaks, names):
        print("\n" + "-" * 60)
        # Discord shows a mention as @Name; do the same so it can be read here.
        print(re.sub(r"<@(\d+)>", lambda m: "@" + names.get(int(m[1]), "?"), part.content))


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s", stream=sys.stdout)
    # At INFO, httpx logs every URL it requests, and those contain user IDs.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)

    try:
        config = read_config(os.environ, datetime.now(timezone.utc))
        # A separate client, so the bot token is never sent to Gamefinity.
        with Discord(config.token) as discord, httpx.Client(headers={"User-Agent": "gamefinity-recap"}) as web:
            run(config, discord, lambda url: share_page_titles(web, url))
    except (ConfigError, DiscordError) as error:
        log.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
