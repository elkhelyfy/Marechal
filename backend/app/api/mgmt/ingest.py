from fastapi import APIRouter
from sse_starlette.sse import EventSourceResponse

from app.api.deps import EnvScopeDep, Requires, SessionDep
from app.core.permissions import Permission
from app.events.stream import document_events
from app.schemas.ingest import ActiveDocument, IngestActivityResponse, WorkerStatusResponse
from app.services import ingestion as ingestion_service

router = APIRouter(prefix="/ingest", tags=["ingest"])


@router.get(
    "/activity",
    response_model=IngestActivityResponse,
    dependencies=[Requires(Permission.document_read)],
)
async def get_activity(session: SessionDep, scope: EnvScopeDep) -> IngestActivityResponse:
    rows = await ingestion_service.list_active_documents(session, scope)
    status = await ingestion_service.worker_status()

    return IngestActivityResponse(
        documents=[
            ActiveDocument(
                id=document.id,
                collection_name=collection_name,
                filename=document.filename,
                status=document.status,
                processing_type=document.processing_type,
                created_at=document.created_at,
            )
            for document, collection_name in rows
        ],
        worker=WorkerStatusResponse(
            alive=status.alive,
            reachable=status.reachable,
            queue_depth=status.queue_depth,
            detail=status.detail,
        ),
    )


@router.get(
    "/events",
    dependencies=[Requires(Permission.document_read)],
    response_class=EventSourceResponse,
)
async def stream_events(scope: EnvScopeDep) -> EventSourceResponse:
    return EventSourceResponse(
        document_events(scope.env_id),
        ping=None,
        headers={
            "X-Accel-Buffering": "no",
            "Cache-Control": "no-cache",
        },
    )
