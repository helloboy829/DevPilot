# DAT-03A Task 5 report — owner-scoped candidate APIs

Date: 2026-12-10
Worktree: `C:\Users\hasee\.codex\worktrees\dat03-design\DevPilot`
Task implementation base: `dbb4a68e8e9e95378af443dd2010b24973fe8281`; approved private-lookup plan clarification: `e9d01251de846894995ddbfb5b531d451e45063e`.

## Delivered

- Added owner-scoped create/list/content-open/operation-receipt routes and registered the router.
- Kept routes behind `evaluation_projects` read/write permission checks, authentication/setup checks, and the human-only boundary. Repository methods perform owner-scoped resource validation.
- Added bounded request reading: candidate creation is capped at the encrypted candidate-store payload maximum plus 128 KiB JSON envelope; content-open requests are capped at 4 KiB. Both return private/no-store errors.
- Candidate creation requires the strict `CandidateRevisionCreate` DTO, explicit `persist_content=true`, authorized source bindings, source attachment re-read, SHA-256/parser-version/locator checks, and repository transactional revalidation.
- Initialized `MaterialCandidateRepository` only after schema upgrade and only when the encrypted candidate store is configured.
- Added the approved private repository-only `get_content_target(owner, revision_id)` projection. It returns only artifact ID, AAD binding fields, content hash/size, and retention; it is owner scoped and is never serialized or logged.
- Content opening commits the one-shot receipt before querying the private target or decrypting. Decryption and JSON parsing run via `asyncio.to_thread`; failures after receipt consumption cannot replay content. Successful plaintext responses and all metadata/error responses are private/no-store.
- Added router and repository regression coverage for anonymous/internal callers, missing dependencies, body limits, create/list/reconcile, cross-owner hiding, invalid sources, explicit open consent, committed receipt-before-decrypt ordering, duplicate operation IDs, ciphertext tag/hash corruption, metadata redaction, and private target projection boundaries.

## Verification

From `backend/`:

- TDD red: the new private-target boundary test failed because the initial projection also included the revision row ID; after narrowing the projection to the approved fields, the regression passed.
- `uv run pytest tests/test_material_candidate_router.py tests/test_material_candidate_repository.py tests/test_material_intake.py tests/test_material_parser.py -q --tb=short --basetemp='..\\.pytest-tmp\\task5-router'` — **51 passed**.
- `uv run ruff check` on the six touched Python files — **passed**.
- `uv run ruff format --check` on the six touched Python files — **passed**.
- `git diff --check` — **passed**.

Full backend suite, Docker/services, private configuration/secrets, and push were not used/performed. Existing `.pytest-tmp/` was preserved; the isolated test base is `.pytest-tmp/task5-router/`.
## Review fix verification (2026-12-10)

- **Privacy finding fixed:** candidate response projection now excludes `actor_id`; actor UUID remains internal persistence/audit data. Router regressions assert the real fixture UUID and `actor_id` are absent from candidate create, list, candidate-create receipt, and content-open receipt responses.
- Added cross-owner operation-receipt lookup regression (404) and setup-required human denial regression (403).
- Added expired candidate retention content-open test: receipt is consumed first, request returns 410 without content, same operation replay returns 409, and metadata receipt remains content-free.
- TDD RED: the strengthened response redaction test failed against the previous route because serialized `actor_id` exposed the owner UUID; after the route projection change, it passed.
- Final focused router/repository/intake/parser suite after formatting: **52 passed**.
- Ruff check passed; Ruff format check: **5 files already formatted**; `git diff --check` passed.
- Permission-test scope: the repo’s human membership contract grants evaluation project read/write to every initialized human; no valid ordinary-human “missing permission” case exists. The tests exercise anonymous/internal/setup-required denial, while owner/project scope is enforced in repository/API tests.
- Full suite, PostgreSQL, push and deployment remain unverified for this review fix.
