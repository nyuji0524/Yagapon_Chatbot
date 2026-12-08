from types import SimpleNamespace

import yaml

from knowledge_sync.__main__ import sync_once
from knowledge_sync.draft import (
    StructuredDraft,
    redact_credentials,
    render_source_draft,
    stable_filename,
)
from knowledge_sync.drive import DriveDocument, DriveReader


def document():
    return DriveDocument(
        file_id="drive-file-id",
        name="第28回 運用メモ",
        mime_type="application/vnd.google-apps.document",
        modified_time="2026-10-05T01:00:00Z",
        web_view_link="https://drive.google.com/file/d/drive-file-id/view",
        parents=["folder"],
    )


def structured():
    return StructuredDraft(
        summary="運用に関する確認待ちのメモです。",
        facts=["受付を実施したとの記載がある。"],
        decision_candidates=[],
        action_items=["担当者に実施日を確認する。"],
        unknowns=["正式決定か未確認。"],
        suggested_festival=28,
        suggested_knowledge_types=["years/28th/sources"],
    )


def test_credentials_are_redacted_before_model_input():
    text, count = redact_credentials("key=AIza12345678901234567890123456789012345")

    assert "AIza" not in text
    assert count == 1


def test_filename_is_stable_and_contains_drive_id():
    assert stable_filename(document()) == "drive-drive-file-id.md"


def test_rendered_document_is_always_unverified_draft():
    output = render_source_draft(document(), "原文", structured(), 0)
    front_matter = output[4:].split("\n---\n", 1)[0]
    metadata = yaml.safe_load(front_matter)

    assert metadata["status"] == "draft"
    assert metadata["type"] == "source"
    assert metadata["sources"][0]["locator"].endswith("drive-file-id")
    assert "確定情報や現在の推奨として扱いません" in output


def test_drive_reader_can_use_explicit_oauth_scopes(monkeypatch):
    captured = {}

    def fake_credentials(scopes, configured=None):
        captured["scopes"] = scopes
        captured["configured"] = configured
        return object(), "test"

    monkeypatch.setattr("knowledge_sync.drive.load_google_credentials", fake_credentials)
    monkeypatch.setattr("knowledge_sync.drive.build", lambda *args, **kwargs: object())

    reader = DriveReader("credentials.json", "", scopes=["drive.file", "documents"])

    assert reader.credential_source == "test"
    assert captured == {
        "scopes": ["drive.file", "documents"],
        "configured": "credentials.json",
    }


def test_first_sync_imports_existing_documents_and_captures_cursor_before_listing(
    tmp_path, monkeypatch,
):
    events = []

    class Reader:
        def get_start_page_token(self):
            events.append("cursor")
            return "start"

        def list_all(self):
            events.append("list")
            return [document()]

        def read_text(self, _document):
            return "原文"

    state_path = tmp_path / "state.json"
    output_dir = tmp_path / "drafts"
    monkeypatch.setenv("GOOGLE_DRIVE_ID", "test")
    monkeypatch.setenv("YAGAPON_DRIVE_SYNC_STATE", str(state_path))
    monkeypatch.setenv("YAGAPON_KNOWLEDGE_OUTPUT", str(output_dir))
    monkeypatch.setattr("knowledge_sync.__main__.wait_for_recording_idle", lambda: None)
    monkeypatch.setattr("knowledge_sync.__main__.DriveReader", lambda **_: Reader())
    monkeypatch.setattr("knowledge_sync.__main__.structure_source", lambda *_: structured())

    args = SimpleNamespace(full=False, check=False, dry_run=True)
    assert sync_once(args)["would_generate"] == 1
    assert not state_path.exists()
    args.dry_run = False
    assert sync_once(args)["generated"] == 1
    assert events == ["cursor", "list", "cursor", "list"]
    assert yaml.safe_load(state_path.read_text())["page_token"] == "start"
