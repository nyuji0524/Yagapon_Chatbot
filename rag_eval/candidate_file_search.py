"""Populate a dedicated File Search store from an isolated candidate DB."""

import argparse
import fcntl
import io
import json
import os
import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from bot.ai_retry import new_genai_client
from bot.recording_priority import wait_for_recording_idle

_CHUNK_TITLE = re.compile(r"^v2-([a-f0-9]{32})$")


def chunk_metadata(row: sqlite3.Row) -> list[dict]:
    values = {
        "schema": row["schema"],
        "chunk_id": row["chunk_id"],
        "document_key": row["document_key"],
        "product_id": row["product_id"],
        "product_ids": ",".join(json.loads(row["product_ids_json"])),
        "content_hash": row["content_hash"],
        "evidence_class": row["evidence_class"],
        "access_scope": row["access_scope"],
        "guild_id": str(row["guild_id"]),
        "authority": row["authority"],
        "status": row["status"],
        "source_type": row["source_type"],
        "channel_id": str(row["channel_id"]) if row["channel_id"] else "",
        "source_url": (row["source_url"] or "")[:500],
        "repository": row["repository"],
        "commit_sha": row["commit_sha"],
        "start_at": row["start_at"],
        "end_at": row["end_at"],
    }
    result = [
        {"key": key, "string_value": value}
        for key, value in values.items()
        if value
    ]
    if row["festival"] is not None:
        result.append({"key": "festival", "numeric_value": row["festival"]})
    return result


def _upload(client, store_name: str, row: sqlite3.Row):
    wait_for_recording_idle()
    operation = client.file_search_stores.upload_to_file_search_store(
        file=io.BytesIO(row["text"].encode("utf-8")),
        file_search_store_name=store_name,
        config={
            "display_name": f"v2-{row['chunk_id']}",
            "mime_type": "text/plain",
            "custom_metadata": chunk_metadata(row),
            "chunking_config": {
                # The API caps physical chunks at 512 tokens. If it splits
                # a document, each fragment retains the logical SQLite ID.
                "white_space_config": {"max_tokens_per_chunk": 512, "max_overlap_tokens": 0},
            },
        },
    )
    deadline = time.monotonic() + 180
    while not operation.done and time.monotonic() < deadline:
        time.sleep(1)
        operation = client.operations.get(operation)
    if not operation.done or operation.error or not operation.response:
        error = operation.error or {}
        raise RuntimeError(f"File Search operation failed or timed out (code={error.get('code')})")


def _plan_rows(connection: sqlite3.Connection):
    return connection.execute(
        """
        SELECT c.*, d.source_type, d.start_at, d.end_at
        FROM evidence_chunks_v2 c JOIN documents d USING (document_key)
        WHERE c.schema = 'evidence-v2' AND c.access_scope = d.access_scope
          AND c.guild_id = d.guild_id AND c.channel_id IS d.channel_id
          AND (c.access_scope = 'guild' OR (c.access_scope = 'channel' AND c.channel_id > 0))
        ORDER BY c.chunk_id
        """
    ).fetchall()


def _active_inventory(client, store_name: str) -> dict[str, str]:
    found = {}
    for document in client.file_search_stores.documents.list(parent=store_name):
        state = getattr(document.state, "value", document.state)
        match = _CHUNK_TITLE.fullmatch(document.display_name or "")
        if not match or state != "STATE_ACTIVE":
            raise RuntimeError("Candidate store contains an unexpected or inactive document")
        metadata = {item.key: item.string_value for item in document.custom_metadata or ()}
        chunk_id = match[1]
        if metadata.get("chunk_id") != chunk_id or chunk_id in found:
            raise RuntimeError("Candidate store contains duplicate or mismatched chunk IDs")
        found[chunk_id] = metadata.get("content_hash", "")
    return found


def upload_candidate(candidate_dir: Path, workers: int = 6) -> dict:
    if not 1 <= workers <= 8:
        raise ValueError("Use between one and eight upload workers")
    if not (candidate_dir / "complete.json").is_file():
        raise ValueError("Candidate rebuild is incomplete")
    with (candidate_dir / "file-search-upload.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _upload_candidate_locked(candidate_dir, workers)


def _upload_candidate_locked(candidate_dir: Path, workers: int) -> dict:
    path = candidate_dir / "rag.sqlite3"
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        rows = _plan_rows(connection)
        total = connection.execute("SELECT count(*) FROM evidence_chunks_v2").fetchone()[0]
        if not rows or len(rows) != total:
            raise ValueError("Candidate has missing documents or unverifiable ACLs")
    client = new_genai_client(os.environ["GOOGLE_API_KEY"])
    state_path = candidate_dir / "file-search-store.json"
    if state_path.exists():
        store_name = json.loads(state_path.read_text(encoding="utf-8"))["store_name"]
        remote_store = client.file_search_stores.get(name=store_name)
        if remote_store.display_name != f"yagapon-stage2-eval-{candidate_dir.parent.name}":
            raise ValueError("Refusing to write to an unrelated File Search store")
        existing = _active_inventory(client, store_name)
    else:
        wait_for_recording_idle()
        remote_store = client.file_search_stores.create(
            config={"display_name": f"yagapon-stage2-eval-{candidate_dir.parent.name}"},
        )
        store_name = remote_store.name
        state_path.write_text(json.dumps({"store_name": store_name}), encoding="utf-8")
        existing = {}
    print(json.dumps({"store": store_name, "target_chunks": total, "verified_existing": len(existing)}), flush=True)
    expected = {row["chunk_id"]: row["content_hash"] for row in rows}
    if any(expected.get(key) != value for key, value in existing.items()):
        raise ValueError("Existing remote chunks do not match the local candidate")
    pending = [row for row in rows if row["chunk_id"] not in existing]
    completed = len(existing)
    if pending and not existing:
        _upload(client, store_name, pending.pop(0))
        completed += 1
        if len(_active_inventory(client, store_name)) != 1:
            raise ValueError("Canary indexing could not be verified")
        print(json.dumps({"canary": "passed"}), flush=True)
    print(json.dumps({"pending": len(pending)}), flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for start in range(0, len(pending), 100):
            for _ in pool.map(lambda row: _upload(client, store_name, row), pending[start:start + 100]):
                completed += 1
            print(json.dumps({"uploaded": completed, "target_chunks": total}), flush=True)
    verified = _active_inventory(client, store_name)
    if verified != expected:
        raise RuntimeError("Remote chunk IDs and hashes do not match the local candidate")
    result = {"store": store_name, "verified_chunks": len(verified)}
    (candidate_dir / "file-search-verified.json").write_text(json.dumps(result), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    print(json.dumps(upload_candidate(args.candidate_dir, args.workers)), flush=True)


if __name__ == "__main__":
    main()
