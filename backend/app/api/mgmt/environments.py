from fastapi import APIRouter

from app.api.deps import PrincipalDep, Requires, SessionDep
from app.core.permissions import Permission
from app.schemas.environment import EnvironmentListResponse, EnvironmentResponse
from app.services import environments as environments_service

router = APIRouter(prefix="/environments", tags=["environments"])


@router.get(
    "",
    response_model=EnvironmentListResponse,
    dependencies=[Requires(Permission.org_read)],
)
async def list_environments(
    session: SessionDep, principal: PrincipalDep
) -> EnvironmentListResponse:
    envs = await environments_service.list_environments(session, org_id=principal.org_id)
    return EnvironmentListResponse(
        environments=[
            EnvironmentResponse(id=e.id, kind=e.kind, created_at=e.created_at) for e in envs
        ]
    )
