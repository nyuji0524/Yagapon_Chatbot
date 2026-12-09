import hashlib
import json
from pathlib import Path

import pytest

from bot.evidence import source_document_key
from bot.rag_store import RagStore
from rag_eval.rebuild_shadow import rebuild_shadow


def _row(store, key, body, source_type, *, guild=7, scope="guild", channel_id=None, **extra):
    values = {
        "document_key": key, "guild_id": guild, "access_scope": scope,
        "channel_id": channel_id, "source_type": source_type, **extra,
    }
    store.upsert_document(f"documents/{key}", body, [
        {"key": name, "string_value": str(value)}
        for name, value in values.items() if value is not None
    ])


def test_shadow_candidate_keeps_acl_and_verified_source_identity(tmp_path: Path):
    db = tmp_path / "input.sqlite3"
    store = RagStore(db)
    repository = "example/repo"
    sha = "a" * 40
    entries = {}
    for key, path in [
        ("code", "lib/main.py"), ("test", "tests/test_main.py"), ("drift", "lib/moved.py"),
    ]:
        text = "def main(): pass"
        _row(
            store, key, text, "source_code",
            source_url=f"https://github.com/{repository}/blob/{sha}/{path}#L1-L1",
            authority="repository_context", status="current",
        )
        entries[key] = {
            "repository": repository, "commit": sha, "path": path,
            "remote_name": f"documents/{key}",
            "sha256": hashlib.sha256(text.encode()).hexdigest() if key != "drift" else "bad",
        }
    _row(store, "history", "old", "source_code_history")
    _row(store, "private", "hidden", "discord_conversation", scope="")
    _row(store, "channel", "やがサポの記録", "discord_conversation", scope="channel", channel_id=23)
    _row(store, "other-guild", "quiet", "discord_conversation", guild=8)
    state = tmp_path / "source.json"
    state.write_text(json.dumps({"documents": entries}))
    output = tmp_path / "candidate"

    summary = rebuild_shadow(db, state, output, 7)

    assert summary["counts"] == {
        "copied_discord_conversation": 1, "copied_source_code": 1,
        "excluded_acl": 1, "excluded_history": 1, "excluded_test": 1, "unverified_source": 1,
    }
    candidate = RagStore(output / "rag.sqlite3")
    source = candidate.list_evidence_chunks(source_document_key(repository, "lib/main.py", 0))[0]
    assert (source["repository"], source["commit_sha"], source["start_line"]) == (repository, sha, 1)
    channel = candidate.list_evidence_chunks("channel")[0]
    assert (channel["access_scope"], channel["channel_id"]) == ("channel", 23)
    assert not candidate.get_document("private")
    assert not candidate.get_document("other-guild")
    assert not candidate.get_document("drift")
    assert store.get_document("drift")["remote_name"] == "documents/drift"
    assert json.loads((output / "complete.json").read_text()) == summary
    with pytest.raises(FileExistsError):
        rebuild_shadow(db, state, output, 7)
