import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from bot.rag_store import RagStore
from rag_eval.candidate_file_search import _active_inventory, _plan_rows, chunk_metadata
from rag_eval.compare_candidate import candidate_exact


def test_candidate_search_keeps_identity_and_excludes_channel_scoped_matches(tmp_path):
    path = tmp_path / "rag.sqlite3"
    store = RagStore(path)
    for key, scope in (("public", "guild"), ("channel", "channel")):
        store.upsert_document("documents/" + key, "やがサポ 受付の議事録", [
            {"key": "document_key", "string_value": key},
            {"key": "access_scope", "string_value": scope},
            {"key": "source_type", "string_value": "meeting_minutes"},
            {"key": "guild_id", "string_value": "7"},
            {"key": "channel_id", "string_value": "23"},
            {"key": "festival", "numeric_value": 27},
        ])
    public = store.list_evidence_chunks("public")[0]
    hits = candidate_exact(path, 7, ["やがサポ", "受付"], festival=27)
    assert [hit.document_key for hit in hits] == [public["chunk_id"]]
    assert not candidate_exact(path, 8, ["受付"], festival=27)
    assert not candidate_exact(path, 7, ["やがサポ"], festival=28)
    with closing(sqlite3.connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = _plan_rows(connection)
        assert len(rows) == 2
        row = next(row for row in rows if row["document_key"] == "public")
        metadata = {item["key"]: item.get("string_value", item.get("numeric_value")) for item in chunk_metadata(row)}
    assert metadata["chunk_id"] == public["chunk_id"]
    assert metadata["content_hash"] == public["content_hash"]
    assert len(metadata) <= 20


def test_file_search_inventory_rejects_duplicate_chunk_id():
    chunk_id = "a" * 32
    document = SimpleNamespace(
        display_name=f"v2-{chunk_id}", state="STATE_ACTIVE",
        custom_metadata=[
            SimpleNamespace(key="chunk_id", string_value=chunk_id),
            SimpleNamespace(key="content_hash", string_value="hash"),
        ],
    )
    documents = SimpleNamespace(list=lambda **_: [document, document])
    client = SimpleNamespace(file_search_stores=SimpleNamespace(documents=documents))
    with pytest.raises(RuntimeError, match="duplicate"):
        _active_inventory(client, "fileSearchStores/test")
