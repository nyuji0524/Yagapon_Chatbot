# Evidence index v2 migration

## Problem

The legacy pipeline gives SQLite and File Search different evidence boundaries.
SQLite mirrors source documents of up to roughly 36,000 characters, while File
Search splits the same upload again at 500 tokens. As a result, rank, festival
metadata, and citations can refer to different portions of the same source.

## Shared contract

Every source is normalized into an `EvidenceChunk` before retrieval:

- `chunk_id`
- `text`
- `title` / `source_url`
- `product_id`
- `evidence_class`
- `festival`
- `valid_from` / `valid_to`
- `access_scope`
- `repository` / `commit`
- `content_hash`

The application owns the chunk boundary. SQLite FTS and File Search must index
the same text with the same `chunk_id`; a retrieval backend may not silently
redefine the evidence unit.

Chunks target 600 tokens, have a hard maximum of 800 estimated tokens, and use
headings, function/class declarations, route declarations, paragraphs, and
speaker turns as preferred boundaries. Small source documents remain one chunk.
There is no overlap: duplicate context is assembled after retrieval rather than
stored with multiple identities.

`chunk_id` is derived from the parent `document_key`, the chunk content hash,
and the occurrence count of identical content. It stays stable when an
unchanged chunk moves within a document.

## Products and evidence classes

`product_id` is assigned during ingestion from explicit metadata or a central
repository-to-product mapping. Retrieval must not infer product ownership from
an answer-time regular expression.

The answer-facing evidence classes are:

1. `canonical`
2. `current_runtime`
3. `current_implementation`
4. `reviewed_record`
5. `raw_record`
6. `implementation_history`

Raw Discord is valid evidence. It is not removed from ordinary questions. When
it is the strongest available evidence for a current claim, the answer should
qualify the claim as “会話記録上” rather than presenting it as an approved or
deployed specification.

## Query contract

`QueryScope` is intentionally composable:

- `products[]`
- `festival` and optional validity period
- `evidence_classes[]`
- `access_scopes[]`

A comparison such as Yagamy versus Yaga Support therefore uses two products in
one scope. It is not forced into one mutually exclusive question category.

## Migration stages

### Stage 1 — parallel evidence index (this change)

- Add the shared model and deterministic chunk generator.
- On every legacy document upsert, write `evidence_chunks_v2` and its SQLite FTS
  rows in the same transaction.
- Keep the production answer path and current File Search uploads unchanged.
- Expose v2 rows for migration audits.

This stage is safe to deploy because no answer is served from the new index.
Existing documents enter v2 as their normal ingestion/refresh runs; the final
full rebuild happens before cutover.

### Stage 2 — one retrieval and answer flow

- Upload each `EvidenceChunk` as one document to a separate v2 File Search
  store, with internal re-chunking disabled or sized above the chunk maximum.
- Retrieve from SQLite FTS and the v2 File Search store.
- Deduplicate only by `chunk_id`.
- Apply ACL first, then rank by authority/currentness/relevance.
- Select 8–12 chunks, generate once, and cite only selected `chunk_id` values.
- Run the legacy and v2 flows against the same evaluation questions and record
  answer/citation differences; only v2 output remains user-visible after the
  acceptance threshold is met.

### Stage 3 — rebuild and remove compatibility paths

- Build a fresh File Search store for every source and verify counts/hashes.
- Atomically switch the active store after audit.
- Remove the legacy 36,000-character SQLite identity, 500-token remote split,
  facet/recovery retrieval paths, and compatibility metadata exceptions.
- Split the remaining implementation into ingestion, retrieval, answer,
  citation, and model modules.

## Cutover checks

- Every active File Search item has one `chunk_id` that exists in SQLite.
- Text and `content_hash` agree across both backends.
- Festival, product, evidence class, and ACL distributions match the source
  manifest.
- Raw Discord remains searchable under the caller's ACL.
- Current-spec questions prefer current implementation/runtime/canonical
  evidence but may fall back to clearly labelled raw records.
- No production answer uses mixed legacy/v2 citations.
