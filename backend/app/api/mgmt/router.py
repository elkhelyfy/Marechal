from fastapi import APIRouter

from app.api.mgmt import (
    api_keys,
    auth,
    chats,
    chunks,
    collections,
    documents,
    environments,
    ingest,
    jobs,
    members,
    query,
    search,
)

mgmt_router = APIRouter(prefix="/v1")
mgmt_router.include_router(auth.router)
mgmt_router.include_router(members.router)
mgmt_router.include_router(environments.router)
mgmt_router.include_router(api_keys.router)
mgmt_router.include_router(chats.router)
mgmt_router.include_router(chunks.router)
mgmt_router.include_router(collections.router)
mgmt_router.include_router(documents.router)
mgmt_router.include_router(ingest.router)
mgmt_router.include_router(jobs.router)
mgmt_router.include_router(query.router)
mgmt_router.include_router(search.router)
