# Modiltix Music Bot

A starter Discord music bot with basic queue support via slash commands.

## Features

- `/join` join your current voice channel
- `/play <url or search>` queue and play music
- `/skip` skip current track
- `/queue` show now playing + queued tracks
- `/stop` clear queue and disconnect

## Setup

1. Install Python 3.11+ and FFmpeg.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Set your bot token:
   ```bash
   cp .env.example .env
   export DISCORD_BOT_TOKEN="<your token>"
   ```
4. In the Discord Developer Portal, enable the **Server Members Intent** if needed by your server setup.
5. Invite the bot with `applications.commands` and `bot` scopes.
6. Run:
   ```bash
   python bot.py
   ```

## Notes

- Keep your token in environment variables; do not hardcode it.
- The bot uses `yt-dlp` to resolve URLs and search queries.
- Slash commands are synced on startup and may take a minute to appear globally.
