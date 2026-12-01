from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.deps import EnvScopeDep, Requires, SessionDep
from app.api.mapping import job_detail_response, job_response
from app.core.permissions import Permission
from app.db.enums import JobStatus
from app.schemas.job import JobDetailResponse, JobListResponse, JobResponse
from app.services import jobs as jobs_service
from app.services.jobs import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get(
    "",
    response_model=JobListResponse,
    dependencies=[Requires(Permission.job_read)],
)
async def list_jobs(
    session: SessionDep,
    scope: EnvScopeDep,
    status: Annotated[
        JobStatus | None,
        Query(description="Only jobs in this state. Omit for all."),
    ] = None,
    collection_id: Annotated[
        UUID | None,
        Query(description="Only jobs against this collection."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[
        UUID | None,
        Query(description="`next_cursor` from the previous page. Omit for the first."),
    ] = None,
) -> JobListResponse:
    jobs, next_cursor = await jobs_service.list_jobs(
        session,
        scope,
        status=status,
        collection_id=collection_id,
        limit=limit,
        cursor=cursor,
    )
    return JobListResponse(jobs=[job_response(j) for j in jobs], next_cursor=next_cursor)


@router.get(
    "/{job_id}",
    response_model=JobDetailResponse,
    dependencies=[Requires(Permission.job_read)],
)
async def get_job(job_id: UUID, session: SessionDep, scope: EnvScopeDep) -> JobDetailResponse:
    job, items = await jobs_service.get_job(session, scope, job_id=job_id)
    return job_detail_response(job, items)


@router.post(
    "/{job_id}/cancel",
    response_model=JobResponse,
    dependencies=[Requires(Permission.job_cancel)],
)
async def cancel_job(job_id: UUID, session: SessionDep, scope: EnvScopeDep) -> JobResponse:
    job = await jobs_service.cancel_job(session, scope, job_id=job_id)
    return job_response(job)
