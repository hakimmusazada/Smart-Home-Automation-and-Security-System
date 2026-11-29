from typing import Dict, List, Tuple
import numpy as np


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    # safe cosine similarity, expects 1-D arrays
    if a is None or b is None:
        return 0.0
    a = np.asarray(a, dtype=np.float32).reshape(-1)
    b = np.asarray(b, dtype=np.float32).reshape(-1)
    if a.size == 0 or b.size == 0 or a.size != b.size:
        return 0.0
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def score_against_person(query: np.ndarray, embeddings: List[np.ndarray], top_k: int = 3) -> float:
    """Compute average of top_k cosine similarities between query and a list of embeddings."""
    if len(embeddings) == 0:
        return 0.0
    sims = [cosine_similarity(query, e) for e in embeddings]
    sims_sorted = sorted(sims, reverse=True)
    k = min(top_k, len(sims_sorted))
    return float(sum(sims_sorted[:k]) / k)


def match(query: np.ndarray, db_embeddings: Dict[int, List[np.ndarray]], top_k: int = 3) -> List[Tuple[int, float]]:
    """Return list of (person_id, score) sorted by score desc."""
    scores = []
    for pid, embs in db_embeddings.items():
        s = score_against_person(query, embs, top_k=top_k)
        scores.append((pid, s))
    scores.sort(key=lambda x: x[1], reverse=True)
    return scores
