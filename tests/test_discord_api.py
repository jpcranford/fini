import httpx
import pytest

from recap.discord_api import Discord, DiscordError

TOKEN = "made.up-token_1"


def discord(handler):
    """A client talking to `handler`, plus the list of waits it asked for."""
    waits = []
    return Discord(TOKEN, transport=httpx.MockTransport(handler), sleep=waits.append), waits


def raw(message_id, content="hi", author=101, **extra):
    user = {"id": str(author), "username": f"user{author}", "global_name": None}
    return {"id": str(message_id), "content": content, "author": user, "embeds": [], **extra}


def script(*responses):
    """Answer each request with the next response; an exception is raised instead."""
    remaining = list(responses)

    def handler(request):
        answer = remaining.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return handler


@pytest.mark.parametrize("total", [0, 1, 99, 100, 101, 250])
def test_paging_gets_every_message_once_oldest_first(total):
    everything = list(range(1000, 1000 + total))
    requests = []

    def handler(request):
        requests.append(request)
        after = int(request.url.params["after"])
        page = [i for i in everything if i > after][: int(request.url.params["limit"])]
        return httpx.Response(200, json=[raw(i) for i in reversed(page)])  # newest first, as Discord does

    d, _ = discord(handler)
    assert [m.id for m in d.messages_after(7, 999)] == everything
    assert requests[0].url.path == "/api/v10/channels/7/messages"
    assert requests[0].headers["Authorization"] == f"Bot {TOKEN}"
    assert requests[0].headers["User-Agent"].startswith("DiscordBot (")
    assert {r.method for r in requests} == {"GET"}


def test_message_fields():
    embed = {"title": "T", "description": "D", "url": "https://gamefinity.io/s/a"}
    d, _ = discord(script(httpx.Response(200, json=[
        raw(4, webhook_id="9"),
        raw(3, author=900) | {"author": {"id": "900", "username": "wordle", "bot": True}},
        raw(2, embeds=[embed, {"title": None}, {}]),
        raw(1) | {"author": {"id": "101", "username": "sam", "global_name": "Sam"}},
    ])))  # fmt: skip
    first, second, third, fourth = d.messages_after(7, 0)
    assert (first.author_id, first.author_name, first.is_bot, first.preview_texts) == (101, "Sam", False, ())
    assert (second.preview_texts, second.author_name) == (("T", "D"), "user101")
    assert third.is_bot and fourth.is_bot


def test_rate_limit_waits_as_told_then_carries_on():
    d, waits = discord(script(
        httpx.Response(429, json={"retry_after": 1.5}),
        httpx.Response(429, headers={"Retry-After": "2"}, text="busy"),
        httpx.Response(429, text="busy"),
        httpx.Response(200, json=[]),
    ))  # fmt: skip
    assert d.messages_after(7, 0) == []
    assert waits == [1.5, 2.0, 5.0]


@pytest.mark.parametrize("retry_after", [0.1, 9999])
def test_rate_limit_does_not_wait_forever(retry_after):
    d, waits = discord(lambda request: httpx.Response(429, json={"retry_after": retry_after}))
    with pytest.raises(DiscordError, match="limiting"):
        d.messages_after(7, 0)
    assert sum(waits) < 300


def test_server_errors_and_dropped_connections_are_retried():
    d, waits = discord(script(
        httpx.Response(503), httpx.ConnectError("x"), httpx.Response(500), httpx.Response(200, json=[]),
    ))  # fmt: skip
    assert d.messages_after(7, 0) == []
    assert waits == [1, 2, 4]


@pytest.mark.parametrize("answer", [httpx.Response(502), httpx.ReadTimeout("secret detail")])
def test_gives_up_after_three_retries(answer):
    calls = []

    def handler(request):
        calls.append(1)
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer.status_code)

    d, _ = discord(handler)
    with pytest.raises(DiscordError) as caught:
        d.messages_after(7, 0)
    assert len(calls) == 4
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize("status, hint", [(401, "token"), (403, "permissions"), (404, "channel ID"), (400, "400")])
def test_other_errors_fail_at_once_without_private_details(status, hint):
    d, waits = discord(lambda request: httpx.Response(status, json={"message": "private body"}))
    with pytest.raises(DiscordError, match=hint) as caught:
        d.messages_after(123456789, 0)
    assert waits == []
    assert "private" not in str(caught.value) and "123456789" not in str(caught.value)


def test_nickname_order():
    user = {"username": "sam", "global_name": "Sam"}
    d, _ = discord(script(
        httpx.Response(200, json={"nick": "Sammy", "user": user}),
        httpx.Response(200, json={"nick": None, "user": user}),
        httpx.Response(200, json={"user": {"username": "sam", "global_name": None}}),
        httpx.Response(404),
    ))  # fmt: skip
    assert [d.nickname(5, 101) for _ in range(4)] == ["Sammy", "Sam", "sam", None]


def test_nickname_other_errors_are_not_hidden():
    d, _ = discord(lambda request: httpx.Response(403))
    with pytest.raises(DiscordError):
        d.nickname(5, 101)


def test_server_of():
    d, _ = discord(script(httpx.Response(200, json={"guild_id": "55"}), httpx.Response(200, json={"type": 1})))
    assert d.server_of(7) == 55
    with pytest.raises(DiscordError, match="not a server channel"):
        d.server_of(7)
