"""Discord recording and minutes commands."""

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
            "この操作にはサーバー管理者とBot所有者の両方の権限が必要です。",
            ephemeral=True,
        )
        return False
    return True


def register(bot):
    group = bot.create_group("recording", "録音の確認・議事録の作成と再開")

    @group.command(
        name="drive",
        description="Driveの録音URLから文字起こしと議事録を作成する",
    )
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
            discord.OptionChoice("高精度（高コスト）", "high_accuracy"),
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
            f"完了後にこのチャンネルへ文字起こし・要約・議事録を投稿します。\n進捗確認 `/recording job job_id:{job.id}`",
            ephemeral=True,
        )

    @group.command(name="job", description="このチャンネルで開始した議事録作成の進捗を確認（管理者）")
    @discord.option("job_id", description="開始時に表示されたジョブID（replay-…）")
    async def recording_job(ctx: discord.ApplicationContext, job_id: str):
        if not await require_guild_admin(ctx):
            return
        await ctx.defer(ephemeral=True)
        job = await asyncio.to_thread(bot.recording_replays.get, job_id)
        if not job or (job.source_guild_id, job.target_guild_id, job.target_channel_id) != (
            ctx.guild_id,
            ctx.guild_id,
            ctx.channel.id,
        ):
            await ctx.followup.send("このチャンネルのジョブが見つかりません。", ephemeral=True)
            return
        labels = {
            "queued": "待機中",
            "preparing": "準備中",
            "transcribing": "文字起こし中",
            "loading_transcript": "文字起こしを読み込み中",
            "generating_minutes": "議事録作成中",
            "generating_partial_minutes": "参考議事録作成中",
            "publishing": "保存・投稿中",
            "completed": "完了",
            "partial_minutes_completed": "参考議事録作成完了",
            "review_completed": "確認用文字起こし完了",
            "failed": "失敗",
            "interrupted": "中断",
        }
        message = f"ジョブ `{job.id}` — {labels.get(job.stage, job.stage)}"
        if job.stopped_stage:
            message += f"（停止時の処理：{labels.get(job.stopped_stage, job.stopped_stage)}）"
        if job.can_resume():
            message += f"\n`/recording resume job_id:{job.id}` で再開できます。"
        await ctx.followup.send(message, ephemeral=True)

    @group.command(name="minutes", description="保存済み録音から文字起こしと議事録を作成する")
    @discord.option("session_id", description="/leave で表示されたセッションID")
    @discord.option(
        "quality",
        description="通常は低コスト。重要会議だけ高精度を選択",
        choices=[
            discord.OptionChoice("標準（低コスト・推奨）", "standard"),
            discord.OptionChoice("高精度（高コスト）", "high_accuracy"),
        ],
        default="standard",
    )
    @discord.option(
        "source",
        description="通常はこのサーバーの音声を選択",
        choices=[
            discord.OptionChoice("このサーバーの音声", "audio"),
            discord.OptionChoice("保存済み文字起こしを再利用（Bot所有者）", "transcript"),
            discord.OptionChoice("他サーバーの音声をこのチャンネルに出力（Bot所有者）", "other_audio"),
            discord.OptionChoice("他サーバーの文字起こしをこのチャンネルに出力（Bot所有者）", "other_transcript"),
        ],
        default="audio",
    )
    async def recording_minutes(
        ctx: discord.ApplicationContext,
        session_id: str,
        quality: str = "standard",
        source: str = "audio",
    ):
        if source == "audio":
            if not await require_guild_admin(ctx):
                return
        elif not await _require_operator(ctx, bot):
            return
        await ctx.defer(ephemeral=True)
        try:
            artifact = await asyncio.to_thread(find_recording_artifact, session_id)
            cross_guild = source in {"other_audio", "other_transcript"}
            if (artifact.source_guild_id != ctx.guild_id) != cross_guild:
                raise ValueError("選択した保存元に録音がありません")
            if not artifact.raw_bytes:
                raise ValueError("元音声が残っていないため、この録音は再処理できません")
            if artifact.capture_integrity_failed:
                raise ValueError("中断録音はBot所有者が元のチャンネルで `/recording review` を使ってください")
            reuse = source in {"transcript", "other_transcript"}
            job = bot.recording_replays.start(
                artifact=artifact,
                target_channel=ctx.channel,
                retranscribe=not reuse,
                transcription_quality=quality,
                review_only=False,
            )
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            reason = str(exc)
            if "retranscribe=true" in reason:
                reason = "完全な文字起こしを確認できません。保存元で音声を選択してください。"
            await ctx.followup.send(f"開始できません: {reason}", ephemeral=True)
            return
        method = "文字起こし再利用" if reuse else ("高精度" if quality == "high_accuracy" else "標準")
        progress = f"ジョブ `{job.id}`" if cross_guild else f"進捗確認 `/recording job job_id:{job.id}`"
        await ctx.followup.send(
            f"議事録作成を開始しました（{method}）。完了後にこのチャンネルへ議事録と文字起こしを投稿します。\n{progress}",
            ephemeral=True,
        )

    @group.command(name="resume", description="中断した文字起こしジョブを保存済みの進捗から再開する")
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
            previous = await asyncio.to_thread(manager.get, job_id)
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

    @group.command(name="list", description="保存済みの録音を新しい順に確認（管理者）")
    @discord.option("page", description="ページ番号（1から）", min_value=1, default=1)
    @discord.option("all_servers", description="他サーバーを含める（Bot所有者のみ）", default=False)
    async def recording_list(ctx: discord.ApplicationContext, page: int = 1, all_servers: bool = False):
        if all_servers:
            if not await _require_operator(ctx, bot):
                return
        elif not await require_guild_admin(ctx):
            return
        await ctx.defer(ephemeral=True)
        items = await asyncio.to_thread(list_recording_artifacts)
        items = sorted(
            (x for x in items if x.raw_bytes and (all_servers or x.source_guild_id == ctx.guild_id)),
            key=lambda x: x.started_at,
            reverse=True,
        )
        pages = max(1, (len(items) + 7) // 8)
        if not items or not 1 <= page <= pages:
            await ctx.followup.send(f"このページに録音はありません（全{pages}ページ）。", ephemeral=True)
            return
        lines = [f"**保存済み録音　{page}/{pages}**　新しい順・音声時間は最長トラックの概算"]
        for item in items[(page - 1) * 8 : page * 8]:
            scope = f" / {item.source_guild_id}" if all_servers else ""
            state = "中断・要確認" if item.capture_integrity_failed else "保存済み"
            if not item.raw_integrity_valid or not item.raw_manifest_verified:
                state = "整合性要確認"
            lines.append(
                f"`{item.session_id}` {item.channel_name[:40]}{scope}\n"
                f"{_duration(item.estimated_seconds)} / {item.raw_bytes / 1048576:.1f} MiB / {state}"
            )
        lines.append("通常は `/recording minutes`、中断時はBot所有者が `/recording review`。")
        await ctx.followup.send("\n".join(lines), ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @group.command(name="review", description="中断録音を元のチャンネルで確認。Drive保存なし（Bot所有者）")
    @discord.option("session_id", description="/recording list に表示されたセッションID")
    @discord.option(
        "output",
        description="保存範囲から作成する資料",
        choices=[
            discord.OptionChoice("文字起こしのみ", "transcript"),
            discord.OptionChoice("文字起こしと参考議事録", "minutes"),
        ],
        default="transcript",
    )
    @discord.option(
        "quality",
        description="文字起こしの品質",
        choices=[
            discord.OptionChoice("標準（低コスト・推奨）", "standard"),
            discord.OptionChoice("高精度（高コスト）", "high_accuracy"),
        ],
        default="standard",
    )
    async def recording_review(
        ctx: discord.ApplicationContext, session_id: str, output: str = "transcript", quality: str = "standard"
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
                generate_review_minutes=output == "minutes",
                review_actor=ctx.author,
            )
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            await ctx.followup.send(f"開始できません: {exc}", ephemeral=True)
            return
        await ctx.followup.send(
            f"中断録音の確認ジョブ `{job.id}` を開始しました。結果はこのチャンネルだけに投稿します。",
            ephemeral=True,
        )

    return group
