"""Tiny dependency-free TF-IDF index used for lexical semantic similarity.

Swappable with Azure AI Search / embeddings via the same ``similarity`` interface.
"""

from __future__ import annotations

import math
import re
from collections import Counter

_STOP = set("""a an and are as at be by for from has have in is it of on or that the to was were will with
you your we our they their this these those i me my he she his her them who which what when where how
years year experience work worked working team strong good skills ability using use used""".split())
_TOKEN_RE = re.compile(r"[a-z][a-z0-9+#.]*")


def tokenize(text: str) -> list[str]:
    return [t.strip(".") for t in _TOKEN_RE.findall(text.lower()) if t not in _STOP and len(t) > 1]


class TfidfIndex:
    def __init__(self, docs: dict[str, str]):
        self.tf = {k: Counter(tokenize(v)) for k, v in docs.items()}
        n = max(1, len(docs))
        df: Counter[str] = Counter()
        for c in self.tf.values():
            df.update(c.keys())
        self.idf = {t: math.log((1 + n) / (1 + d)) + 1 for t, d in df.items()}
        self.vecs = {k: self._vec(c) for k, c in self.tf.items()}

    def _vec(self, counts: Counter[str]) -> dict[str, float]:
        v = {t: (1 + math.log(c)) * self.idf.get(t, 1.0) for t, c in counts.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}

    def similarity(self, query: str, doc_id: str) -> float:
        q = self._vec(Counter(tokenize(query)))
        d = self.vecs.get(doc_id, {})
        return sum(w * d.get(t, 0.0) for t, w in q.items())
