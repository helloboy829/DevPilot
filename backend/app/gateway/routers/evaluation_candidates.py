"""Owner-scoped candidate metadata and explicitly authorized content APIs."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.evaluation.material_artifact_store import MaterialArtifactConflict, MaterialArtifactStorageError
from app.evaluation.material_candidate_repository import MaterialCandidateRepository
from app.evaluation.material_candidate_store import CandidateArtifactBinding, CandidateArtifactStoreError
from app.evaluation.material_candidates import CandidateBatchArchiveCreate, CandidateReviewDecisionCreate, CandidateRevisionCreate
from app.evaluation.material_parser import parse_material
from app.evaluation.repository import Conflict, NotFound
from app.gateway.authz import require_permission
from app.gateway.deps import get_optional_user_from_request
from app.gateway.private_route import PrivateValidationRoute
from app.gateway.routers.evaluation_materials import MATERIAL_PARSER_VERSION
from app.gateway.routers.evaluation_projects import _require_human

logger = logging.getLogger(__name__)
_JSON_ENVELOPE_OVERHEAD_BYTES = 128 * 1024


class CandidateContentOpen(BaseModel):
    operation_id: UUID
    open_content: Literal[True]


class CandidatePrivateRoute(PrivateValidationRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def bounded(request: Request):
            if request.method == "POST" and request.url.path.endswith("/candidates"):
                store = getattr(request.app.state, "evaluation_material_candidate_store", None)
                repo = getattr(request.app.state, "evaluation_material_candidate_repo", None)
                if store is None or repo is None:
                    raise HTTPException(503, "Encrypted material candidate storage is unavailable", headers={"Cache-Control": "private, no-store"})
                limit = getattr(store, "max_payload_bytes", 10 * 1024 * 1024) + _JSON_ENVELOPE_OVERHEAD_BYTES
                too_large = "Candidate request is too large"
            elif request.method == "POST" and request.url.path.endswith("/content"):
                limit = 4096
                too_large = "Content-open request is too large"
            elif request.method == "POST" and (request.url.path.endswith("/review-decisions") or request.url.path.endswith("/archive")):
                limit = 16384
                too_large = "Review or archive request is too large"
            else:
                return await handler(request)

            try:
                content_length = int(request.headers.get("content-length", "0"))
            except ValueError:
                raise HTTPException(400, "Invalid Content-Length", headers={"Cache-Control": "private, no-store"}) from None
            if content_length > limit:
                raise HTTPException(413, too_large, headers={"Cache-Control": "private, no-store"})
            chunks: list[bytes] = []
            size = 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, too_large, headers={"Cache-Control": "private, no-store"})
                chunks.append(chunk)
            request._body = b"".join(chunks)
            return await handler(request)

        return bounded


router = APIRouter(tags=["evaluation-material-candidates"], route_class=CandidatePrivateRoute)


async def _context(request: Request) -> tuple[str, MaterialCandidateRepository]:
    user = await get_optional_user_from_request(request)
    if user is None:
        raise HTTPException(401, "Authentication required")
    _require_human(request)
    if user.needs_setup:
        raise HTTPException(403, "Complete account initialization first")
    repo = getattr(request.app.state, "evaluation_material_candidate_repo", None)
    store = getattr(request.app.state, "evaluation_material_candidate_store", None)
    if repo is None or store is None:
        raise HTTPException(503, "Encrypted material candidate storage is unavailable")
    return str(user.id), repo


def _safe_metadata(value):
    # actor_id is an internal audit identity and currently equals the owner ID;
    # never serialize it through candidate metadata or receipt endpoints.
    return value.model_dump(mode="json", exclude={"actor_id"})


@router.post("/api/evaluation/material-batches/{batch_id}/components/{component_id}/candidates", status_code=201)
@require_permission("evaluation_projects", "write")
async def create_candidate(batch_id: str, component_id: str, request: Request):
    owner, repo = await _context(request)
    try:
        payload = CandidateRevisionCreate.model_validate_json(await request.body())
    except ValidationError:
        raise HTTPException(422, "Invalid request fields; submitted values are not echoed") from None
    material_repo = getattr(request.app.state, "evaluation_material_repo", None)
    source_store = getattr(request.app.state, "evaluation_material_store", None)
    if material_repo is None or source_store is None:
        raise HTTPException(503, "Material source storage is unavailable")
    try:
        await _validate_source_bindings(owner, batch_id, component_id, payload, material_repo, source_store)
        metadata = await repo.create_revision(owner, batch_id, component_id, payload, actor_id=owner)
        return _safe_metadata(metadata)
    except NotFound:
        raise HTTPException(404, "Material batch, component, or source attachment not found") from None
    except Conflict:
        raise HTTPException(409, "Candidate or source state conflicts with the current revision") from None
    except (CandidateArtifactStoreError, MaterialArtifactConflict):
        logger.warning("Candidate source or artifact integrity check failed; details suppressed")
        raise HTTPException(409, "Candidate source validation failed") from None
    except ValueError:
        raise HTTPException(422, "Candidate request or source mapping is invalid") from None
    except MaterialArtifactStorageError:
        logger.warning("Candidate source storage is unavailable; details suppressed")
        raise HTTPException(503, "Candidate source storage is unavailable") from None
    except SQLAlchemyError:
        logger.warning("Candidate metadata persistence failed; details suppressed")
        raise HTTPException(503, "Candidate state could not be confirmed; reconcile using the original operation ID") from None


async def _validate_source_bindings(owner, batch_id, component_id, payload, material_repo, source_store) -> None:
    for binding in payload.source_bindings:
        target = await material_repo.get_preview_target(owner, batch_id, binding.artifact_id)
        if target["artifact_status"] != "uploaded" or target["batch_status"] != "open":
            raise Conflict
        try:
            retention_until = datetime.fromisoformat(target["retention_until"].replace("Z", "+00:00"))
        except (TypeError, ValueError, AttributeError):
            raise Conflict from None
        if retention_until.tzinfo is None or retention_until.astimezone(UTC) <= datetime.now(UTC):
            raise Conflict
        if payload.retention_until.tzinfo is None or payload.retention_until.astimezone(UTC) > retention_until.astimezone(UTC):
            raise Conflict
        if binding.parser_version != MATERIAL_PARSER_VERSION:
            raise Conflict
        data = await asyncio.to_thread(source_store.read, target["storage_key"], expected_sha256=binding.artifact_sha256, expected_size_bytes=target["size_bytes"])
        if hashlib.sha256(data).hexdigest() != binding.artifact_sha256:
            raise Conflict
        parsed = await asyncio.to_thread(parse_material, target["file_name"], data)
        if parsed.status != "parsed":
            raise Conflict
        available = {json.dumps(block.source_location, sort_keys=True, separators=(",", ":")) for block in parsed.blocks}
        for location in binding.source_locations:
            if json.dumps(location, sort_keys=True, separators=(",", ":")) not in available:
                raise Conflict


@router.get("/api/evaluation/material-batches/{batch_id}/components/{component_id}/candidates")
@require_permission("evaluation_projects", "read")
async def list_candidates(batch_id: str, component_id: str, request: Request):
    owner, repo = await _context(request)
    try:
        inputs, references = await asyncio.gather(
            repo.list_revisions(owner, batch_id, component_id, "input"),
            repo.list_revisions(owner, batch_id, component_id, "reference"),
        )
        return {"input": [_safe_metadata(item) for item in inputs], "reference": [_safe_metadata(item) for item in references]}
    except NotFound:
        raise HTTPException(404, "Material batch or component not found") from None
    except SQLAlchemyError:
        logger.warning("Candidate metadata lookup failed; details suppressed")
        raise HTTPException(503, "Candidate metadata is unavailable") from None


@router.post("/api/evaluation/material-batches/{batch_id}/components/{component_id}/review-decisions", status_code=201)
@require_permission("evaluation_projects", "review")
async def create_candidate_review_decision(batch_id: str, component_id: str, request: Request):
    owner, repo = await _context(request)
    try:
        payload = CandidateReviewDecisionCreate.model_validate_json(await request.body())
        decision = await repo.record_review_decision(owner, batch_id, component_id, payload, actor_id=owner)
        return _safe_metadata(decision)
    except ValidationError:
        raise HTTPException(422, "Invalid review decision; submitted values are not echoed") from None
    except NotFound:
        raise HTTPException(404, "Material component, candidate or target project component not found") from None
    except Conflict:
        raise HTTPException(409, "Candidate or review revision changed; reload metadata before another explicit decision") from None
    except ValueError:
        raise HTTPException(422, "Invalid review decision") from None
    except SQLAlchemyError:
        logger.warning("Candidate review decision outcome is unknown; operation=%s", getattr(locals().get("payload"), "operation_id", "unknown"))
        raise HTTPException(503, "Review write outcome is unknown; reconcile the original operation ID and do not retry") from None


@router.get("/api/evaluation/material-batches/{batch_id}/components/{component_id}/review-decisions")
@require_permission("evaluation_projects", "review")
async def list_candidate_review_decisions(batch_id: str, component_id: str, request: Request):
    owner, repo = await _context(request)
    try:
        decisions = await repo.list_review_decisions(owner, batch_id, component_id)
        return {"decisions": [_safe_metadata(item) for item in decisions]}
    except NotFound:
        raise HTTPException(404, "Material batch or component not found") from None
    except SQLAlchemyError:
        logger.warning("Candidate review history lookup failed; details suppressed")
        raise HTTPException(503, "Review history is unavailable") from None


@router.post("/api/evaluation/material-batches/{batch_id}/archive", status_code=201)
@require_permission("evaluation_projects", "write")
async def archive_material_batch(batch_id: str, request: Request):
    owner, repo = await _context(request)
    try:
        payload = CandidateBatchArchiveCreate.model_validate_json(await request.body())
        receipt = await repo.archive_batch(owner, batch_id, payload, actor_id=owner)
        return _safe_metadata(receipt)
    except ValidationError:
        raise HTTPException(422, "Invalid archive request; submitted values are not echoed") from None
    except NotFound:
        raise HTTPException(404, "Material batch or project not found") from None
    except Conflict:
        raise HTTPException(409, "Batch is incomplete or has stale review, candidate, source, or project bindings; reload before deciding") from None
    except ValueError:
        raise HTTPException(422, "Invalid archive request") from None
    except SQLAlchemyError:
        logger.warning("Material batch archive outcome is unknown; operation=%s", getattr(locals().get("payload"), "operation_id", "unknown"))
        raise HTTPException(503, "Archive outcome is unknown; reconcile the original operation ID and do not retry") from None


@router.get("/api/evaluation/material-batches/build-operations/{operation_id}")
@require_permission("evaluation_projects", "read")
async def get_material_build_operation(operation_id: UUID, request: Request):
    owner, repo = await _context(request)
    try:
        return _safe_metadata(await repo.get_build_operation_receipt(owner, operation_id))
    except NotFound:
        raise HTTPException(404, "Build operation receipt not found") from None
    except Conflict:
        raise HTTPException(409, "Build operation receipt failed integrity verification") from None
    except SQLAlchemyError:
        logger.warning("Build operation lookup failed; details suppressed")
        raise HTTPException(503, "Build operation receipt is unavailable") from None


@router.get("/api/evaluation/material-batches/archive-operations/{operation_id}")
@require_permission("evaluation_projects", "read")
async def get_material_batch_archive_receipt(operation_id: UUID, request: Request):
    owner, repo = await _context(request)
    try:
        return _safe_metadata(await repo.get_batch_archive_receipt(owner, operation_id))
    except NotFound:
        raise HTTPException(404, "Archive receipt not found") from None
    except Conflict:
        raise HTTPException(409, "Archive receipt failed integrity verification") from None
    except SQLAlchemyError:
        logger.warning("Archive receipt lookup failed; details suppressed")
        raise HTTPException(503, "Archive receipt is unavailable") from None


@router.post("/api/evaluation/material-candidates/{revision_id}/content")
@require_permission("evaluation_projects", "read")
async def open_candidate_content(revision_id: str, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    owner, repo = await _context(request)
    try:
        payload = CandidateContentOpen.model_validate_json(await request.body())
    except ValidationError:
        raise HTTPException(422, "Invalid request fields; submitted values are not echoed", headers={"Cache-Control": "private, no-store"}) from None
    store = request.app.state.evaluation_material_candidate_store
    try:
        # record_content_open commits its transaction before returning. Never move
        # the decrypt above this durable one-shot fence.
        receipt = await repo.record_content_open(owner, revision_id, payload.operation_id, actor_id=owner)
        target = await repo.get_content_target(owner, revision_id)
        retention_until = datetime.fromisoformat(str(target.retention_until).replace("Z", "+00:00"))
        if retention_until.tzinfo is None or retention_until.astimezone(UTC) <= datetime.now(UTC):
            raise HTTPException(410, "Candidate retention period has expired; the operation is consumed", headers={"Cache-Control": "private, no-store"})
        binding = CandidateArtifactBinding(owner_id=owner, batch_id=target.batch_id, component_id=target.component_id, candidate_kind=target.candidate_kind, revision=target.revision)
        raw = await asyncio.to_thread(store.read, target.artifact_id, target.content_sha256, target.size_bytes, binding)
        document = await asyncio.to_thread(json.loads, raw)
        return {"operation_id": str(receipt.operation_id), **document}
    except NotFound:
        raise HTTPException(404, "Candidate revision or operation receipt not found") from None
    except Conflict:
        raise HTTPException(409, "Content-open operation is already consumed") from None
    except CandidateArtifactStoreError:
        logger.warning("Candidate content failed encrypted integrity validation; operation=%s", payload.operation_id)
        raise HTTPException(503, "Candidate content is unavailable; the operation is consumed and cannot replay") from None
    except (ValueError, json.JSONDecodeError):
        logger.warning("Candidate content structure is unavailable; operation=%s", payload.operation_id)
        raise HTTPException(503, "Candidate content is unavailable; the operation is consumed and cannot replay") from None
    except SQLAlchemyError:
        logger.warning("Candidate content receipt or metadata persistence failed; operation=%s", payload.operation_id)
        raise HTTPException(503, "Content-open outcome is unknown; reconcile the original operation ID and do not retry") from None


@router.get("/api/evaluation/material-candidates/operations/{operation_id}")
@require_permission("evaluation_projects", "read")
async def get_candidate_operation(operation_id: UUID, request: Request):
    owner, repo = await _context(request)
    try:
        return _safe_metadata(await repo.get_operation_receipt(owner, operation_id))
    except NotFound:
        raise HTTPException(404, "Candidate operation receipt not found") from None
    except SQLAlchemyError:
        logger.warning("Candidate operation receipt lookup failed; details suppressed")
        raise HTTPException(503, "Candidate operation receipt is unavailable") from None
