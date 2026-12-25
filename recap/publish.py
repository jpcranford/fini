"""Post a recap without ever posting any of it twice."""

from collections.abc import Sequence
from datetime import date

from .discord_api import Discord, DiscordError, SendUnclear
from .render import OutgoingMessage
from .streaks import Recap, read_recaps, titles

SEND_TRIES = 3
PAUSE = 5  # seconds to let an uncertain message appear before looking for it


def publish(
    discord: Discord,
    channel_id: int,
    bot_id: int,
    day: date,
    messages: Sequence[OutgoingMessage],
    existing: Recap | None,
    reply_to: int | None,
    after: int,
) -> int:
    """Post the messages that aren't in the channel yet, in order. Returns how many.

    `after` is a message ID older than any post of this recap. Only the first
    message is a reply.
    """
    if existing and not _fits(existing, messages):
        raise DiscordError(
            "part of this day's recap is already posted, but the rest no longer matches it; "
            "delete those messages and run again"
        )

    sent = 0
    for part, message in enumerate(messages, start=1):
        if existing and part in existing.parts:
            continue
        _send_once(discord, channel_id, bot_id, day, part, message, reply_to if part == 1 else None, after)
        sent += 1
    return sent


def _fits(existing: Recap, messages: Sequence[OutgoingMessage]) -> bool:
    return existing.total == len(messages) and all(
        titles(posted.content) == titles(messages[part - 1].content) for part, posted in existing.parts.items()
    )


def _send_once(
    discord: Discord,
    channel_id: int,
    bot_id: int,
    day: date,
    part: int,
    message: OutgoingMessage,
    reply_to: int | None,
    after: int,
) -> None:
    for _ in range(SEND_TRIES):
        try:
            discord.send(channel_id, message.content, message.mention_ids, reply_to)
            return
        except SendUnclear:
            # It may have been posted anyway, so look before trying again.
            discord.sleep(PAUSE)
            posted = read_recaps(discord.messages_after(channel_id, after), bot_id).get(day)
            if posted and part in posted.parts:
                return
    raise DiscordError("Discord did not accept the recap; run it again to post what is missing")
