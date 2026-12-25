"""A pretend Discord that remembers its channel, so runs can follow one another."""

import json
from datetime import date, timedelta

import httpx
from helpers import ALEX, SAM, et, preview, share

from recap import __main__ as app
from recap.discord_api import Discord
from recap.window import snowflake

CHANNEL = 111111111111111111
BOT = 777
ENV = {"DISCORD_BOT_TOKEN": "made.up-token_1", "DISCORD_CHANNEL_ID": str(CHANNEL)}
NICKNAMES = {ALEX: "Al_ex", SAM: "Sammy"}  # anyone else has left the server


class FakeDiscord:
    def __init__(self):
        self.messages: list[dict] = []
        self.now = et("2026-12-25 06:04")
        self.posts: list[dict] = []  # the body of every accepted send
        self.trouble: list[str] = []  # what goes wrong with the next sends
        self.paths: list[str] = []

    def say(self, when, content, author=ALEX, previews=(), bot=False):
        self.messages.append({
            "id": str(self._new_id(snowflake(et(when)))),
            "content": content,
            "author": {"id": str(author), "username": f"user{author}", "bot": bot},
            "embeds": [{"title": p, "description": None} for p in previews],
        })  # fmt: skip
        self.messages.sort(key=lambda m: int(m["id"]))

    def play(self, day: date, game="Uncommet", number=None, author=ALEX, score="243", time="12:00", **kw):
        """Someone shares that day's puzzle at that time of day."""
        number = number or (day - date(2026, 12, 24)).days + 73
        label = f"{day:%a} {day.day} {day:%b}"
        self.say(f"{day} {time}", share(game, number, score, f"x{number}", **kw), author,
                 [preview(game, number, label)])  # fmt: skip

    def _new_id(self, wanted: int) -> int:
        """No two messages share an ID, even when sent in the same millisecond."""
        taken = {int(m["id"]) for m in self.messages}
        return next(i for i in range(wanted, 2**63) if i not in taken)

    @property
    def recaps(self) -> list[str]:
        return [m["content"] for m in self.messages if m["author"]["id"] == str(BOT)]

    def delete_recap(self, containing: str):
        before = len(self.messages)
        self.messages = [m for m in self.messages
                         if not (m["author"]["id"] == str(BOT) and containing in m["content"])]  # fmt: skip
        assert len(self.messages) == before - 1, "expected to delete exactly one message"

    def client(self) -> Discord:
        return Discord("t", transport=httpx.MockTransport(self._answer), sleep=lambda s: None)

    def run(self, now: str, **env):
        self.now = et(now)
        app.run(app.read_config(ENV | env, self.now), self.client(), lambda url: [])

    def post(self, now: str, **env) -> list[str]:
        """Run in post mode; returns the messages it added."""
        before = {m["id"] for m in self.messages}
        self.run(now, MODE="post", **env)
        return [m["content"] for m in self.messages if m["id"] not in before]

    def post_morning_after(self, day: date) -> list[str]:
        return self.post(f"{day + timedelta(days=1)} 06:04")

    def _answer(self, request):
        path = request.url.path.removeprefix("/api/v10/")
        self.paths.append(f"{request.method} {path}")
        if request.method == "POST":
            assert path == f"channels/{CHANNEL}/messages"
            return self._send(json.loads(request.content))
        if path == "users/@me":
            return httpx.Response(200, json={"id": str(BOT)})
        if path == f"channels/{CHANNEL}":
            return httpx.Response(200, json={"guild_id": "55"})
        if path == f"channels/{CHANNEL}/messages":
            after = int(request.url.params["after"])
            page = [m for m in self.messages if int(m["id"]) > after][:100]
            return httpx.Response(200, json=page[::-1])
        player = int(path.removeprefix("guilds/55/members/"))
        if player in NICKNAMES:
            return httpx.Response(200, json={"nick": NICKNAMES[player]})
        return httpx.Response(404)

    def _send(self, body):
        trouble = self.trouble.pop(0) if self.trouble else ""
        if trouble == "limited":
            return httpx.Response(429, json={"retry_after": 1})
        if trouble == "forbidden":
            return httpx.Response(403)
        if trouble != "lost":
            self.messages.append({
                "id": str(self._new_id(snowflake(self.now))), "content": body["content"],
                "author": {"id": str(BOT), "username": "Fini", "bot": True}, "embeds": [],
            })  # fmt: skip
            self.messages.sort(key=lambda m: int(m["id"]))
            self.posts.append(body)
        if trouble == "dropped":
            raise httpx.ReadTimeout("no answer")
        return httpx.Response(500 if trouble else 200, json={})
