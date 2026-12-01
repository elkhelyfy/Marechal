IGNORED_TABLES = frozenset({"alembic_version"})


def include_object(obj, name, type_, reflected, compare_to) -> bool:
    return not (type_ == "table" and name in IGNORED_TABLES)
