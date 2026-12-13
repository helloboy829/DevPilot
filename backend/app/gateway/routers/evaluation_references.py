from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.evaluation.references import ReferenceContentInput, ReferenceSourceDTO
from app.evaluation.repository import Conflict, NotFound
from app.gateway.authz import _is_internal_caller, require_permission
from app.gateway.deps import get_optional_user_from_request
from app.gateway.routers.evaluation_projects import BoundedDataRoute

router = APIRouter(prefix="/api/evaluation/projects", tags=["evaluation-references"], route_class=BoundedDataRoute)


class _StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class InputSnapshotFreezeBody(_StrictBody):
    revision: int = Field(ge=1)
    input_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    operation_id: str = Field(pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$")


class ReferenceCreateBody(_StrictBody):
    input_revision_id: str = Field(min_length=1, max_length=64)
    sample_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    operation_id: str = Field(pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$")
    content: ReferenceContentInput
    source: ReferenceSourceDTO


class ReferenceReplaceBody(_StrictBody):
    expected_previous_revision: int = Field(ge=1)
    operation_id: str = Field(pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$")
    content: ReferenceContentInput
    source: ReferenceSourceDTO


class DecisionBody(_StrictBody):
    expected_revision: int = Field(ge=0)
    decision: Literal["approved", "rejected", "revoked"]
    reason: str = Field(min_length=1, max_length=1000)
    operation_id: str = Field(pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$")


class RevealBody(_StrictBody):
    purpose: Literal["reference_review", "automatic_evaluation", "manual_assessment"]
    operation_id: str = Field(pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$")


class ReferenceSetCreateBody(_StrictBody):
    input_revision_id: str = Field(min_length=1, max_length=64)
    required_sample_ids: list[str] = Field(min_length=1, max_length=500)
    operation_id: str = Field(pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$")


async def _context(request: Request):
    user = await get_optional_user_from_request(request)
    if user is None:
        raise HTTPException(401, "Authentication required")
    if _is_internal_caller(request, user):
        raise HTTPException(403, "Internal agents cannot access reference lifecycle operations")
    repo = getattr(request.app.state, "evaluation_reference_repo", None)
    if repo is None:
        raise HTTPException(503, "Reference lifecycle storage is unavailable", headers={"Cache-Control": "private, no-store"})
    return str(user.id), repo


def _safe_dict(value):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {key: _safe_dict(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_safe_dict(item) for item in value]
    return value


def _headers():
    return {"Cache-Control": "private, no-store", "Pragma": "no-cache", "Vary": "Cookie"}


def _not_found():
    raise HTTPException(404, "Reference resource not found", headers=_headers()) from None


async def _resolve(operation):
    try:
        return await operation
    except NotFound:
        _not_found()
    except Conflict:
        raise HTTPException(409, "Reference resource changed or is not eligible; inspect state before any further operation", headers=_headers()) from None
    except (ValueError, ValidationError):
        raise HTTPException(422, "Invalid reference lifecycle request", headers=_headers()) from None


@router.post("/{project_id}/datasets/{dataset_id}/input-revisions")
@require_permission("evaluation_projects", "write")
async def freeze_input_revision(project_id: str, dataset_id: str, payload: InputSnapshotFreezeBody, request: Request):
    owner, reference_repo = await _context(request)
    dataset_repo = getattr(request.app.state, "evaluation_repo", None)
    if dataset_repo is None:
        raise HTTPException(503, "Persistent evaluation database is unavailable", headers=_headers())
    snapshot = await _resolve(dataset_repo.freeze_input_snapshot(owner, project_id, dataset_id, payload.revision, payload.input_hash, payload.operation_id))
    receipt = await _resolve(reference_repo.get_operation_receipt(owner, project_id, payload.operation_id))
    if receipt is None or receipt.resource_id != snapshot["id"]:
        raise HTTPException(503, "Input snapshot write outcome is unknown; reconcile only this operation ID", headers=_headers())
    return JSONResponse({"input_revision": _safe_dict(snapshot), "operation": _safe_dict(receipt)}, headers=_headers())


@router.get("/{project_id}/datasets/{dataset_id}/input-revisions")
@require_permission("evaluation_projects", "read")
async def list_input_revisions(project_id: str, dataset_id: str, request: Request):
    owner, _reference_repo = await _context(request)
    dataset_repo = getattr(request.app.state, "evaluation_repo", None)
    if dataset_repo is None:
        raise HTTPException(503, "Persistent evaluation database is unavailable", headers=_headers())
    revisions = await _resolve(dataset_repo.list_input_snapshots(owner, project_id, dataset_id))
    return JSONResponse({"input_revisions": _safe_dict(revisions)}, headers=_headers())


@router.get("/{project_id}/input-revisions/{input_revision_id}/samples")
@require_permission("evaluation_projects", "read")
async def list_input_snapshot_samples(project_id: str, input_revision_id: str, request: Request):
    owner, repo = await _context(request)
    sample_ids = await _resolve(repo.list_input_snapshot_sample_ids(owner, project_id, input_revision_id))
    return JSONResponse({"sample_ids": list(sample_ids)}, headers=_headers())


@router.get("/{project_id}/reference-revisions")
@require_permission("evaluation_projects", "read")
async def list_reference_revisions(project_id: str, request: Request, input_revision_id: str | None = Query(default=None, max_length=64)):
    owner, repo = await _context(request)
    references = await _resolve(repo.list_reference_metadata(owner, project_id, input_revision_id))
    return JSONResponse({"references": _safe_dict(references)}, headers=_headers())


@router.get("/{project_id}/reference-revisions/{revision_id}")
@require_permission("evaluation_projects", "read")
async def get_reference_revision(project_id: str, revision_id: str, request: Request):
    owner, repo = await _context(request)
    reference = await _resolve(repo.get_reference_metadata(owner, project_id, revision_id))
    return JSONResponse({"reference": _safe_dict(reference)}, headers=_headers())


@router.get("/{project_id}/reference-operations/{operation_id}")
@require_permission("evaluation_projects", "read")
async def get_reference_operation(project_id: str, operation_id: UUID, request: Request):
    owner, repo = await _context(request)
    receipt = await _resolve(repo.get_operation_receipt(owner, project_id, str(operation_id)))
    if receipt is None:
        dataset_repo = getattr(request.app.state, "evaluation_repo", None)
        recovered = await _resolve(dataset_repo.get_input_snapshot_by_operation_id(owner, project_id, str(operation_id))) if dataset_repo is not None else None
        if recovered is None:
            return JSONResponse({"status": "unknown", "operation_id": str(operation_id)}, headers=_headers())
        if recovered.get("status") == "unresolved":
            return JSONResponse({"status": "unresolved", "operation": {"operation_id": str(operation_id), "operation_kind": "input_snapshot_freeze", "resource_id": recovered["id"]}}, status_code=202, headers=_headers())
        return JSONResponse(
            {"status": "committed", "operation": {"operation_id": str(operation_id), "operation_kind": "input_snapshot_freeze", "resource_id": recovered["id"], "resource_sha256": recovered["input_hash"]}}, headers=_headers()
        )
    status = "unresolved" if receipt.outcome == "unresolved" else "committed"
    return JSONResponse({"status": status, "operation": _safe_dict(receipt)}, headers=_headers())


@router.post("/{project_id}/reference-revisions")
@require_permission("evaluation_projects", "write")
async def create_reference_revision(project_id: str, payload: ReferenceCreateBody, request: Request):
    owner, repo = await _context(request)
    created = await _resolve(
        repo.create_reference_candidate(
            owner,
            project_id,
            payload.input_revision_id,
            payload.sample_id,
            str(payload.operation_id),
            payload.content,
            payload.source,
        )
    )
    receipt = await _resolve(repo.get_operation_receipt(owner, project_id, str(payload.operation_id)))
    return JSONResponse({"reference": _safe_dict(created), "operation": _safe_dict(receipt)}, headers=_headers())


@router.post("/{project_id}/reference-revisions/{revision_id}/revisions")
@require_permission("evaluation_projects", "write")
async def replace_reference_revision(project_id: str, revision_id: str, payload: ReferenceReplaceBody, request: Request):
    owner, repo = await _context(request)
    created = await _resolve(
        repo.replace_reference_candidate(
            owner,
            project_id,
            revision_id,
            payload.expected_previous_revision,
            payload.operation_id,
            payload.content,
            payload.source,
        )
    )
    receipt = await _resolve(repo.get_operation_receipt(owner, project_id, payload.operation_id))
    return JSONResponse({"reference": _safe_dict(created), "operation": _safe_dict(receipt)}, headers=_headers())


@router.post("/{project_id}/reference-revisions/{revision_id}/decisions")
@require_permission("evaluation_projects", "review")
async def record_reference_decision(project_id: str, revision_id: str, payload: DecisionBody, request: Request):
    owner, repo = await _context(request)
    decision = await _resolve(
        repo.record_reference_decision(
            owner,
            project_id,
            revision_id,
            payload.expected_revision,
            payload.decision,
            payload.reason,
            str(payload.operation_id),
        )
    )
    reference = await _resolve(repo.get_reference_metadata(owner, project_id, revision_id))
    receipt = await _resolve(repo.get_operation_receipt(owner, project_id, str(payload.operation_id)))
    return JSONResponse({"decision": _safe_dict(decision), "reference": _safe_dict(reference), "operation": _safe_dict(receipt)}, headers=_headers())


@router.post("/{project_id}/reference-revisions/{revision_id}/reveal")
@require_permission("evaluation_projects", "review")
async def reveal_reference_body(project_id: str, revision_id: str, payload: RevealBody, request: Request):
    owner, repo = await _context(request)
    try:
        body = await repo.read_reference_body(owner, project_id, revision_id, payload.purpose, str(payload.operation_id))
    except NotFound:
        _not_found()
    except Conflict:
        # A revoked body is deliberately indistinguishable from an unavailable artifact.
        _not_found()
    except (ValueError, ValidationError):
        raise HTTPException(422, "Invalid reference access request", headers=_headers()) from None
    return JSONResponse({"reference_revision_id": revision_id, "body": body}, headers=_headers())


@router.get("/{project_id}/input-revisions/{input_revision_id}/reference-sets")
@require_permission("evaluation_projects", "read")
async def list_reference_sets(project_id: str, input_revision_id: str, request: Request):
    owner, repo = await _context(request)
    reference_sets = await _resolve(repo.list_reference_sets(owner, project_id, input_revision_id))
    return JSONResponse({"reference_sets": _safe_dict(reference_sets)}, headers=_headers())


@router.post("/{project_id}/reference-sets")
@require_permission("evaluation_projects", "write")
async def create_reference_set(project_id: str, payload: ReferenceSetCreateBody, request: Request):
    owner, repo = await _context(request)
    reference_set = await _resolve(repo.build_reference_set(owner, project_id, payload.input_revision_id, tuple(payload.required_sample_ids), str(payload.operation_id)))
    receipt = await _resolve(repo.get_operation_receipt(owner, project_id, str(payload.operation_id)))
    return JSONResponse({"reference_set": _safe_dict(reference_set), "operation": _safe_dict(receipt)}, headers=_headers())


@router.get("/{project_id}/reference-sets/{reference_set_id}")
@require_permission("evaluation_projects", "read")
async def get_reference_set(project_id: str, reference_set_id: str, request: Request):
    owner, repo = await _context(request)
    reference_set = await _resolve(repo.get_reference_set(owner, project_id, reference_set_id))
    return JSONResponse({"reference_set": _safe_dict(reference_set)}, headers=_headers())
