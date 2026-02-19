import asyncio
import os
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, Optional

import discord
from discord import app_commands
from yt_dlp import YoutubeDL

YTDL_FORMAT_OPTIONS = {
    "format": "bestaudio/best",
    "noplaylist": True,
    "quiet": True,
    "default_search": "ytsearch",
    "source_address": "0.0.0.0",
}

FFMPEG_OPTIONS = {
    "before_options": "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
    "options": "-vn",
}

ytdl = YoutubeDL(YTDL_FORMAT_OPTIONS)


@dataclass
class Track:
    title: str
    stream_url: str
    webpage_url: str
    requester: str


class MusicQueue:
    def __init__(self) -> None:
        self.tracks: Deque[Track] = deque()
        self.now_playing: Optional[Track] = None

    def add(self, track: Track) -> None:
        self.tracks.append(track)

    def pop_next(self) -> Optional[Track]:
        if not self.tracks:
            return None
        self.now_playing = self.tracks.popleft()
        return self.now_playing

    def clear(self) -> None:
        self.tracks.clear()
        self.now_playing = None


intents = discord.Intents.default()
bot = discord.Client(intents=intents)
tree = app_commands.CommandTree(bot)
queues: Dict[int, MusicQueue] = {}
synced = False


def guild_queue(guild_id: int) -> MusicQueue:
    if guild_id not in queues:
        queues[guild_id] = MusicQueue()
    return queues[guild_id]


async def extract_track(query: str, requester: str) -> Track:
    loop = asyncio.get_running_loop()

    def _extract() -> dict:
        return ytdl.extract_info(query, download=False)

    data = await loop.run_in_executor(None, _extract)
    if "entries" in data:
        data = data["entries"][0]

    return Track(
        title=data.get("title", "Unknown title"),
        stream_url=data["url"],
        webpage_url=data.get("webpage_url", query),
        requester=requester,
    )


async def play_next(guild: discord.Guild, channel_id: Optional[int]) -> None:
    queue = guild_queue(guild.id)
    voice_client = guild.voice_client
    if not voice_client:
        return

    next_track = queue.pop_next()
    text_channel = bot.get_channel(channel_id) if channel_id else None

    if not next_track:
        queue.now_playing = None
        if isinstance(text_channel, discord.abc.Messageable):
            await text_channel.send("Queue is finished. Disconnecting.")
        await voice_client.disconnect()
        return

    source = discord.FFmpegPCMAudio(next_track.stream_url, **FFMPEG_OPTIONS)

    def _after_playback(error: Optional[Exception]) -> None:
        if error:
            print(f"Playback error: {error}")
        asyncio.run_coroutine_threadsafe(play_next(guild, channel_id), bot.loop)

    voice_client.play(source, after=_after_playback)
    if isinstance(text_channel, discord.abc.Messageable):
        await text_channel.send(
            f"▶️ Now playing: **{next_track.title}** (requested by {next_track.requester})"
        )


@bot.event
async def on_ready() -> None:
    global synced
    if not synced:
        await tree.sync()
        synced = True
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")


@tree.command(name="join", description="Join your current voice channel")
async def join(interaction: discord.Interaction) -> None:
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
        return

    if not interaction.user.voice or not interaction.user.voice.channel:
        await interaction.response.send_message("Join a voice channel first.", ephemeral=True)
        return

    channel = interaction.user.voice.channel
    if interaction.guild.voice_client:
        await interaction.guild.voice_client.move_to(channel)
    else:
        await channel.connect()

    await interaction.response.send_message(f"Connected to **{channel.name}**.")


@tree.command(name="play", description="Play a track from a URL or search query")
@app_commands.describe(query="Track URL or search term")
async def play(interaction: discord.Interaction, query: str) -> None:
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
        return

    if not interaction.user.voice or not interaction.user.voice.channel:
        await interaction.response.send_message("Join a voice channel first.", ephemeral=True)
        return

    await interaction.response.defer()

    if not interaction.guild.voice_client:
        await interaction.user.voice.channel.connect()

    try:
        track = await extract_track(query, requester=interaction.user.display_name)
    except Exception as exc:  # noqa: BLE001
        await interaction.followup.send(f"Could not load track: `{exc}`")
        return

    queue = guild_queue(interaction.guild.id)
    queue.add(track)
    await interaction.followup.send(f"➕ Queued: **{track.title}**")

    voice_client = interaction.guild.voice_client
    if voice_client and not voice_client.is_playing() and not voice_client.is_paused():
        await play_next(interaction.guild, interaction.channel_id)


@tree.command(name="skip", description="Skip the current track")
async def skip(interaction: discord.Interaction) -> None:
    if not interaction.guild or not interaction.guild.voice_client:
        await interaction.response.send_message("Nothing is playing right now.", ephemeral=True)
        return

    voice_client = interaction.guild.voice_client
    if not voice_client.is_playing():
        await interaction.response.send_message("Nothing is playing right now.", ephemeral=True)
        return

    voice_client.stop()
    await interaction.response.send_message("⏭️ Skipped.")


@tree.command(name="queue", description="Show the current queue")
async def queue_cmd(interaction: discord.Interaction) -> None:
    if not interaction.guild:
        await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
        return

    queue = guild_queue(interaction.guild.id)
    lines = []

    if queue.now_playing:
        lines.append(f"**Now:** {queue.now_playing.title}")

    if queue.tracks:
        for i, track in enumerate(queue.tracks, start=1):
            lines.append(f"{i}. {track.title}")
    else:
        lines.append("Queue is empty.")

    await interaction.response.send_message("\n".join(lines))


@tree.command(name="stop", description="Stop playback, clear queue, and disconnect")
async def stop(interaction: discord.Interaction) -> None:
    if not interaction.guild:
        await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
        return

    queue = guild_queue(interaction.guild.id)
    queue.clear()

    voice_client = interaction.guild.voice_client
    if voice_client:
        if voice_client.is_playing():
            voice_client.stop()
        await voice_client.disconnect()

    await interaction.response.send_message("⏹️ Stopped and disconnected.")


if __name__ == "__main__":
    token = os.getenv("DISCORD_BOT_TOKEN")
    if not token:
        raise RuntimeError("Set DISCORD_BOT_TOKEN in your environment.")

    bot.run(token)
