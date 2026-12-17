"""Grouping similar ideas and picking the crowd's choice (V9, #77). Pure code, no I/O.

* `agglomerate`: average-linkage agglomerative clustering on cosine similarity. Two groups merge
  while the average similarity between their ideas is at least `min_similarity`; there is no
  "number of groups" to guess. Deterministic: ties go to the lowest index, and the caller passes
  ideas in a fixed order (oldest first).
* `rank_groups`: the winner is chosen by code, never by a model. Most **different people** first
  (one idea per person per round, so this is also the idea count today), then the larger group,
  then the group whose first idea came earliest, then the smallest idea id.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import numpy.typing as npt

# Average cosine similarity needed to join two groups. text-embedding-3-small puts paraphrases of
# one short idea around 0.7-0.85 and different ideas about the same scene around 0.4-0.55.
# Tune with real rounds (logged per round in the tick).
MIN_SIMILARITY = 0.55
REPRESENTATIVES = 5

Matrix = npt.NDArray[np.float64]


@dataclass(frozen=True)
class Idea:
    id: uuid.UUID
    user_id: uuid.UUID
    body: str
    created_at: datetime


@dataclass(frozen=True)
class Group:
    rank: int
    idea_ids: list[uuid.UUID]
    representative_ids: list[uuid.UUID]  # nearest the group's centre first
    unique_user_count: int
    idea_count: int


def agglomerate(vectors: Matrix, min_similarity: float = MIN_SIMILARITY) -> list[list[int]]:
    """Indices of each group, every group sorted, groups in order of their first index."""
    n = len(vectors)
    if n == 0:
        return []
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    unit = vectors / np.where(norms == 0, 1.0, norms)
    sim: Matrix = unit @ unit.T
    np.fill_diagonal(sim, -np.inf)
    sizes = np.ones(n)
    members: list[list[int]] = [[i] for i in range(n)]
    while n > 1:
        flat = int(np.argmax(sim))
        i, j = divmod(flat, n)
        if not sim[i, j] >= min_similarity:  # also stops on -inf (nothing left to merge)
            break
        i, j = min(i, j), max(i, j)
        # Lance-Williams update for average linkage: similarity to the merged group is the
        # size-weighted mean of the similarities to its two parts.
        merged = (sizes[i] * sim[i] + sizes[j] * sim[j]) / (sizes[i] + sizes[j])
        sim[i, :] = merged
        sim[:, i] = merged
        sim[i, i] = -np.inf
        sim[j, :] = -np.inf
        sim[:, j] = -np.inf
        sizes[i] += sizes[j]
        members[i].extend(members[j])
        members[j] = []
    return [sorted(m) for m in members if m]


def rank_groups(
    ideas: list[Idea], vectors: Matrix, groups: list[list[int]], k: int = REPRESENTATIVES
) -> list[Group]:
    """Groups ranked best first, each with up to `k` representative ideas."""
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    unit = vectors / np.where(norms == 0, 1.0, norms)
    scored = []
    for g in groups:
        centre = unit[g].mean(axis=0)
        closeness = unit[g] @ centre
        order = sorted(range(len(g)), key=lambda t: (-closeness[t], ideas[g[t]].created_at))
        members = [ideas[i] for i in g]
        key = (
            -len({m.user_id for m in members}),
            -len(members),
            min(m.created_at for m in members),
            min(str(m.id) for m in members),
        )
        scored.append((key, g, [ideas[g[t]].id for t in order[:k]]))
    scored.sort(key=lambda s: s[0])
    return [
        Group(
            rank=rank,
            idea_ids=[ideas[i].id for i in g],
            representative_ids=reps,
            unique_user_count=-key[0],
            idea_count=-key[1],
        )
        for rank, (key, g, reps) in enumerate(scored, start=1)
    ]
