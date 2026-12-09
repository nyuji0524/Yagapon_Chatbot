"""Operator commands for non-destructive archived recording tests."""

import asyncio

import discord

from bot.authorization import require_guild_admin
from bot.recording_import import import_drive_recording
from bot.recording_replay import find_recording_artifact, list_recording_artifacts


def _duration(seconds: int) -> str:
    hours, remainder = divmod(max(0, seconds), 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


async def _require_operator(ctx, bot) -> bool:
    if not await require_guild_admin(ctx):
        return False
    if not await bot.is_owner(ctx.author):
        await ctx.respond(
            "録音の横断テストはBot所有者のみ実行できます。",
            ephemeral=True,
        )
        return False
    return True


def register(bot):
    group = bot.create_group("recording", "保存済み録音の確認・議事録作成")

    @group.command(
        name="import_drive",
        description="Driveの録音URLから文字起こしと議事録を作成する",
    )
    @discord.default_permissions(administrator=True)
    @discord.option(
        "drive_url",
        description="drive_set配下に置いた音声・動画ファイルの共有URL",
    )
    @discord.option("title", description="会議名（Google Docsの名前に使用）")
    @discord.option(
        "quality",
        description="通常は低コスト。重要会議だけ高精度を選択",
        choices=[
            discord.OptionChoice("標準（低コスト・推奨）", "standard"),
            discord.OptionChoice("高精度（話者分離・高コスト）", "high_accuracy"),
        ],
        default="standard",
    )
    async def recording_import_drive(
        ctx: discord.ApplicationContext,
        drive_url: str,
        title: str,
        quality: str = "standard",
    ):
        if not await require_guild_admin(ctx):
            return
        from bot.voice import has_active_voice_sessions

        if has_active_voice_sessions():
            await ctx.respond(
                "録音中はDrive取込とAI処理を開始できません。録音保存後にもう一度実行してください。",
                ephemeral=True,
            )
            return
        if bot.recording_replays.active():
            await ctx.respond(
                "別の文字起こし・議事録ジョブが実行中です。完了後にもう一度実行してください。",
                ephemeral=True,
            )
            return
        await ctx.defer(ephemeral=True)
        try:
            category = getattr(ctx.channel, "category", None)
            imported = await asyncio.to_thread(
                import_drive_recording,
                bot.config,
                guild_id=ctx.guild_id,
                channel_id=ctx.channel.id,
                category_id=getattr(category, "id", None),
                category_name=getattr(category, "name", ""),
                actor_id=ctx.author.id,
                drive_url=drive_url,
                title=title,
            )
            job = bot.recording_replays.start(
                artifact=imported.artifact,
                target_channel=ctx.channel,
                retranscribe=True,
                transcription_quality=quality,
                review_only=False,
            )
        except (FileNotFoundError, PermissionError, ValueError, RuntimeError) as exc:
            await ctx.followup.send(f"取込を開始できません: {exc}", ephemeral=True)
            return
        await ctx.followup.send(
            f"Drive録音 **{imported.source_name}** を保存し、ジョブ `{job.id}` を開始しました。"
            "完了後にこのチャンネルへ文字起こし・要約・議事録を投稿します。",
            ephemeral=True,
        )

    @group.command(name="minutes", description="保存済み録音から文字起こしと議事録を作成する")
    @discord.default_permissions(administrator=True)
    @discord.option("session_id", description="/leave で表示されたセッションID")
    @discord.option(
        "quality",
        description="通常は低コスト。重要会議だけ高精度を選択",
        choices=[
            discord.OptionChoice("標準（低コスト・推奨）", "standard"),
            discord.OptionChoice("高精度（話者分離・高コスト）", "high_accuracy"),
        ],
        default="standard",
    )
    async def recording_minutes(
        ctx: discord.ApplicationContext,
        session_id: str,
        quality: str = "standard",
    ):
        if not await require_guild_admin(ctx):
            return
        await ctx.defer(ephemeral=True)
        try:
            artifact = await asyncio.to_thread(find_recording_artifact, session_id)
            if artifact.source_guild_id != ctx.guild_id:
                raise ValueError("このサーバーで保存された録音ではありません")
            job = bot.recording_replays.start(
                artifact=artifact,
                target_channel=ctx.channel,
                retranscribe=True,
                transcription_quality=quality,
                review_only=False,
            )
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            await ctx.followup.send(f"開始できません: {exc}", ephemeral=True)
            return
        await ctx.followup.send(
            f"議事録作成ジョブ `{job.id}` を開始したぽん。"
            f"文字起こし: **{'高精度' if quality == 'high_accuracy' else '標準（低コスト）'}**。"
            "録音は削除せず、完了後にこのチャンネルへ議事録と文字起こしを投稿するぽん。",
            ephemeral=True,
        )

    @group.command(name="resume", description="中断した文字起こしジョブを保存済みの進捗から再開する")
    @discord.default_permissions(administrator=True)
    @discord.option("job_id", description="中断した議事録作成ジョブID（replay-…）")
    async def recording_resume(ctx: discord.ApplicationContext, job_id: str):
        if not await require_guild_admin(ctx):
            return
        from bot.voice import has_active_voice_sessions

        await ctx.defer(ephemeral=True)
        if has_active_voice_sessions():
            await ctx.followup.send("録音の保存が完了してから再開してほしいぽん。", ephemeral=True)
            return
        manager = bot.recording_replays
        try:
            previous = manager.get(job_id)
            if (
                previous is None
                or previous.source_guild_id != ctx.guild_id
                or previous.target_guild_id != ctx.guild_id
                or previous.target_channel_id != ctx.channel.id
            ):
                raise ValueError("このチャンネルで再開できるジョブが見つかりません")
            artifact = await asyncio.to_thread(find_recording_artifact, previous.source_session_id)
            if has_active_voice_sessions():
                raise RuntimeError("録音の保存が完了してから再開してください")
            job = manager.resume(job_id, artifact=artifact, target_channel=ctx.channel)
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            await ctx.followup.send(f"再開できません: {exc}", ephemeral=True)
            return
        await ctx.followup.send(
            f"ジョブ `{job.id}` を再開したぽん。保存済みの文字起こし区間を再利用するぽん。",
            ephemeral=True,
        )

    @group.command(name="list", description="再生できる長時間録音を確認する")
    @discord.default_permissions(administrator=True)
    async def recording_list(ctx: discord.ApplicationContext):
        if not await _require_operator(ctx, bot):
            return
        await ctx.defer(ephemeral=True)
        artifacts = await asyncio.to_thread(list_recording_artifacts)
        if not artifacts:
            await ctx.followup.send("再生可能な録音または文字起こしはありません。", ephemeral=True)
            return
        lines = []
        for item in artifacts[:15]:
            sources = []
            if item.raw_bytes:
                pcm_label = f"PCM {_duration(item.estimated_seconds)}"
                if (
                    not item.raw_integrity_valid
                    or not item.raw_manifest_verified
                    or item.capture_integrity_failed
                ):
                    pcm_label += "（⚠️ 自動処理不可・要確認）"
                sources.append(pcm_label)
            if item.transcript_bytes:
                sources.append("文字起こし")
            candidate = (
                f"`{item.session_id}`\n"
                f"　{item.channel_name} / guild `{item.source_guild_id}` / "
                f"{', '.join(sources)} / {item.status}"
            )
            if sum(len(line) for line in lines) + len(candidate) > 1700:
                break
            lines.append(candidate)
        await ctx.followup.send(
            "**保存済み録音（長い順）**\n" + "\n".join(lines),
            ephemeral=True,
        )

    @group.command(name="replay", description="/leave 相当の議事録生成を非破壊で再実行する")
    @discord.default_permissions(administrator=True)
    @discord.option("session_id", description="/recording list に表示されたセッションID")
    @discord.option(
        "retranscribe",
        description="PCMから文字起こしもやり直す（時間とAPI枠を使用）",
        type=bool,
        default=False,
    )
    @discord.option(
        "review_only",
        description="中断録音を確認専用で文字起こし（外部保存・議事録生成なし）",
        type=bool,
        default=False,
    )
    @discord.option(
        "quality",
        description="再文字起こし時の品質（既存文字起こし再利用時は課金なし）",
        choices=[
            discord.OptionChoice("標準（低コスト・推奨）", "standard"),
            discord.OptionChoice("高精度（話者分離・高コスト）", "high_accuracy"),
        ],
        default="standard",
    )
    async def recording_replay(
        ctx: discord.ApplicationContext,
        session_id: str,
        retranscribe: bool = False,
        review_only: bool = False,
        quality: str = "standard",
    ):
        if not await _require_operator(ctx, bot):
            return
        await ctx.defer(ephemeral=True)
        try:
            artifact = await asyncio.to_thread(find_recording_artifact, session_id)
            job = bot.recording_replays.start(
                artifact=artifact,
                target_channel=ctx.channel,
                retranscribe=retranscribe,
                transcription_quality=quality,
                review_only=review_only,
                review_actor=ctx.author if review_only else None,
            )
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            await ctx.followup.send(f"開始できません: {exc}", ephemeral=True)
            return
        if review_only:
            message = (
                f"確認専用ジョブ `{job.id}` を開始しました。"
                "完了後に不完全であることを明示した文字起こしだけを投稿します。"
            )
        else:
            message = (
                f"テスト議事録ジョブ `{job.id}` を開始しました。"
                "完了後にこのチャンネルへ議事録と生文字起こしを投稿します。"
            )
        await ctx.followup.send(message, ephemeral=True)

    @group.command(
        name="partial_minutes",
        description="中断録音から警告付きの参考議事録を作成する",
    )
    @discord.default_permissions(administrator=True)
    @discord.option("session_id", description="/recording list に表示されたセッションID")
    @discord.option(
        "quality",
        description="通常は標準を選択。重要会議だけ高精度を使用",
        choices=[
            discord.OptionChoice("標準（低コスト・推奨）", "standard"),
            discord.OptionChoice("高精度（話者分離・高コスト）", "high_accuracy"),
        ],
        default="standard",
    )
    async def recording_partial_minutes(
        ctx: discord.ApplicationContext,
        session_id: str,
        quality: str = "standard",
    ):
        if not await _require_operator(ctx, bot):
            return
        await ctx.defer(ephemeral=True)
        try:
            artifact = await asyncio.to_thread(find_recording_artifact, session_id)
            job = bot.recording_replays.start(
                artifact=artifact,
                target_channel=ctx.channel,
                retranscribe=True,
                transcription_quality=quality,
                review_only=True,
                generate_review_minutes=True,
                review_actor=ctx.author,
            )
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            await ctx.followup.send(f"開始できません: {exc}", ephemeral=True)
            return
        await ctx.followup.send(
            f"参考議事録ジョブ `{job.id}` を開始しました。"
            "中断前に保存できた範囲から、警告付き議事録と文字起こしを作成します。"
            "Drive・Knowledge・検索には登録しません。",
            ephemeral=True,
        )
