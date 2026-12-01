from bot.recording_reprocessing_contract import (
    COMMAND_NAME,
    FEATURE_LABEL,
    JOB_LABEL,
    PERSISTENCE_MODE,
    failure_notice,
    is_reprocessing_job_id,
    meeting_title,
    result_title,
    start_notice,
    valid_reprocessing_job_id,
)


def test_canonical_names_do_not_expose_the_former_test_feature():
    visible = " ".join(
        (
            FEATURE_LABEL,
            JOB_LABEL,
            COMMAND_NAME,
            PERSISTENCE_MODE,
            start_notice(review_only=False),
            result_title("全体会議"),
            failure_notice("reprocess-1", "transcribing", "RuntimeError"),
        )
    ).casefold()

    assert "テスト" not in visible
    assert "replay" not in visible
    assert COMMAND_NAME == "reprocess"


def test_job_id_contract_writes_canonical_and_reads_legacy_ids():
    assert is_reprocessing_job_id("reprocess-20261201-job")
    assert is_reprocessing_job_id("replay-20261001-legacy")
    assert valid_reprocessing_job_id("reprocess-20261201-job")
    assert valid_reprocessing_job_id("replay-20261001-legacy")
    assert not valid_reprocessing_job_id("other-20261201-job")


def test_meeting_title_preserves_the_real_channel_name():
    assert meeting_title("  全体会議  ") == "全体会議"
    assert meeting_title("") == "会議"
