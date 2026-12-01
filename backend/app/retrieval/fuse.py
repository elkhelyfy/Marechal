from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from app.core.config import settings

_ARMS: tuple[str, ...] = ("dense", "lexical", "image")

_UNRANKED = 1 << 30


@dataclass(frozen=True, slots=True)
class FusedHit:
    chunk_id: UUID
    score: float
    dense_rank: int | None
    lexical_rank: int | None
    image_rank: int | None = None

    @property
    def in_both(self) -> bool:
        return self.dense_rank is not None and self.lexical_rank is not None

    @property
    def arms(self) -> int:
        return sum(
            1 for r in (self.dense_rank, self.lexical_rank, self.image_rank) if r is not None
        )


def reciprocal_rank_fusion(
    *ranked_lists: list[UUID],
    weights: Sequence[float] | None = None,
    k: int | None = None,
    limit: int | None = None,
) -> list[FusedHit]:
    rrf_k = k if k is not None else settings.rrf_k

    if weights is None:
        weights = (1.0,) * len(ranked_lists)
    elif len(weights) != len(ranked_lists):
        raise ValueError(
            f"got {len(weights)} weights for {len(ranked_lists)} ranked lists; "
            "they must correspond one to one"
        )

    scores: dict[UUID, float] = defaultdict(float)
    ranks: dict[UUID, list[int | None]] = defaultdict(lambda: [None] * len(_ARMS))

    for list_position, ids in enumerate(ranked_lists):
        weight = weights[list_position]
        seen: set[UUID] = set()
        for rank, chunk_id in enumerate(ids, start=1):
            if chunk_id in seen:
                continue
            seen.add(chunk_id)
            scores[chunk_id] += weight / (rrf_k + rank)
            if list_position < len(_ARMS):
                ranks[chunk_id][list_position] = rank

    hits = [
        FusedHit(
            chunk_id=chunk_id,
            score=score,
            dense_rank=ranks[chunk_id][0],
            lexical_rank=ranks[chunk_id][1],
            image_rank=ranks[chunk_id][2],
        )
        for chunk_id, score in scores.items()
    ]

    hits.sort(
        key=lambda hit: (
            -hit.score,
            min(
                (r for r in (hit.dense_rank, hit.lexical_rank, hit.image_rank) if r is not None),
                default=_UNRANKED,
            ),
            hit.chunk_id.bytes,
        )
    )
    return hits[:limit] if limit is not None else hits
