"""Shared evidence contract for the v2 RAG index.

The legacy corpus stores one logical document locally and lets File Search
split it again remotely.  This module establishes the opposite contract: the
application decides the evidence boundary once and every retrieval backend
uses the resulting ``chunk_id``.  During the first migration stage these
chunks are recorded alongside the legacy index and are not used for answers.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Iterable, Mapping

EVIDENCE_SCHEMA = "evidence-v2"
MIN_CHUNK_TOKENS = 300
TARGET_CHUNK_TOKENS = 600
MAX_CHUNK_TOKENS = 800


class EvidenceClass(StrEnum):
    CANONICAL = "canonical"
    CURRENT_RUNTIME = "current_runtime"
    CURRENT_IMPLEMENTATION = "current_implementation"
    REVIEWED_RECORD = "reviewed_record"
    RAW_RECORD = "raw_record"
    IMPLEMENTATION_HISTORY = "implementation_history"


@dataclass(frozen=True)
class EvidenceChunk:
    chunk_id: str
    document_key: str
    ordinal: int
    text: str
    title: str
    source_url: str
    product_id: str
    product_ids: tuple[str, ...]
    evidence_class: EvidenceClass
    authority: str
    status: str
    deployment_status: str
    festival: int | None
    valid_from: str
    valid_to: str
    access_scope: str
    guild_id: int
    channel_id: int | None
    repository: str
    commit: str
    source_path: str
    start_line: int | None
    end_line: int | None
    content_hash: str

    def file_search_metadata(self) -> tuple[dict, ...]:
        """Return the backend-neutral identity metadata for a future upload."""
        values: list[dict] = [
            {"key": "schema", "string_value": EVIDENCE_SCHEMA},
            {"key": "chunk_id", "string_value": self.chunk_id},
            {"key": "document_key", "string_value": self.document_key},
            {"key": "product_id", "string_value": self.product_id},
            {"key": "product_ids", "string_value": ",".join(self.product_ids)},
            {"key": "evidence_class", "string_value": self.evidence_class.value},
            {"key": "access_scope", "string_value": self.access_scope},
            {"key": "guild_id", "string_value": str(self.guild_id)},
            {"key": "authority", "string_value": self.authority},
            {"key": "status", "string_value": self.status},
            {"key": "content_hash", "string_value": self.content_hash},
        ]
        if self.festival is not None:
            values.append({"key": "festival", "numeric_value": float(self.festival)})
        if self.channel_id is not None:
            values.append({"key": "channel_id", "string_value": str(self.channel_id)})
        if self.repository:
            values.append({"key": "repository", "string_value": self.repository[:500]})
        if self.commit:
            values.append({"key": "commit_sha", "string_value": self.commit[:500]})
        if self.valid_from:
            values.append({"key": "valid_from", "string_value": self.valid_from[:500]})
        if self.valid_to:
            values.append({"key": "valid_to", "string_value": self.valid_to[:500]})
        if self.source_path:
            values.append({"key": "source_path", "string_value": self.source_path[:500]})
        if self.start_line is not None:
            values.append({"key": "start_line", "numeric_value": float(self.start_line)})
        if self.end_line is not None:
            values.append({"key": "end_line", "numeric_value": float(self.end_line)})
        return tuple(values)


@dataclass(frozen=True)
class QueryScope:
    """Retrieval constraints; a question may cover several products/classes."""

    products: tuple[str, ...] = ()
    festival: int | None = None
    valid_from: str = ""
    valid_to: str = ""
    evidence_classes: tuple[EvidenceClass, ...] = ()
    access_scopes: tuple[str, ...] = ()


_REPOSITORY_PRODUCTS = {
    "yagamifes-it/yaga_support": "yaga_support",
    "yagamifes-it/yagamy": "yagamy",
    "yagamifes-it/yagamifes_web_2025": "official_web",
    "yagamifes-it/yagamifes-firebase": "firebase_backend",
    "nyuji0524/yagapon_chatbot": "oshaberi_yagapon",
    "yagamifes-it/yagamifes-it-knowledge": "committee_knowledge",
}


def product_id_for(metadata: Mapping[str, object]) -> str:
    explicit = str(metadata.get("product_id") or "").strip().casefold()
    if explicit:
        return explicit
    repository = str(metadata.get("repository") or "").strip().casefold()
    if repository in _REPOSITORY_PRODUCTS:
        return _REPOSITORY_PRODUCTS[repository]
    source_type = str(metadata.get("source_type") or metadata.get("source") or "").casefold()
    authority = str(metadata.get("authority") or "").casefold()
    if source_type.startswith("firebase") or authority == "live_data":
        return "firebase_backend"
    if source_type.startswith("meeting_") or source_type == "discord_conversation":
        return "committee_operations"
    return "committee_knowledge"


_PRODUCT_TERMS = {
    "yaga_support": ("やがサポ", "yaga support", "yaga_support"),
    "yagamy": ("yagamy", "公式アプリ"),
    "official_web": ("公式web", "公式サイト", "yagamifes_web"),
    "firebase_backend": ("firestore", "firebase", "cloud functions"),
    "oshaberi_yagapon": ("おしゃべりやがぽん", "yagapon_chatbot"),
}


def product_ids_for(metadata: Mapping[str, object], text: str = "") -> tuple[str, ...]:
    """Return stable multi-product tags, preserving an explicit declaration."""
    values: list[str] = []
    explicit_many = metadata.get("product_ids")
    if isinstance(explicit_many, (list, tuple, set)):
        values.extend(str(item).strip().casefold() for item in explicit_many)
    elif explicit_many:
        values.extend(
            item.strip().casefold()
            for item in re.split(r"[,\s]+", str(explicit_many))
        )
    explicit_one = str(metadata.get("product_id") or "").strip().casefold()
    if explicit_one:
        values.append(explicit_one)

    repository = str(metadata.get("repository") or "").strip().casefold()
    if repository in _REPOSITORY_PRODUCTS:
        values.append(_REPOSITORY_PRODUCTS[repository])

    source_type = str(metadata.get("source_type") or metadata.get("source") or "").casefold()
    if source_type.startswith("meeting_") or source_type in {
        "discord_conversation",
        "knowledge_repository",
    }:
        haystack = " ".join(
            (
                str(metadata.get("title") or ""),
                str(metadata.get("channel_name") or ""),
                text,
            )
        ).casefold()
        for product_id, terms in _PRODUCT_TERMS.items():
            if any(term in haystack for term in terms):
                values.append(product_id)

    if not values:
        values.append(product_id_for(metadata))
    return tuple(dict.fromkeys(value for value in values if value))


def deployment_status_for(metadata: Mapping[str, object]) -> str:
    authority = str(metadata.get("authority") or "").strip().casefold()
    status = str(metadata.get("status") or "").strip().casefold()
    if status in {"historical", "deprecated", "superseded"}:
        return "historical"
    if authority == "deployed_implementation" or status == "deployed":
        return "deployed"
    if authority == "repository_context":
        return "repository_context"
    return "not_applicable"


def _chunk_source_url(source_url: str, start_line: int | None, end_line: int | None) -> str:
    if not source_url or start_line is None or end_line is None:
        return source_url
    fragment = f"#L{start_line}-L{end_line}"
    if re.search(r"#L\d+(?:-L\d+)?$", source_url):
        return re.sub(r"#L\d+(?:-L\d+)?$", fragment, source_url)
    if "github.com/" in source_url and "/blob/" in source_url:
        return f"{source_url.split('#', 1)[0]}{fragment}"
    return source_url


def evidence_class_for(metadata: Mapping[str, object]) -> EvidenceClass:
    """Collapse the legacy authority/status matrix into six answer classes."""
    authority = str(metadata.get("authority") or "").strip().casefold()
    status = str(metadata.get("status") or "").strip().casefold()
    source_type = str(metadata.get("source_type") or metadata.get("source") or "").casefold()

    if authority == "repository_history" or source_type == "source_code_history":
        return EvidenceClass.IMPLEMENTATION_HISTORY
    if status in {"historical", "deprecated", "superseded"} and authority in {
        "deployed_implementation",
        "repository_context",
    }:
        return EvidenceClass.IMPLEMENTATION_HISTORY
    if authority == "canonical":
        return EvidenceClass.CANONICAL
    if authority == "live_data":
        return EvidenceClass.CURRENT_RUNTIME
    if authority in {"deployed_implementation", "repository_context"}:
        return EvidenceClass.CURRENT_IMPLEMENTATION
    if authority in {"curated", "reviewed_record"}:
        return EvidenceClass.REVIEWED_RECORD
    # Discord is intentionally retained as usable evidence.  The answer layer
    # may cite it directly with a "会話記録上" qualification when stronger
    # current evidence is unavailable.
    return EvidenceClass.RAW_RECORD


def estimate_tokens(text: str) -> int:
    """Cheap deterministic estimate suitable for backend-independent chunks."""
    japanese = len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff]", text))
    ascii_runs = re.findall(r"[A-Za-z0-9_]+|[^\s\u3040-\u30ff\u3400-\u9fff]", text)
    ascii_tokens = sum(max(1, math.ceil(len(run) / 4)) for run in ascii_runs)
    return japanese + ascii_tokens


_STRUCTURAL_BOUNDARY = re.compile(
    r"^(?:#{1,6}\s+|(?:async\s+)?def\s+|class\s+|"
    r"(?:export\s+)?(?:async\s+)?function\s+|"
    r"(?:export\s+)?(?:const|let|var)\s+[A-Za-z_$][\w$]*\s*=|"
    r"(?:interface|type|enum)\s+|(?:GET|POST|PUT|PATCH|DELETE)\s+/|"
    r"\[[^\]\n]{1,120}\]:\s*)"
)


def _strip_transport_header(text: str, source_type: str) -> str:
    if source_type not in {"source_code", "knowledge_repository"}:
        return text.strip()
    lines = text.splitlines()
    if not lines or " DATA " not in f" {lines[0]} ":
        return text.strip()
    for index, line in enumerate(lines[:20]):
        if not line.strip():
            return "\n".join(lines[index + 1 :]).strip()
    return text.strip()


def _semantic_units(text: str) -> list[str]:
    """Split at headings/declarations first, then preserve paragraph context."""
    lines = text.splitlines()
    units: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        boundary = bool(_STRUCTURAL_BOUNDARY.match(line.strip()))
        if boundary and current:
            units.append(current)
            current = []
        current.append(line)
        if not line.strip() and current:
            units.append(current)
            current = []
    if current:
        units.append(current)
    return ["\n".join(unit).strip() for unit in units if "".join(unit).strip()]


def _hard_split(text: str, maximum: int) -> list[str]:
    if estimate_tokens(text) <= maximum:
        return [text]
    pieces = re.split(r"(?<=[。！？.!?])\s*|\n", text)
    result: list[str] = []
    current = ""
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        candidate = f"{current}\n{piece}".strip()
        if current and estimate_tokens(candidate) > maximum:
            result.append(current)
            current = piece
        else:
            current = candidate
        while estimate_tokens(current) > maximum:
            # Character fallback is rare (minified/generated input). Binary
            # search keeps the token estimate under the common contract.
            low, high = 1, len(current)
            while low < high:
                mid = (low + high + 1) // 2
                if estimate_tokens(current[:mid]) <= maximum:
                    low = mid
                else:
                    high = mid - 1
            result.append(current[:low].strip())
            current = current[low:].strip()
    if current:
        result.append(current)
    return [piece for piece in result if piece]


def _pack_units(units: Iterable[str]) -> list[str]:
    expanded = [piece for unit in units for piece in _hard_split(unit, MAX_CHUNK_TOKENS)]
    chunks: list[str] = []
    current = ""
    for unit in expanded:
        candidate = f"{current}\n\n{unit}".strip()
        if current and estimate_tokens(candidate) > TARGET_CHUNK_TOKENS:
            chunks.append(current)
            current = unit
        else:
            current = candidate
    if current:
        chunks.append(current)
    # Avoid a tiny final fragment without crossing the hard maximum.
    if len(chunks) >= 2 and estimate_tokens(chunks[-1]) < MIN_CHUNK_TOKENS:
        merged = f"{chunks[-2]}\n\n{chunks[-1]}"
        if estimate_tokens(merged) <= MAX_CHUNK_TOKENS:
            chunks[-2:] = [merged]
    return chunks


def chunks_for_document(text: str, metadata: Mapping[str, object]) -> tuple[EvidenceChunk, ...]:
    document_key = str(metadata.get("document_key") or "").strip()
    if not document_key:
        document_key = hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]
    source_type = str(metadata.get("source_type") or metadata.get("source") or "").casefold()
    body = _strip_transport_header(text, source_type)
    if not body:
        return ()
    packed = _pack_units(_semantic_units(body))
    product_ids = product_ids_for(metadata, body)
    authority = str(metadata.get("authority") or "unknown").strip().casefold()
    status = str(metadata.get("status") or "unknown").strip().casefold()
    raw_access_scope = str(metadata.get("access_scope") or "unknown").strip().casefold()
    channel_value = metadata.get("channel_id")
    channel_id = int(channel_value) if channel_value not in (None, "") else None
    access_scope = raw_access_scope if raw_access_scope in {"guild", "channel"} else "unknown"
    if access_scope == "channel" and channel_id is None:
        access_scope = "unknown"
    source_start_line = int(metadata.get("start_line") or 1)
    source_end_line = (
        int(metadata["end_line"])
        if metadata.get("end_line") not in (None, "")
        else None
    )
    search_cursor = 0
    seen_hashes: dict[str, int] = {}
    chunks: list[EvidenceChunk] = []
    for ordinal, chunk_text in enumerate(packed):
        content_hash = hashlib.sha256(chunk_text.encode("utf-8")).hexdigest()
        occurrence = seen_hashes.get(content_hash, 0)
        seen_hashes[content_hash] = occurrence + 1
        identity = f"{EVIDENCE_SCHEMA}\0{document_key}\0{content_hash}\0{occurrence}"
        chunk_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
        festival_value = metadata.get("festival")
        chunk_offset = body.find(chunk_text, search_cursor)
        if chunk_offset >= 0:
            chunk_start_line = source_start_line + body[:chunk_offset].count("\n")
            chunk_end_line = chunk_start_line + chunk_text.count("\n")
            search_cursor = chunk_offset + len(chunk_text)
        else:
            chunk_start_line = source_start_line
            chunk_end_line = source_end_line
        chunks.append(
            EvidenceChunk(
                chunk_id=chunk_id,
                document_key=document_key,
                ordinal=ordinal,
                text=chunk_text,
                title=str(metadata.get("title") or metadata.get("channel_name") or document_key),
                source_url=_chunk_source_url(
                    str(metadata.get("source_url") or ""),
                    chunk_start_line,
                    chunk_end_line,
                ),
                product_id=product_ids[0],
                product_ids=product_ids,
                evidence_class=evidence_class_for(metadata),
                authority=authority,
                status=status,
                deployment_status=deployment_status_for(metadata),
                festival=int(festival_value) if festival_value is not None else None,
                valid_from=str(metadata.get("valid_from") or metadata.get("start_at") or ""),
                valid_to=str(metadata.get("valid_to") or metadata.get("end_at") or ""),
                access_scope=access_scope,
                guild_id=int(metadata.get("guild_id") or 0),
                channel_id=channel_id,
                repository=str(metadata.get("repository") or ""),
                commit=str(metadata.get("commit_sha") or metadata.get("commit") or ""),
                source_path=str(metadata.get("source_path") or ""),
                start_line=chunk_start_line,
                end_line=chunk_end_line,
                content_hash=content_hash,
            )
        )
    return tuple(chunks)
