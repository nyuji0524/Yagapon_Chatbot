"""Rebuild a local RAG candidate from a read-only legacy SQLite snapshot."""

import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from bot.evidence import source_document_key
from bot.rag_store import RagStore

_INDEXED_SOURCE_TYPES = {"source_code", "knowledge_repository"}


def _test_source(path: str) -> bool:
    source = PurePosixPath(path.lower())
    return bool(
        {"test", "tests", "__tests__", "integration_test", "e2e"} & set(source.parts)
        or re.search(r"^(?:test_|test-)|(?:_test|[.-](?:test|spec))\.", source.name)
    )


def _source_lineage(row: dict, checkpoint: dict) -> dict | None:
    entry = checkpoint.get(row["document_key"])
    if not isinstance(entry, dict) or (
        not row["remote_name"] or entry.get("remote_name") != row["remote_name"]
        or entry.get("source_type", "source_code") != row["source_type"]
        or entry.get("sha256") != hashlib.sha256(row["body"].encode("utf-8")).hexdigest()
    ):
        return None
    repository, path, commit = (entry.get(key, "") for key in ("repository", "path", "commit"))
    if not (
        isinstance(repository, str) and re.fullmatch(r"[\w.-]+/[\w.-]+", repository)
        and isinstance(path, str) and path and not PurePosixPath(path).is_absolute()
        and ".." not in PurePosixPath(path).parts
        and isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit)
    ):
        return None
    base_url = f"https://github.com/{repository}/blob/{commit}/{quote(path, safe='/')}"
    source_url = row["source_url"] or ""
    if not source_url.startswith(base_url):
        return None
    lines = re.fullmatch(r"#L([1-9]\d*)-L([1-9]\d*)", source_url[len(base_url):])
    if lines is None or int(lines[1]) > int(lines[2]):
        return None
    return {
        "repository": repository,
        "source_path": path,
        "commit_sha": commit,
        "start_line": int(lines[1]),
        "end_line": int(lines[2]),
    }


def _insert(candidate: RagStore, row: dict, **lineage) -> None:
    values = {
        name: row.get(name) for name in (
            "document_key", "guild_id", "channel_id", "channel_name",
            "source_type", "source_url", "authority", "status", "festival",
            "access_scope", "start_at", "end_at",
        )
    }
    values.update(lineage)
    metadata = [
        {"key": name, "numeric_value": value}
        if name in {"festival", "start_line", "end_line"}
        else {"key": name, "string_value": str(value)}
        for name, value in values.items()
        if value is not None
    ]
    candidate.upsert_document("", row["body"], metadata)


def rebuild_shadow(mirror: Path, source_state: Path, output_dir: Path, guild_id: int) -> dict:
    if guild_id <= 0:
        raise ValueError("A positive guild ID is required")
    checkpoint = json.loads(source_state.read_text(encoding="utf-8"))["documents"]
    if not isinstance(checkpoint, dict):
        raise ValueError("Source checkpoint documents must be a JSON object")
    # Require a new private directory so this command cannot replace a live DB.
    output_dir.mkdir(mode=0o700)
    candidate = RagStore(output_dir / "rag.sqlite3")
    counts: Counter = Counter()
    sources = defaultdict(list)
    with closing(sqlite3.connect(f"{mirror.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN")
        for record in connection.execute(
            """
            SELECT * FROM documents WHERE guild_id = ?
               OR (guild_id = 0 AND source_type = 'builtin_reference')
            """,
            (guild_id,),
        ):
            row = dict(record)
            source_type = row["source_type"]
            if source_type == "source_code_history":
                counts["excluded_history"] += 1
                continue
            if not (
                row["access_scope"] == "guild"
                or (row["access_scope"] == "channel" and (row["channel_id"] or 0) > 0)
            ):
                counts["excluded_acl"] += 1
                continue
            if source_type in _INDEXED_SOURCE_TYPES:
                lineage = _source_lineage(row, checkpoint)
                if lineage is None:
                    counts["unverified_source"] += 1
                elif source_type == "source_code" and _test_source(lineage["source_path"]):
                    counts["excluded_test"] += 1
                else:
                    sources[(lineage["repository"], lineage["source_path"])].append((lineage, row))
                continue
            _insert(candidate, row)
            counts[f"copied_{source_type or 'unknown'}"] += 1

        for (repository, path), parts in sources.items():
            parts.sort(key=lambda item: item[0]["start_line"])
            if parts[0][0]["start_line"] != 1 or any(
                following[0]["start_line"] != previous[0]["end_line"] + 1
                or following[0]["commit_sha"] != previous[0]["commit_sha"]
                for previous, following in zip(parts, parts[1:])
            ):
                counts["unverified_source"] += len(parts)
                continue
            for part, (lineage, row) in enumerate(parts):
                _insert(candidate, row, document_key=source_document_key(repository, path, part), **lineage)
                counts[f"copied_{row['source_type']}"] += 1

    result = {"guild_id": guild_id, "counts": dict(sorted(counts.items()))}
    # Its presence indicates that the process finished, including any reported skips.
    (output_dir / "complete.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--source-state", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--guild-id", type=int, required=True)
    args = parser.parse_args()
    try:
        result = rebuild_shadow(args.db, args.source_state, args.output_dir, args.guild_id)
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        parser.exit(1, f"Shadow rebuild failed: {exc}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
