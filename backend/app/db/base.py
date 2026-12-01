from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid7

from sqlalchemy import MetaData, Text, text
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import DeclarativeBase, mapped_column

NAMING_CONVENTION = {
    "ix": "%(table_name)s_%(column_0_N_name)s_idx",
    "uq": "%(table_name)s_%(column_0_N_name)s_key",
    "fk": "%(table_name)s_%(column_0_N_name)s_fkey",
    "pk": "%(table_name)s_pkey",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    type_annotation_map = {
        str: Text,
        datetime: TIMESTAMP(timezone=True),
        dict[str, Any]: JSONB,
    }

    def __repr__(self) -> str:
        return f"<{type(self).__name__} id={getattr(self, 'id', None)}>"


Pk = Annotated[
    UUID,
    mapped_column(
        primary_key=True,
        default=uuid7,
        server_default=text("gen_random_uuid()"),
    ),
]

TenantId = Annotated[UUID, mapped_column()]

CreatedAt = Annotated[datetime, mapped_column(server_default=text("now()"))]

UpdatedAt = Annotated[
    datetime,
    mapped_column(server_default=text("now()"), onupdate=text("now()")),
]

JsonDict = Annotated[dict[str, Any], mapped_column(server_default=text("'{}'::jsonb"))]
