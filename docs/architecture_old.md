# Proofline architecture

## Design principle

Keep the durable work product separate from the transient chat transcript. A record is a small typed assertion with a stable ID, provenance fields, review state, confidence note and explicit links to records that support or dispute it.

## Data model

Each entry contains:

- `id`: stable record identifier.
- `kind`: observation, claim, decision, question, gap, calculation or strategy.
- `title` and `content`: human-readable summary and detail.
- `source_title`, `source_url`, `source_excerpt`: provenance and locator.
- `confidence`: reviewer-entered estimate between 0 and 1.
- `status`: draft, needs_verification, verified, disputed, superseded or open.
- `supports` and `disputes`: record IDs that connect the evidence graph.
- `notes`, `origin`, `created_at`, `updated_at`: audit and handoff metadata.

## Data flow

1. A user captures an item manually or imports a typed Irys JSON snapshot.
2. The adapter maps known record types and preserves source fields.
3. Imported data is assigned `needs_verification` unless it is a question/gap. The importer does not trust upstream verification labels.
4. A reviewer links supporting or disputing records and updates the status.
5. Metrics summarize record counts, source-field coverage, verification status and open gaps.
6. The handoff generator creates a concise Markdown brief for another session or teammate.

## Relationship to Irys Stateful Swarms

Irys Stateful Swarms is the investigation/coordination engine. Proofline is a review and handoff surface for its resulting state. The integration boundary is a JSON snapshot, so the companion can be used without changing Irys internals or requiring a model API key inside Proofline.

## Safety boundaries

- Recorded source URLs are not fetched or certified by Proofline.
- A source link is not proof that a claim is true.
- Confidence is descriptive and not statistically calibrated.
- No secret or private project data should be entered.
