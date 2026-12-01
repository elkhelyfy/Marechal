from uuid import UUID

from fastapi import APIRouter

from app.api.deps import RequiresKeyScope, SessionDep, TenantDep
from app.api.mapping import job_detail_response
from app.core.permissions import KeyScope
from app.schemas.job import JobDetailResponse
from app.services import jobs as jobs_service

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get(
    "/{job_id}",
    response_model=JobDetailResponse,
    dependencies=[RequiresKeyScope(KeyScope.query)],
)
async def get_job(job_id: UUID, session: SessionDep, ctx: TenantDep) -> JobDetailResponse:
    job, items = await jobs_service.get_job(session, ctx, job_id=job_id)
    return job_detail_response(job, items)
