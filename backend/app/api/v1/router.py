from fastapi import APIRouter

from app.api.v1 import collections, documents, jobs, query, search

data_router = APIRouter(prefix="/api/v1")
data_router.include_router(collections.router)
data_router.include_router(documents.router)
data_router.include_router(jobs.router)
data_router.include_router(query.router)
data_router.include_router(search.router)
