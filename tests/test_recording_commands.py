from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot.commands.recording import _require_operator


@pytest.mark.asyncio
async def test_recording_review_requires_bot_owner_even_for_guild_admin(monkeypatch):
    monkeypatch.setattr(
        "bot.commands.recording.require_guild_admin",
        AsyncMock(return_value=True),
    )
    ctx = SimpleNamespace(author=object(), respond=AsyncMock())
    bot = SimpleNamespace(is_owner=AsyncMock(return_value=False))

    allowed = await _require_operator(ctx, bot)

    assert allowed is False
    ctx.respond.assert_awaited_once()


@pytest.mark.asyncio
async def test_recording_review_accepts_guild_admin_who_is_bot_owner(monkeypatch):
    monkeypatch.setattr(
        "bot.commands.recording.require_guild_admin",
        AsyncMock(return_value=True),
    )
    ctx = SimpleNamespace(author=object(), respond=AsyncMock())
    bot = SimpleNamespace(is_owner=AsyncMock(return_value=True))

    allowed = await _require_operator(ctx, bot)

    assert allowed is True
    ctx.respond.assert_not_awaited()


def register_commands():
    import discord

    from bot.commands import minutes, recording, voice_cmd

    bot = discord.Bot(intents=discord.Intents.none())
    group = recording.register(bot)
    voice_cmd.register(bot, group)
    minutes.register(bot, group)
    return bot, group


@pytest.mark.asyncio
async def test_discord_recording_commands_have_one_group():
    bot, group = register_commands()
    assert sorted(x.name for x in bot.pending_application_commands) == ["join", "leave", "recording"]
    options = group.to_dict()["options"]
    assert sorted(x["name"] for x in options) == [
        "drive",
        "file",
        "job",
        "list",
        "minutes",
        "resume",
        "review",
        "status",
    ]
    assert next(x for x in options if x["name"] == "file")["options"][0]["type"] == 11


@pytest.mark.asyncio
async def test_recording_list_is_local_recent_and_hides_deleted_audio(monkeypatch):
    bot, group = register_commands()
    monkeypatch.setattr("bot.commands.recording.require_guild_admin", AsyncMock(return_value=True))

    def item(name, guild, size):
        return SimpleNamespace(
            session_id=name,
            source_guild_id=guild,
            raw_bytes=size,
            started_at=name,
            raw_integrity_valid=True,
            raw_manifest_verified=True,
            capture_integrity_failed=False,
            estimated_seconds=1,
            channel_name="meeting",
        )

    monkeypatch.setattr(
        "bot.commands.recording.list_recording_artifacts",
        lambda: [item("a-old", 1, 5), item("b-new", 1, 4), item("hidden", 2, 8), item("deleted", 1, 0)],
    )
    ctx = SimpleNamespace(guild_id=1, defer=AsyncMock(), followup=SimpleNamespace(send=AsyncMock()))
    await next(c for c in group.subcommands if c.name == "list").callback(ctx)
    text = ctx.followup.send.await_args.args[0]
    assert text.index("b-new") < text.index("a-old")
    assert "hidden" not in text and "deleted" not in text
    assert ctx.followup.send.await_args.kwargs["ephemeral"]


@pytest.mark.asyncio
@pytest.mark.parametrize("output", ["transcript", "minutes"])
async def test_review_always_retranscribes_and_never_publishes_externally(monkeypatch, output):
    from unittest.mock import Mock

    bot, group = register_commands()
    bot.recording_replays = SimpleNamespace(start=Mock(return_value=SimpleNamespace(id="job")))
    monkeypatch.setattr("bot.commands.recording._require_operator", AsyncMock(return_value=True))
    monkeypatch.setattr("bot.commands.recording.find_recording_artifact", lambda sid: object())
    ctx = SimpleNamespace(
        channel=object(), author=object(), defer=AsyncMock(), followup=SimpleNamespace(send=AsyncMock())
    )
    await next(c for c in group.subcommands if c.name == "review").callback(ctx, "session", output=output)
    kwargs = bot.recording_replays.start.call_args.kwargs
    assert kwargs["review_only"] and kwargs["retranscribe"]
    assert kwargs["generate_review_minutes"] == (output == "minutes")
    assert kwargs["review_actor"] is ctx.author
