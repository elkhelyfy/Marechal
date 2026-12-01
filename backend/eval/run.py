from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID

import yaml
from rich.console import Console
from rich.table import Table
from sqlalchemy import select

from app.clients import pg
from app.core.permissions import Permission
from app.core.scope import EnvScope
from app.core.sessions import AuthPrincipal
from app.db.enums import EnvironmentKind, MembershipRole
from app.db.model.environment import Environment
from app.db.model.organization import Organization
from app.db.session import management_session, tenant_session
from app.services import query as query_service

EVAL_DIR = Path(__file__).parent
QUESTIONS_PATH = EVAL_DIR / "questions.yaml"
BASELINE_PATH = EVAL_DIR / "baseline.json"

_PLACEHOLDERS = ("REPLACE ME", "استبدل هذا")

REGRESSION_TOLERANCE = 0.02

console = Console()


@dataclass
class Question:
    id: str
    question: str
    kind: str
    expects: dict = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)

    @property
    def is_unanswerable(self) -> bool:
        return self.kind == "unanswerable"


@dataclass
class Answer:
    text: str
    refused: bool
    sources: list[str] = field(default_factory=list)
    top_score: float | None = None


@dataclass
class Result:
    question: Question
    answer: Answer
    passed: bool
    reason: str


def load_questions(path: Path = QUESTIONS_PATH) -> list[Question]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    questions = [Question(**q) for q in data.get("questions", [])]
    if not questions:
        raise SystemExit(f"No questions found in {path}")

    unedited = [q.id for q in questions if any(marker in q.question for marker in _PLACEHOLDERS)]
    if unedited:
        raise SystemExit(
            f"{len(unedited)} question(s) in {path.name} are still template placeholders "
            f"({', '.join(unedited)}).\n"
            "Replace them with real questions about your indexed corpus first — scoring "
            "the placeholders measures nothing and a baseline written from them is worse "
            "than no baseline."
        )
    return questions


async def resolve_scope() -> tuple[EnvScope, str]:
    collection = os.getenv("EVAL_COLLECTION", "").strip()
    if not collection:
        raise SystemExit(
            "EVAL_COLLECTION is not set. Point the eval at an indexed collection:\n"
            "  EVAL_COLLECTION=my_collection make eval"
        )

    kind_name = os.getenv("EVAL_ENVIRONMENT", "development").strip()
    try:
        kind = EnvironmentKind(kind_name)
    except ValueError:
        valid = ", ".join(k.value for k in EnvironmentKind)
        raise SystemExit(f"EVAL_ENVIRONMENT={kind_name!r} is not one of: {valid}") from None

    wanted_org = os.getenv("EVAL_ORG", "").strip()

    async with management_session() as session:
        stmt = select(Organization)
        if wanted_org:
            stmt = stmt.where(Organization.name == wanted_org)
        orgs = (await session.execute(stmt)).scalars().all()

        if not orgs:
            raise SystemExit(
                f"No organization named {wanted_org!r} found."
                if wanted_org
                else "No organizations in the database. Provision one before running the eval."
            )
        if len(orgs) > 1:
            names = ", ".join(sorted(o.name for o in orgs))
            raise SystemExit(f"{len(orgs)} organizations found. Set EVAL_ORG to one of: {names}")
        org = orgs[0]

        env = (
            await session.execute(
                select(Environment).where(
                    Environment.org_id == org.id,
                    Environment.kind == kind,
                )
            )
        ).scalar_one_or_none()
        if env is None:
            raise SystemExit(f"Organization {org.name!r} has no {kind.value} environment.")

    console.print(
        f"  org [bold]{org.name}[/bold] / {kind.value} / collection [bold]{collection}[/bold]"
    )
    return EnvScope(
        org_id=org.id, env_id=env.id, kind=kind, principal=_principal(org.id)
    ), collection


def _principal(org_id: UUID) -> AuthPrincipal:
    return AuthPrincipal(
        user_id=UUID(int=0),
        email="eval@localhost",
        org_id=org_id,
        role=MembershipRole.owner,
        permissions=frozenset(Permission),
        must_change_password=False,
    )


async def answer_question(q: Question, scope: EnvScope, collection: str) -> Answer:
    async with tenant_session(scope.env_id) as session:
        result = await query_service.query(
            session,
            scope,
            collection_name=collection,
            question=q.question,
            do_generate=True,
            use_cache=False,
        )

    return Answer(
        text=result.answer or "",
        refused=result.refused,
        sources=[citation.filename for citation in result.citations],
        top_score=result.sources[0].score if result.sources else None,
    )


def score(q: Question, a: Answer) -> Result:
    if q.is_unanswerable:
        if a.refused:
            return Result(q, a, True, "correctly refused")
        return Result(q, a, False, "ANSWERED an unanswerable question")

    if a.refused:
        return Result(q, a, False, "refused an answerable question")

    haystack = a.text.lower()
    missing = [m for m in q.expects.get("mentions", []) if m.lower() not in haystack]
    if missing:
        return Result(q, a, False, f"missing: {', '.join(missing)}")

    wanted_source = q.expects.get("source_contains")
    if wanted_source and not any(wanted_source.lower() in s.lower() for s in a.sources):
        return Result(q, a, False, f"cited {a.sources or '[]'}, expected {wanted_source}")

    return Result(q, a, True, "ok")


def summarize(results: list[Result]) -> dict[str, float]:
    answerable = [r for r in results if not r.question.is_unanswerable]
    unanswerable = [r for r in results if r.question.is_unanswerable]

    def rate(rs: list[Result]) -> float:
        return sum(r.passed for r in rs) / len(rs) if rs else 0.0

    return {
        "answer_accuracy": round(rate(answerable), 4),
        "refusal_accuracy": round(rate(unanswerable), 4),
        "overall": round(rate(results), 4),
        "n_answerable": len(answerable),
        "n_unanswerable": len(unanswerable),
    }


def report(results: list[Result], scores: dict[str, float]) -> None:
    table = Table(title="Eval results", header_style="bold")
    table.add_column("id")
    table.add_column("kind")
    table.add_column("result")
    table.add_column("detail", overflow="fold")

    for r in results:
        table.add_row(
            r.question.id,
            r.question.kind,
            "[green]PASS[/green]" if r.passed else "[red]FAIL[/red]",
            r.reason,
        )
    console.print(table)

    console.print(
        f"\n  answerable   {scores['answer_accuracy']:.1%}  ({scores['n_answerable']} q)"
        f"\n  unanswerable {scores['refusal_accuracy']:.1%}  ({scores['n_unanswerable']} q)"
        f"\n  overall      {scores['overall']:.1%}\n"
    )


def compare_to_baseline(scores: dict[str, float]) -> int:
    if not BASELINE_PATH.exists():
        console.print("[yellow]No baseline. Run --write-baseline to record one.[/yellow]")
        return 0

    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    regressed = False
    for metric in ("answer_accuracy", "refusal_accuracy"):
        before, after = baseline.get(metric, 0.0), scores[metric]
        delta = after - before
        if delta < -REGRESSION_TOLERANCE:
            console.print(
                f"[red]REGRESSION[/red] {metric}: {before:.1%} -> {after:.1%} ({delta:+.1%})"
            )
            regressed = True
        else:
            console.print(f"  {metric}: {before:.1%} -> {after:.1%} ({delta:+.1%})")

    if regressed:
        console.print(
            "\n[red]Blocked.[/red] Fix the regression, or accept it deliberately "
            "with --write-baseline."
        )
        return 1
    return 0


async def main() -> int:
    parser = argparse.ArgumentParser(prog="eval.run")
    parser.add_argument("--write-baseline", action="store_true", help="accept current scores")
    parser.add_argument(
        "--fail-under-baseline",
        action="store_true",
        help="exit non-zero on regression (pre-push hook)",
    )
    args = parser.parse_args()

    questions = load_questions()
    scope, collection = await resolve_scope()
    console.print(f"  running {len(questions)} questions...\n")

    results = []
    try:
        for q in questions:
            results.append(score(q, await answer_question(q, scope, collection)))
            console.print(
                f"  [dim]{q.id}[/dim] "
                + ("[green]PASS[/green]" if results[-1].passed else "[red]FAIL[/red]")
            )
    finally:
        await pg.dispose()

    console.print()
    scores = summarize(results)
    report(results, scores)

    if args.write_baseline:
        BASELINE_PATH.write_text(json.dumps(scores, indent=2) + "\n", encoding="utf-8")
        console.print(f"[green]Baseline written to {BASELINE_PATH}[/green]")
        return 0

    if args.fail_under_baseline:
        return compare_to_baseline(scores)

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
