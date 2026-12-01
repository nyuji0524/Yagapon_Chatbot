"""Canonical names for processing an archived recording again.

This feature started as an operator-only "recording replay" test.  It is now a
production recovery/reprocessing path, so user-facing names and newly persisted
identifiers must come from this module.  Legacy identifiers remain readable to
avoid orphaning completed jobs and Drive idempotency records.
"""

import re

FEATURE_LABEL = "保存録音の再処理"
JOB_LABEL = "録音再処理ジョブ"
COMMAND_NAME = "reprocess"

JOB_PREFIX = "reprocess-"
LEGACY_JOB_PREFIXES = ("replay-",)
ACCEPTED_JOB_PREFIXES = (JOB_PREFIX, *LEGACY_JOB_PREFIXES)

PERSISTENCE_MODE = "recording-reprocessing"
LEGACY_PERSISTENCE_MODES = ("recording-replay", "recording-replay-finalized")

# Keep the old Drive key namespace. Changing it would duplicate already
# published Docs when the same source recording is processed again.
DRIVE_IDEMPOTENCY_NAMESPACE = "recording-replay"


def is_reprocessing_job_id(value: str) -> bool:
    """Accept canonical IDs and durable legacy IDs during migration."""
    return any(value.startswith(prefix) for prefix in ACCEPTED_JOB_PREFIXES)


def valid_reprocessing_job_id(value: str) -> bool:
    """Validate a job ID without duplicating prefix rules at API boundaries."""
    return bool(
        re.fullmatch(r"(?:reprocess|replay)-[A-Za-z0-9_.-]{1,120}", value)
    )


def meeting_title(channel_name: str) -> str:
    """Return the real meeting title; never leak the former test/replay name."""
    normalized = str(channel_name or "").strip()
    return normalized or "会議"


def start_notice(*, review_only: bool) -> str:
    if review_only:
        return "⚠️ 中断録音の確認用文字起こしを開始します。"
    return "🎙️ 保存録音から文字起こし・議事録の再作成を開始します。"


def result_title(channel_name: str) -> str:
    return f"📝 再作成した議事録 - {meeting_title(channel_name)}"


def failure_notice(job_id: str, failed_stage: str, error_type: str) -> str:
    return (
        "❌ 保存録音の再処理に失敗しました。\n"
        f"ジョブ: `{job_id}` / 失敗段階: `{failed_stage}` / 種別: `{error_type}`"
    )
