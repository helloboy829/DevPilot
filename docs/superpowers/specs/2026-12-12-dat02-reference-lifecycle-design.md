# DAT-02 Reference Lifecycle and Dual-Snapshot Contract

**Date:** 2026-12-12
**Status:** Design candidate for review; no schema or runtime implementation in this change
**Scope:** Optional reference/expected data, immutable input/reference snapshots, approval/revocation semantics, legacy hash compatibility, and authorization boundaries.

## 1. Goal

Introduce a versioned reference lifecycle without changing the meaning of already-frozen v1 datasets, plans, runs, reports, or evidence. New v2 data must distinguish the test input snapshot from the optional reference snapshot, prevent unapproved reference material from entering gold/reference metrics, and make revocation a durable append-only decision rather than a destructive edit.

This contract is a prerequisite for DAT-03B review, single-project archive, and explicit freeze. It does not implement those workflows.

## 2. Current implementation boundary

The current `evaluation_references` table stores one mutable `expected` value per dataset/sample pair. `dataset_hash()` includes `expected`; plan, performance-scenario, execution, evidence, result, registry, and export consumers validate or read that legacy shape. Existing v1 hash values are therefore compatibility artifacts and must not be recomputed in place.

The target contract below describes new v2 behavior. Until the v2 migration and consumers are delivered, the current source remains a candidate and is not a deployment or acceptance claim.

## 3. Terminology and status model

### 3.1 Input snapshot

An immutable version of the case inputs and provenance. Its canonical `input_hash` covers at least:

- case/sample ID;
- task type and input payload;
- source references;
- split/slice and other input-only labels required by the dataset contract.

It must not include reference text, reference status, reference revision, or reference hash.

### 3.2 Reference revision

An immutable revision for one case or a frozen reference set. A revision contains either an approved/proposed reference representation or an explicit `not_provided` state. Every content revision has a canonical content hash; changing text, source binding, or reference semantics creates a new revision and never overwrites an earlier revision.

The reference lifecycle is:

- `not_provided`: no reference body or content hash exists;
- `candidate`: body exists but is not eligible for gold/reference metrics;
- `approved`: a review decision binds this exact revision and content hash;
- `rejected`: this revision is explicitly rejected and is not eligible for gold/reference metrics.

Approval and rejection are append-only decisions. Revocation of a prior approval is also an append-only decision/event and does not mutate the approved revision or erase its historical decision.

### 3.3 Reference-set snapshot

A plan-bindable immutable projection of case IDs, reference revision IDs, statuses, and canonical hashes. Its `reference_set_hash` covers the case-to-revision/status bindings and hashes, not mutable current rows. A set may be absent when the plan does not require reference-based evaluation.

## 4. Dual-snapshot binding

A new v2 frozen dataset/plan/run binding contains:

1. the input dataset ID, revision, and `input_hash`;
2. an optional reference-set ID, revision, and `reference_set_hash`;
3. the existing request/component/plan identity and frozen denominator.

A plan that does not use reference-based metrics may omit the reference-set binding. A plan that declares a reference-dependent metric must bind a reference set and must validate that every required case has an `approved` reference at freeze time.

The frozen denominator is independent of reference availability. Missing, candidate, rejected, or revoked references must never silently remove cases from the denominator.

## 5. Approval and revocation semantics

### 5.1 Approval

Approval is scoped to an exact reference revision and content hash. It records the decision actor, timestamp, reason/decision metadata required by the review contract, and an integrity receipt. Editing the body, source, or canonicalization inputs creates a new `candidate` revision and does not preserve approval on the new revision.

Historical v1 `expected` rows without independent approval evidence are not automatically upgraded to `approved`. A migration may preserve them as legacy data or create an explicitly non-approved candidate representation, but it must not fabricate approval.

### 5.2 Revocation

Revocation creates an append-only event/decision tied to the exact previously approved revision/hash. It does not delete or rewrite the revision, approval event, dataset hash, plan, run, evidence, or already-produced metric projection.

After revocation:

- the revoked revision is not eligible for new plan creation, new run creation, new evaluation, or new reference-based metric computation;
- a new reference revision must be created and approved before it can be used again;
- historical plans, runs, evidence, and metrics retain their original revision/hash binding for audit and reproducibility;
- historical metadata may expose that a revoked revision was used, but ordinary result/evidence DTOs must not return the revoked reference body as a current usable answer;
- an explicitly authorized historical audit/reveal path may disclose the old body only under the separate reference-view authorization and audit contract; revocation alone does not grant disclosure.

No operation may silently re-evaluate an old run with the replacement reference. A replacement always creates a new reference-set snapshot and, where needed, a new plan/run/assessment revision.

## 6. Authorization and visibility

Reference body, status, and revision metadata are separate from ordinary input/case reads.

- Input loading and authorized execution may proceed without a reference when the frozen plan allows it.
- Reference-dependent metrics require an approved reference bound in the plan snapshot.
- A candidate, rejected, revoked, or absent reference cannot produce `PASS`; the metric is `UNAVAILABLE`, and the overall assessment is `BLOCKED` when that evidence is required by the frozen acceptance policy. If no reference-independent rule/rubric/manual evidence is required, the result is `NOT_EVALUATED` rather than an automatic failure or pass.
- Blind-review DTOs must not expose reference body, status, hash-derived answer clues, or a route that can be combined to infer the answer before the review lock/reveal gate.
- Explicit reference review, automatic evaluation, historical reveal, and ordinary result browsing are separate authorization purposes and must be audited separately.
- Reference text must never enter the request rendered for the component under test.

## 7. Legacy v1 compatibility

Legacy v1 dataset/plan/run hashes remain readable under their original canonical serialization. The implementation must provide a version discriminator or equivalent compatibility path so that:

- v1 validation recomputes the old hash including `expected` exactly as before;
- v1 rows are never rewritten in place to v2 hashes;
- old plans/runs/reports continue to be auditable under the v1 interpretation;
- v1 `expected` is not inferred to be approved;
- new v2 plans cannot bind a legacy reference as approved without an explicit new reference revision and approval decision.

The migration must be additive and reversible according to the repository's migration/recovery rules. It must preserve existing rows, foreign-key ownership, and audit history on both SQLite and PostgreSQL.

## 8. Required API and UI behavior for the implementation phase

The implementation phase must add, at minimum:

- owner/project-scoped reference revision and reference-set metadata reads;
- explicit candidate creation/editing that produces a new revision;
- approval and rejection actions bound to revision/hash with append-only audit;
- revocation action bound to the approved revision/hash with append-only audit;
- plan create/freeze validation for the optional reference-set binding;
- result/evidence projections that distinguish `not_provided`, `candidate`, `approved`, `rejected`, and `revoked` without leaking unauthorized body text;
- exact-ID unknown-write reconciliation for every new write, with no replay of uncertain writes;
- historical audit/reveal access as a separate, explicit authorization path.

No endpoint may infer approval from a non-null `expected`, a completed run, a successful collection, a quality check, or a prior v1 hash.

## 9. Migration and verification gates

Before DAT-02 is considered delivered, the implementation must provide regression coverage for:

1. legacy v1 hash byte compatibility;
2. input hash independence from reference text/status;
3. reference revision append-only behavior and immutable hashes;
4. approval binding to exact revision/hash;
5. revocation retaining historical bindings while blocking new use;
6. replacement reference requiring a new approved revision/set;
7. denominator preservation when references are absent/unapproved/revoked;
8. no reference text in component requests;
9. no reference body/status in blind-review DTOs before reveal;
10. owner/project isolation and separate reveal audit;
11. SQLite upgrade/downgrade/recovery and PostgreSQL migration parity;
12. API, frontend, and browser regressions for status rendering, stale snapshots, unknown writes, and explicit reconciliation.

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