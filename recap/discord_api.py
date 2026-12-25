"""The few Discord REST calls the recap needs.

Errors never include a URL, an ID or a response body, because they end up in
the Actions log, which is public if the repo is.
"""

import time
from collections.abc import Callable, Sequence

import httpx

from .models import Message

API = "https://discord.com/api/v10/"
PAGE = 100  # the most messages Discord returns at once
READ_RETRIES = 3
MAX_RATE_LIMIT_WAITS = 10
LONGEST_WAIT = 300  # seconds; the whole job is stopped after 10 minutes

_HINTS = {
    401: "the bot token was not accepted",
    403: "the bot can't see this channel or its history; check its permissions",
    404: "the channel was not found; check the channel ID and that the bot is in the server",
}


class DiscordError(Exception):
    """A request failed. The text is safe to log."""

    def __init__(self, text: str, status: int | None = None):
        super().__init__(text)
        self.status = status


class SendUnclear(Exception):
    """A send failed in a way that may still have posted the message."""


class Discord:
    def __init__(
        self,
        token: str,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.sleep = sleep
        self._http = httpx.Client(
            base_url=API,
            transport=transport,
            timeout=20,
            headers={
                "Authorization": f"Bot {token}",
                # Discord asks for this form: the library's address and version.
                "User-Agent": f"DiscordBot (https://www.python-httpx.org, {httpx.__version__})",
            },
        )

    def __enter__(self) -> "Discord":
        return self

    def __exit__(self, *_) -> None:
        self._http.close()

    def _get(self, path: str, **params):
        failures = waits = 0
        while True:
            try:
                response = self._http.get(path, params=params)
            except httpx.TransportError as error:
                status, problem = None, f"could not reach Discord ({type(error).__name__})"
            else:
                status = response.status_code
                if status == 200:
                    return response.json()
                if status == 429:
                    waits += 1
                    self._wait_for_limit(response, waits)
                    continue
                problem = f"Discord answered {status}"
                if status in _HINTS:
                    problem += f": {_HINTS[status]}"
                if status < 500:
                    raise DiscordError(problem, status)

            failures += 1
            if failures > READ_RETRIES:
                raise DiscordError(problem, status) from None
            self.sleep(2 ** (failures - 1))

    def send(
        self, channel_id: int, content: str, mention_ids: Sequence[int] = (), reply_to: int | None = None
    ) -> None:
        """Post one message. Only the users in `mention_ids` can be notified by it."""
        body: dict = {
            "content": content,
            "allowed_mentions": {"parse": [], "users": [str(i) for i in mention_ids], "replied_user": False},
        }
        if reply_to:
            # If the older message has been deleted, post normally instead of failing.
            body["message_reference"] = {"message_id": str(reply_to), "fail_if_not_exists": False}

        waits = 0
        while True:
            try:
                response = self._http.post(f"channels/{channel_id}/messages", json=body)
            except httpx.TransportError:
                raise SendUnclear from None
            status = response.status_code
            if status == 429:  # definitely not posted, so it is safe to send again
                waits += 1
                self._wait_for_limit(response, waits)
            elif status >= 500:
                raise SendUnclear
            elif status >= 400:
                hint = "; check the bot's Send Messages permission" if status == 403 else ""
                raise DiscordError(f"Discord refused the recap with {status}{hint}", status)
            else:
                return

    def _wait_for_limit(self, response: httpx.Response, waits: int) -> None:
        wait = _retry_after(response)
        if waits > MAX_RATE_LIMIT_WAITS or wait > LONGEST_WAIT:
            raise DiscordError("Discord is limiting requests; try again later", 429)
        self.sleep(wait)

    def bot_id(self) -> int:
        return int(self._get("users/@me")["id"])

    def server_of(self, channel_id: int) -> int:
        """The server (guild) a channel belongs to."""
        guild_id = self._get(f"channels/{channel_id}").get("guild_id")
        if not guild_id:
            raise DiscordError("that channel ID is not a server channel")
        return int(guild_id)

    def messages_after(self, channel_id: int, after: int) -> list[Message]:
        """Every message with an ID above `after`, oldest first."""
        found: dict[int, Message] = {}
        while True:
            page = self._get(f"channels/{channel_id}/messages", after=after, limit=PAGE)
            for raw in page:
                message = _message(raw)
                found[message.id] = message
            if len(page) < PAGE:
                return [found[i] for i in sorted(found)]
            after = max(found)

    def nickname(self, guild_id: int, user_id: int) -> str | None:
        """A player's name in the server, or None if they have left it."""
        try:
            member = self._get(f"guilds/{guild_id}/members/{user_id}")
        except DiscordError as error:
            if error.status == 404:
                return None
            raise
        return member.get("nick") or _display_name(member.get("user") or {})


def _retry_after(response: httpx.Response) -> float:
    try:
        return max(0.0, float(response.json()["retry_after"]))
    except (ValueError, KeyError, TypeError):
        pass
    try:
        return max(0.0, float(response.headers["Retry-After"]))
    except (ValueError, KeyError):
        return 5.0


def _display_name(user: dict) -> str:
    return user.get("global_name") or user.get("username") or ""


def _message(raw: dict) -> Message:
    author = raw["author"]
    texts = [embed.get(field) for embed in raw.get("embeds", ()) for field in ("title", "description")]
    return Message(
        id=int(raw["id"]),
        author_id=int(author["id"]),
        content=raw.get("content") or "",
        is_bot=bool(author.get("bot") or raw.get("webhook_id")),
        author_name=_display_name(author),
        preview_texts=tuple(t for t in texts if t),
    )
