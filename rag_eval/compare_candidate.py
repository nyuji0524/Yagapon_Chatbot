"""Compare an existing RAG store and an isolated v2 candidate without routing changes."""

import argparse
import asyncio
import json
import os
import sqlite3
import time
from contextlib import closing
from copy import copy
from pathlib import Path

import yaml

from bot.config import ConfigManager
from bot.corpus import CorpusManager
from bot.rag_store import LexicalHit
from bot.recording_priority import wait_for_recording_idle_async
from rag_eval.runner import EvalCase, evaluate_answer

CASES = {
    "drive-minutes", "standby-pass-admin", "standby-pass-member-scope",
    "previous-standby-pass", "deliberately-unknown", "it-lab-rich-overview",
    "general-affairs-applications-rich-overview", "ranking-firestore-contract",
    "map-firestore-contract", "cross-team-request-to-code-history",
}


def candidate_exact(
    path: Path, guild_id: int, terms: list[str], *,
    festival: int | None = None,
    target_date: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    repository: str | None = None,
    limit: int = 12,
    **_ignored,
) -> list[LexicalHit]:
    """Guild-only FTS for the fixed evaluation principal."""
    filters = ["c.guild_id IN (?, 0)", "c.access_scope = 'guild'", "c.schema = 'evidence-v2'"]
    params: list[object] = [guild_id]
    if repository:
        filters.append("lower(c.repository) = ?")
        params.append(repository.casefold())
    if festival is not None:
        filters.append(
            "(c.festival = ? OR (c.festival IS NULL AND "
            "d.source_type IN ('builtin_reference', 'knowledge_repository')))"
        )
        params.append(festival)
    if target_date:
        filters.append("substr(d.start_at, 1, 10) = ?")
        params.append(target_date)
    if date_from:
        filters.append("coalesce(nullif(substr(d.end_at, 1, 10), ''), substr(d.start_at, 1, 10)) >= ?")
        params.append(date_from)
    if date_to:
        filters.append("coalesce(nullif(substr(d.start_at, 1, 10), ''), substr(d.end_at, 1, 10)) <= ?")
        params.append(date_to)
    terms = list(dict.fromkeys(term.strip() for term in terms if len(term.strip()) >= 2))[:12]
    long_terms = [term for term in terms if len(term) >= 3]
    match_terms = [term for term in terms if len(term) == 2]
    text_filters = []
    if long_terms:
        query = " OR ".join('"' + term.replace('"', '""') + '"' for term in long_terms)
        text_filters.append(
            "c.rowid IN (SELECT rowid FROM evidence_chunks_v2_fts WHERE evidence_chunks_v2_fts MATCH ?)"
        )
        params.append(query)
    for term in match_terms:
        text_filters.append("instr(lower(c.text), ?) > 0")
        params.append(term.lower())
    if text_filters:
        filters.append("(" + " OR ".join(text_filters) + ")")
    elif not (target_date or date_from or date_to):
        return []
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT c.*, d.source_type, d.channel_name, d.start_at, d.end_at "  # noqa: S608
            "FROM evidence_chunks_v2 c JOIN documents d USING(document_key) WHERE "
            + " AND ".join(filters),
            params,
        ).fetchall()
    hits = []
    for row in rows:
        text = row["text"]
        folded = text.casefold()
        score = sum(min(folded.count(term.casefold()), 3) * len(term) for term in terms)
        hits.append(LexicalHit(
            document_key=row["chunk_id"], channel_name=row["channel_name"] or row["title"],
            festival=row["festival"], source_url=row["source_url"], excerpt=text,
            score=score, authority=row["authority"], status=row["status"],
            source_type=row["source_type"], access_scope=row["access_scope"],
            channel_id=row["channel_id"], start_at=row["start_at"] or "",
            end_at=row["end_at"] or "", content_sha256=row["content_hash"],
        ))
    return sorted(hits, key=lambda hit: (-hit.score, hit.document_key))[:limit]


async def _run_case(manager, store: str, guild_id: int, config: ConfigManager, case: EvalCase):
    await wait_for_recording_idle_async()
    started = time.monotonic()
    answer = await manager.query_with_trace(
        case.question, store, guild_id=guild_id,
        glossary_text=config.get_glossary_text(guild_id), glossary=config.get_glossary(guild_id),
    )
    response = {
        "response": answer.text, "sources": answer.citations, "festival": answer.festival,
        "no_answer": answer.no_answer, "latency_ms": int((time.monotonic() - started) * 1000),
    }
    judgment = None
    if case.semantic_judge and case.reference_facts:
        judged = await manager.evaluate_answer_quality({
            "question": case.question, "answer": answer.text,
            "sources": list(answer.citations), "reference_facts": case.reference_facts,
            "expected_no_answer": case.expect_no_answer, "category": case.category,
        })
        judgment = judged.model_dump()
    score = evaluate_answer(case, response, judgment)
    sources = "\n".join(answer.citations).casefold()
    support_reference = "/yaga_support/" in sources
    yagamy_reference = "/yagamy/" in sources
    commit_reference = "/commit/" in sources
    if case.id == "cross-product-capability" and not (support_reference and yagamy_reference):
        score["failures"].append("missing_product_reference")
    if case.id == "cross-team-request-to-code-history" and not commit_reference:
        score["failures"].append("missing_commit_reference")
    return {
        "passed": score["passed"] and not score["failures"], "scores": score["scores"], "no_answer": answer.no_answer,
        "failures": score["failures"],
        "citations": len(answer.citations), "lexical_hits": len(answer.lexical_keys),
        "support_reference": support_reference, "yagamy_reference": yagamy_reference,
        "commit_reference": commit_reference, "discord_reference": "discord.com/channels/" in sources,
        "latency_ms": response["latency_ms"],
    }


async def compare(work_dir: Path, guild_id: int, cases_path: Path, *, baseline_only: bool = False,
                  fresh_baseline: bool = False, report_name: str = "comparison.jsonl"):
    candidate_dir = work_dir / "candidate"
    config = ConfigManager()
    baseline_store = config.get_corpus(guild_id)
    if not baseline_store:
        raise ValueError("Missing current File Search store")
    os.environ["YAGAPON_RAG_DB_PATH"] = str(work_dir / "mirror.sqlite3")
    baseline = CorpusManager()
    routes = [("current", baseline, baseline_store)]
    cached_baseline = {}
    baseline_path = work_dir / "baseline.jsonl"
    if not baseline_only:
        state = json.loads((candidate_dir / "file-search-verified.json").read_text(encoding="utf-8"))
        candidate_store = state["store"]
        if candidate_store == baseline_store:
            raise ValueError("Evaluation requires two distinct stores")
        # Both routes use the same generation, runtime/Firebase inputs,
        # safeguards, and guild-only ACL. Telemetry lands in the snapshot copy.
        candidate = copy(baseline)
        candidate._query_counts = {}
        candidate.rag_store = copy(baseline.rag_store)
        def search_candidate(*args, **kwargs):
            if kwargs.get("source_types") == ("source_code_history",):
                return baseline.rag_store.search_exact(*args, **kwargs)
            return candidate_exact(candidate_dir / "rag.sqlite3", *args, **kwargs)

        candidate.rag_store.search_exact = search_candidate
        routes.append(("candidate", candidate, candidate_store))
        if baseline_path.exists() and not fresh_baseline:
            cached_baseline = {
                result["case"]: result["current"]
                for line in baseline_path.read_text(encoding="utf-8").splitlines()
                if (result := json.loads(line))
            }
    cases = [
        EvalCase.model_validate(item)
        for item in yaml.safe_load(cases_path.read_text(encoding="utf-8"))
        if item["id"] in CASES
    ]
    cases.append(EvalCase(
        id="cross-product-capability",
        question="やがサポートとYagamyで利用できる機能の違いを教えて",
        expected_all=["やがサポ", "Yagamy"],
        min_sources=2,
        semantic_judge=False,
    ))
    report_path = baseline_path if baseline_only else work_dir / report_name
    for case in cases:
        result = {"case": case.id}
        for label, manager, store in routes:
            if label == "current" and case.id in cached_baseline:
                result[label] = cached_baseline[case.id]
                continue
            try:
                result[label] = await _run_case(manager, store, guild_id, config, case)
            except Exception as exc:
                result[label] = {"error": type(exc).__name__, "passed": False}
        line = json.dumps(result)
        with report_path.open("a", encoding="utf-8") as report:
            report.write(line + "\n")
        print(line, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--guild-id", type=int, required=True)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--fresh-baseline", action="store_true")
    parser.add_argument("--report-name", default="comparison.jsonl")
    args = parser.parse_args()
    asyncio.run(compare(
        args.work_dir, args.guild_id, args.cases, baseline_only=args.baseline_only,
        fresh_baseline=args.fresh_baseline, report_name=args.report_name,
    ))


if __name__ == "__main__":
    main()
