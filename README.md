# Fini

Fini is a small Discord bot that posts a daily recap of your group's [Gamefinity](https://gamefinity.io) results. Every morning it reads one channel, ranks everyone who shared a result for yesterday's puzzles, and posts the standings in the same channel.

```
Gamefinity Stats for Thurs Dec 24
Here are yesterday's games:

🚀  Uncommet #73
🔥 5-day group streak · Play
🥇 🟩🟨🟩🟨🟥🟩🟩🟨 412 @Alex
🥈 🟥🟨🟨🟨🟥🟥🟥🟨 243 @Sam

🎨  Dejahue
No one played this yesterday.
```

It runs on GitHub Actions. There is no server to look after and nothing is stored: streaks are read back from Fini's own earlier recaps.

Fini is a fan project. It is not connected with Gamefinity or Discord.

## What counts

- A recap covers one Gamefinity day. Puzzles change at midnight New York time.
- Results count if they were posted from midnight that day until 6:00 AM Eastern the next morning, and are for that day's puzzle. Older and newer puzzles are left out.
- A player's first post for each game counts. Later ones are ignored.
- Higher scores win. Tied players share a place, and the Play link goes to whoever posted first.
- A group streak is the number of days in a row that at least one person played that game.
- New games work without any changes.

## Set up your own

You need a Discord server you manage and a GitHub account.

### 1. Create the bot

In the [Discord Developer Portal](https://discord.com/developers/applications):

1. Choose **New Application** and give it a name.
2. On **Installation**, set **Install Link** to **None**.
3. On **Bot**, turn off **Public Bot**, turn on **Message Content Intent**, and save.
4. On **Bot**, choose **Reset Token** and copy the token somewhere safe. Never put it in code, a commit or a chat.
5. On **OAuth2**, use the URL generator: tick `bot`, then **View Channels**, **Send Messages** and **Read Message History**. Open the link and add the bot to your server.

If the channel is private, add the bot to it. Then turn on **Developer Mode** in Discord's settings, right-click the channel and choose **Copy Channel ID**.

### 2. Set up GitHub

1. On this repository's page, choose **Use this template > Create a new repository**, and make your copy **private**. That keeps your logs private and avoids GitHub's 60-day pause on schedules in public repositories. A fork works too, but a fork of a public repository can't be made private.
2. Under **Settings > Secrets and variables > Actions**, add two repository secrets: `DISCORD_BOT_TOKEN` and `DISCORD_CHANNEL_ID`. Do this soon after making your copy: Fini starts trying every hour, and each try fails until both are there.
3. Only if you forked: open the **Actions** tab and turn workflows on. Scheduled workflows in a fork start out disabled, so enable **Gamefinity recap** too.

### 3. Try it

1. In the **Actions** tab, choose **Gamefinity recap > Run workflow** and leave the mode on `dry-run`. It posts nothing and logs how many results it found for each game.
2. Run it again with the mode set to `post`.

After that it runs by itself. Fini starts every hour, and the first start after 6:00 AM Eastern posts the recap. The others see it's already there and stop.

The hourly starts are there because GitHub can run scheduled workflows many hours late. A late start doesn't change which posts count.

## Running it by hand

**Run workflow** takes two settings:

| Setting | Meaning |
|---|---|
| mode | `dry-run` posts nothing; `post` posts the recap |
| date | The puzzle date, such as `2026-12-24`. Leave it blank for the latest finished day |

Posting the same day twice is safe: Fini sees the recap is already there and stops. If only part of a long recap was posted, it adds the missing messages.

To see the full recap without posting it, run Fini on your own computer with Python 3.13:

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
export DISCORD_BOT_TOKEN=... DISCORD_CHANNEL_ID=...
SHOW_RECAP_IN_LOG=true .venv/bin/python -m recap
```

## Good to know

- **A deleted recap comes back.** If you delete the latest one, Fini posts it again at its next start. To stop that, turn off **Gamefinity recap** in the **Actions** tab.
- **Deleting older recaps is fine.** Fini works streaks out again from the past week of posts. It can recover up to 7 missed days in a row; after that, streaks restart from what the last week shows.
- **Don't change the wording of the headings** in `recap/render.py` without changing the matching patterns in `recap/streaks.py`. Fini reads its own recaps to know the streaks.
- **Public repositories go quiet.** GitHub turns off scheduled workflows in a public repository after 60 days without activity. Push any small commit, or turn the workflow back on in the **Actions** tab.
- **Logs are safe to be public.** In a public repository they hold counts, game names and Discord message IDs, never message text, player names or user IDs. A private repository also logs the full recap on dry runs, so delete old workflow runs before making one public.

- **No recap this morning?** Look in the **Actions** tab. If no run has started, run it by hand with the mode set to `post`, and push any small commit, which makes GitHub reload the schedule.
- **Private copies use some of your free minutes.** GitHub counts each run as at least a minute, so hourly starts use about 750 of the 2,000 minutes a month that free accounts get for private repositories. Public repositories aren't charged.

### Messages in the log

| Message | What it means |
|---|---|
| has a Gamefinity link with no readable result | Usually someone shared a bare link. If it was a real result, Gamefinity may have changed its format |
| no puzzle date found, so a result was skipped | Neither the link preview nor the share page gave a date |
| Every message came back without text | Message Content Intent is off for the bot |
| Unexpected ... at ... | A bug. The details are left out because they could include names; run Fini on your own computer to see them |

To find a message from its ID, open `https://discord.com/channels/SERVER_ID/CHANNEL_ID/MESSAGE_ID`.

## Development

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

The tests use a pretend Discord, so they need no token and post nothing.

| File | Job |
|---|---|
| `recap/window.py` | Which day a recap covers, and which messages count |
| `recap/parser.py` | Message text to results |
| `recap/puzzle_date.py` | The date of each result's puzzle |
| `recap/ranking.py` | First posts, ranks and ties |
| `recap/streaks.py` | Reading past recaps, streaks and recovery |
| `recap/render.py` | The recap text |
| `recap/publish.py` | Posting without duplicates |
| `recap/discord_api.py` | Talking to Discord |

## License

[GNU General Public License v3.0](LICENSE)
