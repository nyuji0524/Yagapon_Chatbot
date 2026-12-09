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
- `product_ids[]`（互換用の主`product_id`も保持）
- `evidence_class`
- 元の`authority` / `status` / `deployment_status`
- `festival`
- `valid_from` / `valid_to`
- `access_scope`
- `repository` / `commit`
- `source_path` / `start_line` / `end_line`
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

GitHub source document keys use the repository, path, and transport part
ordinal. Ending line and commit changes therefore preserve the IDs of
unchanged chunks within a part. Moving a chunk across transport parts can
change its ID. Rebuild the shadow index before cutover to apply the new keys
consistently to sources that were already indexed.

## Products and evidence classes

`product_ids[]` is assigned during ingestion from explicit metadata, a central
repository-to-product mapping, and the chunk text with its nearest Markdown
heading. Explicit tags are inherited by every chunk. Discord, minutes, and
Knowledge may belong to several products. Retrieval must not reduce a
comparison question to the first matching repository.

SQLite stores these tags in `evidence_chunk_products_v2`, not only as a JSON
field. Stage 2 should fan a multi-product chunk out to one File Search document
per `(chunk_id, product_id)` and deduplicate returned hits by `chunk_id`; this
keeps exact product filters without duplicating answer evidence.

`evidence_class` is the compact answer-facing category. It does not replace the
original `authority` and `status`: both remain on every chunk, together with a
derived `deployment_status`, so deployed code can outrank main and historical
records can be excluded from current-spec answers.

ACL normalization is fail closed. Missing or invalid `access_scope`, including
`channel` without a trusted `channel_id`, becomes `unknown` and is not eligible
for ordinary retrieval. It is never promoted to guild visibility by default.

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
- Snapshot and restore v2 rows themselves during generation rollback; never
  reconstruct product/repository/commit metadata from the narrower legacy row.
- Include validity periods and chunk-level source line ranges in the future
  File Search metadata contract.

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

Use a matched SQLite backup and source-index checkpoint to build a separate
local candidate before allocating a new File Search store:

```sh
python -m rag_eval.rebuild_shadow --db mirror.sqlite3 --source-state source-index-state.json \
  --output-dir rag-candidate --guild-id GUILD_ID
```

The output directory must be new. It is private and contains a candidate
SQLite index and a counts-only `complete.json` report. The source DB is opened
read-only. The candidate excludes code history, test sources, and records
without a known ACL. GitHub source provenance must match the checkpoint's
remote name, content hash and commit-pinned citation. Inspect
`unverified_source` before evaluating coverage. Compare counts with the input
mirror; a completed build can still contain gaps. Keep the candidate private
and separate from the running bot.

For a separate online evaluation, upload the completed candidate and run the
same cases against both stores. The working directory should contain the
SQLite backup as `mirror.sqlite3` and the rebuilt output as `candidate/`.

```sh
python -m rag_eval.candidate_file_search --candidate-dir work/candidate
python -m rag_eval.compare_candidate --work-dir work --guild-id GUILD_ID \
  --cases docs/rag-eval-cases.yaml
```

The tools keep the active store configuration untouched. Each remote document
has the same logical `chunk_id` and content hash as the local row. File Search
can subdivide those documents internally at its 512-token limit. The upload
verifies the active documents against the expected IDs and hashes before
evaluation. The comparison uses the guild-visible principal and reports
scores and citation counts without exporting the source text or answers.

- Every active File Search item has one `chunk_id` that exists in SQLite.
- Text and `content_hash` agree across both backends.
- Festival, product, evidence class, and ACL distributions match the source
  manifest.
- Raw Discord remains searchable under the caller's ACL.
- Current-spec questions prefer current implementation/runtime/canonical
  evidence but may fall back to clearly labelled raw records.
- No production answer uses mixed legacy/v2 citations.
