# DAT-02 Reference Lifecycle and Dual-Snapshot Contract

**Date:** 2026-12-12
**Status:** Approved design; implementation in progress
**Scope:** Optional reference/expected data, immutable input/reference snapshots, approval/revocation semantics, legacy hash compatibility, and authorization boundaries.

## 1. Goal

Introduce a versioned reference lifecycle without changing the meaning of already-frozen v1 datasets, plans, runs, reports, or evidence. New v2 data must distinguish the test input snapshot from the optional reference snapshot, prevent unapproved reference material from entering gold/reference metrics, and make revocation a durable append-only decision rather than a destructive edit.

This contract is a prerequisite for DAT-03B review, single-project archive, and explicit freeze. It does not implement those workflows.

## 2. Current implementation boundary

The current `evaluation_references` table stores one mutable `expected` value per dataset/sample pair. `dataset_hash()` includes `expected`; plan, performance-scenario, execution, evidence, result, registry, and export consumers validate or read that legacy shape. Existing v1 hash values are therefore compatibility artifacts and must not be recomputed in place.

The target contract below describes new v2 behavior. Until the v2 migration and consumers are delivered, the current source remains a candidate and is not a deployment or acceptance claim.

## 3. Terminology and status model

### 3.1 Input snapshot

An immutable version of the case inputs and provenance, persisted as one immutable revision row plus one immutable `evaluation_input_revision_samples` row per case. The revision row contains its ID, unique operation UUID, project/dataset IDs, source draft revision, schema version, `input_hash`, sample count, creator, and creation time. A sample row contains `input_revision_id`, `project_id`, `sample_id`, and the v2 input fields `input`, `source_ref`, and `slice_tag`; these fields match the current `QASample` contract after excluding `expected`. Its primary key is `(input_revision_id, sample_id)`, it has a unique key `(input_revision_id, project_id, sample_id)`, and a composite FK binds `(input_revision_id, project_id)` to the owning input revision. Consumers resolve v2 case content only by the pinned `input_revision_id`, never through mutable legacy `evaluation_samples`.

For v2, `input_hash` is SHA-256 over UTF-8 JSON with `ensure_ascii=true`, sorted object keys, compact separators `(',', ':')`, top-level `{"schema":"qa-input-snapshot.v2","samples":[...]}`, and sample objects sorted by `sample_id`. Each sample object contains exactly `sample_id`, `input`, `source_ref`, and `slice_tag`. It must not include `expected`, reference text, status, revision, or reference hash. A schema change requires a new schema identifier, not a silent canonicalization change.

### 3.2 Reference revision

An immutable content revision for one case. The encrypted artifact contains canonical UTF-8 JSON with exactly `schema` (`qa-reference-content.v2`), `body`, and `source`; object keys are sorted, separators are compact, and `ensure_ascii=false`. `content_sha256` and `content_bytes` bind those exact canonical artifact bytes; `source_sha256` is SHA-256 over the canonical JSON serialization of the strict source declaration. A row exists only when content exists; it binds to an exact input sample by `(input_revision_id, project_id, sample_id)` and stores revision ID/number, unique operation UUID, those hashes/sizes, protected artifact ID, creator, and creation time—never plaintext or lifecycle status. `not_provided` is represented by no revision row and an explicit `not_provided` item in a reference-set snapshot. The canonical `qa-reference-revision.v2` hash covers only these immutable identity/content/source fields, never approval/rejection/revocation status or decision metadata. Changing text or source binding creates a new revision and never overwrites an earlier revision.

The reference lifecycle is:

- `not_provided`: no reference body or content hash exists;
- `candidate`: body exists but is not eligible for gold/reference metrics;
- `approved`: a review decision binds this exact revision and content hash;
- `rejected`: this revision is explicitly rejected and is not eligible for gold/reference metrics.

Approval and rejection are append-only decisions. Each per-reference decision has a contiguous revision number, unique operation UUID, and canonical integrity receipt bound to the exact revision/hash and actor/reason/time. The effective projection is `candidate` when no decision exists, `approved` or `rejected` after the corresponding decision, and `revoked` after a valid revocation of an approved revision. Consumers verify the decision sequence and receipts before projecting status. Revocation is an append-only decision/event and does not mutate the revision or erase its historical approval.

### 3.3 Reference-set snapshot

A plan-bindable immutable projection with its own unique operation UUID and exactly one item per input sample. Each item contains `sample_id`, the status captured when the set was created (`not_provided`, `candidate`, `approved`, or `rejected`), nullable reference revision ID, and nullable content hash. `not_provided` requires null revision/hash; all content-backed states require both. `revoked` is never written into this immutable snapshot: it is a current status overlay derived from the later append-only revocation decision. Each non-null revision binds through a composite foreign key to an input sample with the exact `(input_revision_id, project_id, sample_id)`. The `reference_set_hash` uses canonical `qa-reference-set.v2` JSON, sorted by `sample_id`, and covers the captured item fields. It is an immutable historical snapshot, not current authorization: every new plan/run/evaluation must separately check the latest append-only decision projection for each bound revision. A set may be absent when reference-based evaluation is not required.

## 4. Dual-snapshot binding

A v2 freeze runs in one database transaction: lock/read the project-owned dataset and exact draft revision, verify the submitted revision/hash and sample count against the current draft rows, insert the immutable input revision, copy all canonical input fields into immutable sample rows, recompute `input_hash` from the rows being inserted, and commit only if it equals the validated draft snapshot hash. Any mismatch or partial insert rolls back the entire freeze. A uniqueness constraint prevents duplicate revision identity for the same dataset/source revision. The revision records the source dataset ID/revision for provenance, but v2 consumers read only immutable revision sample rows. Updating the source draft later cannot change or delete frozen rows; it creates a different draft revision. A new v2 plan/run binding contains:

1. the input dataset ID, input revision ID/revision, and `input_hash`;
2. an optional reference-set ID, revision, and `reference_set_hash`;
3. the existing request/component/plan identity and frozen denominator.

A plan that does not use reference-based metrics may omit the reference-set binding. A plan that declares a reference-dependent metric must bind a reference set and must validate that every required case has an `approved` reference at plan freeze and again before run creation/evaluation. Any intervening revocation blocks new use without changing the frozen plan/run history.

The frozen denominator is independent of reference availability. Missing, candidate, rejected, or revoked references must never silently remove cases from the denominator.

## 5. Approval and revocation semantics

### 5.1 Approval

Approval is scoped to an exact reference revision and content hash. It records the decision actor, timestamp, reason/decision metadata required by the review contract, and an integrity receipt. Editing the body, source, or canonicalization inputs creates a new `candidate` revision and does not preserve approval on the new revision.

Historical v1 `expected` rows without independent approval evidence are not automatically upgraded to `approved`. A migration may preserve them as legacy data or create an explicitly non-approved candidate representation, but it must not fabricate approval.

### 5.2 Revocation

Revocation creates an append-only event/decision tied to the exact previously approved revision/hash. It does not delete or rewrite the revision, approval event, dataset hash, plan, run, evidence, or already-produced metric projection. A separate append-only reference-access audit records every body reveal with actor, purpose, operation ID, timestamp, and exact reference revision/hash.

After revocation:

- the revoked revision is not eligible for new plan creation, new run creation, new evaluation/reassessment, recomputation, replay, or new reference-based metric computation;
- a replacement requires a new reference revision and approval before it can be used;
- historical plans, runs, evidence, and metrics retain their original immutable bindings and values as history;
- the revoked answer body is no longer displayed or revealed anywhere, including historical plan/run/result views; non-body status/hash/audit metadata may remain available under the ordinary authorization rules;
- no historical view or audit path may re-open the revoked body.

No operation may silently re-evaluate an old run with the replacement reference. A replacement always creates a new reference-set snapshot and, where needed, a new plan/run/assessment revision.

## 6. Authorization and visibility

Reference body, status, and revision metadata are separate from ordinary input/case reads.

- Input loading and authorized execution may proceed without a reference when the frozen plan allows it.
- Reference-dependent metrics require an approved reference bound in the plan snapshot.
- A candidate, rejected, revoked, or absent reference cannot produce `PASS`; the metric is `UNAVAILABLE`, and the overall assessment is `BLOCKED` when that evidence is required by the frozen acceptance policy. If no reference-independent rule/rubric/manual evidence is required, the result is `NOT_EVALUATED` rather than an automatic failure or pass.
- Blind-review DTOs must not expose reference body, status, hash-derived answer clues, or a route that can be combined to infer the answer before the review lock/reveal gate.
- Explicit reference review, automatic evaluation, a pre-revocation authorized reveal, and ordinary result browsing are separate authorization purposes and must be audited separately; no purpose may reveal a revoked body.
- Reference text must never enter the request rendered for the component under test.

## 7. Legacy v1 compatibility

Legacy v1 dataset/plan/run hashes remain readable under their original canonical serialization. The implementation must provide a version discriminator or equivalent compatibility path so that:

- v1 validation recomputes the old hash including `expected` exactly as before;
- v1 rows are never rewritten in place to v2 hashes;
- old plans/runs/reports continue to be auditable under the v1 interpretation;
- v1 `expected` is not inferred to be approved;
- new v2 plans cannot bind a legacy reference as approved without an explicit new reference revision and approval decision.

Persist immutable input revisions, input revision sample rows, immutable reference content revisions, append-only decisions, immutable reference sets/items, and a separate append-only `evaluation_reference_access_audit` table. The access audit records actor, purpose (`reference_review`, `automatic_evaluation`, or `manual_assessment`), operation ID, exact reference revision/hash, timestamp, and outcome; no body text is copied into the audit row. The migration must be additive and reversible according to the repository's migration/recovery rules. It must preserve existing rows, foreign-key ownership, and audit history on both SQLite and PostgreSQL.

## 8. Required API and UI behavior for the implementation phase

The implementation phase must add, at minimum:

- owner/project-scoped reference revision and reference-set metadata reads;
- explicit candidate creation/editing that produces a new revision;
- approval and rejection actions bound to revision/hash with append-only audit;
- revocation action bound to the approved revision/hash with append-only audit;
- plan create/freeze validation for the optional reference-set binding;
- result/evidence projections that distinguish `not_provided`, `candidate`, `approved`, `rejected`, and `revoked` without leaking unauthorized body text; Status is derived from append-only decisions plus reference-set snapshot; it is never mutated on the immutable content revision.
- exact-ID unknown-write reconciliation for every new write, with no replay of uncertain writes;
- explicit audited reveal only while the exact revision is not revoked; revocation permanently disables body reveal, including historical views.

No endpoint may infer approval from a non-null `expected`, a completed run, a successful collection, a quality check, or a prior v1 hash.

## 9. Migration and verification gates

Before DAT-02 is considered delivered, the implementation must provide regression coverage for:

1. legacy v1 hash byte compatibility;
2. v2 input revision sample rows exactly reproduce their pinned `input_hash` and remain addressable after later draft revisions;
3. input hash independence from reference text/status;
4. reference revision append-only behavior and immutable hashes;
5. approval binding to exact revision/hash;
6. revocation retains historical bindings/metrics while blocking new plans, runs, reassessment, recomputation, replay, and body display/reveal;
7. replacement reference requires a new approved revision/set;
8. denominator preservation when references are absent/unapproved/revoked;
9. no reference text in component requests;
10. no reference body/status in blind-review DTOs before reveal;
11. owner/project isolation and audit for every permitted reveal;
12. SQLite upgrade/downgrade/recovery and PostgreSQL migration parity;
13. API, frontend, and browser regressions for status rendering, stale snapshots, unknown writes, and explicit reconciliation.

Verification must separately record local focused tests, full Linux/Python 3.12 checks, Windows/platform checks, PostgreSQL parity, exact-SHA Actions, merge, deployment, and user acceptance. A green focused suite does not establish the other gates.

## 10. Non-goals

This contract does not implement:

- DAT-03B project archive, human candidate review, or dataset freeze UI;
- DAT-03C provider/Agent generation;
- automatic approval, automatic reveal, or automatic reassessment after revocation;
- deletion or rewriting of legacy data;
- production deployment or real target/model calls.

## 11. Acceptance decision requested

The approved decision is: **retain old plans, runs, and metrics as immutable history; after reference revocation, prohibit new runs and re-evaluation from that reference and stop ordinary reference-body display.**

Once this spec is reviewed and accepted, the implementation plan may be written and schema/API work may begin in a separate branch.