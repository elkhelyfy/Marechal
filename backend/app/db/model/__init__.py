from app.db.base import Base
from app.db.model.api_key import ApiKey
from app.db.model.chat import Chat, ChatMessage
from app.db.model.chunk import Chunk, ChunkRelation
from app.db.model.collection import Collection
from app.db.model.document import Document
from app.db.model.embedding_space import EmbeddingSpace
from app.db.model.environment import Environment
from app.db.model.evaluation import EvalQuestion, EvalRun, EvalSuite
from app.db.model.idempotency_key import IdempotencyKey
from app.db.model.job import Job, JobItem
from app.db.model.org_membership import OrgMembership
from app.db.model.organization import Organization
from app.db.model.parser import Parser
from app.db.model.query_log import QueryLog
from app.db.model.refresh_token import RefreshToken
from app.db.model.user import User

__all__ = [
    "ApiKey",
    "Base",
    "Chat",
    "ChatMessage",
    "Chunk",
    "ChunkRelation",
    "Collection",
    "Document",
    "EmbeddingSpace",
    "Environment",
    "EvalQuestion",
    "EvalRun",
    "EvalSuite",
    "IdempotencyKey",
    "Job",
    "JobItem",
    "OrgMembership",
    "Organization",
    "Parser",
    "QueryLog",
    "RefreshToken",
    "User",
]

RLS_TABLES: frozenset[str] = frozenset(
    {
        "chats",
        "chat_messages",
        "collections",
        "documents",
        "chunks",
        "chunk_relations",
        "embedding_spaces",
        "jobs",
        "job_items",
        "parsers",
        "eval_suites",
        "eval_questions",
        "eval_runs",
        "query_logs",
    }
)

MANAGEMENT_TABLES: frozenset[str] = frozenset(
    {
        "organizations",
        "environments",
        "users",
        "org_memberships",
        "api_keys",
        "idempotency_keys",
        "refresh_tokens",
    }
)
