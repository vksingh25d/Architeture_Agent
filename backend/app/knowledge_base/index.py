"""Standards knowledge base for RAG: chunking, hybrid (keyword + vector) retrieval, metadata filtering and citations.

Local: in-memory BM25 + hashed bag-of-words vectors (MOCK embeddings) with reciprocal-rank fusion.
Azure: Azure AI Search hybrid query with semantic ranker and OData filters on the same metadata fields."""

import asyncio
import functools
import hashlib
import math
import re
from dataclasses import dataclass, field
from datetime import date

from app.core.config import get_settings
from app.core.versioning import version_key

_WORD = re.compile(r"[a-z0-9][a-z0-9.\-]+")
DIM = 256


def tokenize(text: str) -> list[str]:
    return _WORD.findall(text.lower())


PACK_PARAGRAPHS_ABOVE = 200
SEARCHABLE = "approved"


def chunk_text(text: str, max_words: int = 120, overlap: int = 20) -> list[str]:
    """One chunk per paragraph, long paragraphs split with overlap. A long document's short paragraphs are packed together up to max_words,
    so a large upload yields thousands of chunks instead of one per heading or table cell."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    pack = len(paragraphs) > PACK_PARAGRAPHS_ABOVE
    chunks: list[str] = []
    packed: list[str] = []
    packed_words = 0
    for para in paragraphs:
        words = para.split()
        if pack and len(words) <= max_words:
            if packed and packed_words + len(words) > max_words:
                chunks.append("\n\n".join(packed))
                packed, packed_words = [], 0
            packed.append(para)
            packed_words += len(words)
            continue
        if packed:
            chunks.append("\n\n".join(packed))
            packed, packed_words = [], 0
        if len(words) <= max_words:
            chunks.append(para)
            continue
        for start in range(0, len(words), max_words - overlap):
            chunks.append(" ".join(words[start : start + max_words]))
    if packed:
        chunks.append("\n\n".join(packed))
    return chunks


@functools.lru_cache(maxsize=65536)
def _bucket(token: str) -> tuple[int, float]:
    h = int(hashlib.md5(token.encode(), usedforsecurity=False).hexdigest(), 16)
    return h % DIM, 1.0 if (h >> 8) % 2 else -1.0


def mock_embedding(text: str) -> list[float]:
    acc: dict[int, float] = {}
    for tok in tokenize(text):
        bucket, sign = _bucket(tok)
        acc[bucket] = acc.get(bucket, 0.0) + sign
    norm = math.sqrt(sum(acc[b] * acc[b] for b in sorted(acc))) or 1.0
    vec = [0.0] * DIM
    for bucket, value in acc.items():
        vec[bucket] = value / norm
    return vec


@dataclass
class Chunk:
    chunk_id: str
    standard_id: str
    standard_name: str
    domain: str
    version: str
    effective_date: date
    approval_status: str
    text: str
    section: str = ""
    vector: list[float] = field(default_factory=list)
    tokens: list[str] = field(default_factory=list)


@dataclass
class Hit:
    chunk: Chunk
    score: float
    keyword_rank: int | None
    vector_rank: int | None

    def citation(self) -> str:
        return f"{self.chunk.standard_id} v{self.chunk.version} §{self.chunk.section or self.chunk.chunk_id}"


class LocalHybridIndex:
    name = "Local hybrid index (BM25 + MOCK embeddings)"

    def __init__(self):
        self.chunks: dict[str, Chunk] = {}
        self._keys: dict[tuple[str, str], list[str]] = {}

    def build_chunks(
        self, standard_id: str, name: str, domain: str, version: str, effective_date: date, approval_status: str, content: str
    ) -> dict[str, Chunk]:
        return {
            f"{standard_id}-v{version}-{i}": Chunk(
                f"{standard_id}-v{version}-{i}",
                standard_id,
                name,
                domain,
                version,
                effective_date,
                approval_status,
                piece,
                str(i),
                mock_embedding(f"{name}\n{piece}"),
                tokenize(f"{name} {piece}"),
            )
            for i, piece in enumerate(chunk_text(content), start=1)
        }

    def replace_chunks(self, standard_id: str, version: str, chunks: dict[str, Chunk]) -> int:
        for key in self._keys.pop((standard_id, version), []):
            self.chunks.pop(key, None)
        self.chunks.update(chunks)
        if chunks:
            self._keys[(standard_id, version)] = list(chunks)
        return len(chunks)

    def upsert_standard(self, standard_id: str, name: str, domain: str, version: str, effective_date: date, approval_status: str, content: str) -> int:
        """Search only returns approved versions, so a draft or retired version keeps no chunks in memory; its chunk count is still reported."""
        if approval_status != SEARCHABLE:
            self.replace_chunks(standard_id, version, {})
            return len(chunk_text(content))
        return self.replace_chunks(standard_id, version, self.build_chunks(standard_id, name, domain, version, effective_date, approval_status, content))

    def _filtered(self, domains: list[str] | None, as_of: date | None) -> list[Chunk]:
        as_of = as_of or date.today()
        latest: dict[str, str] = {}
        candidates = [c for c in self.chunks.values() if c.approval_status == SEARCHABLE and c.effective_date <= as_of and (not domains or c.domain in domains)]
        for c in candidates:
            if c.standard_id not in latest or version_key(c.version) > version_key(latest[c.standard_id]):
                latest[c.standard_id] = c.version
        return [c for c in candidates if c.version == latest[c.standard_id]]

    def search(self, query: str, domains: list[str] | None = None, top_k: int = 5, as_of: date | None = None, min_score: float = 0.01) -> list[Hit]:
        docs = self._filtered(domains, as_of)
        if not docs:
            return []
        q_tokens = tokenize(query)
        n = len(docs)
        avgdl = sum(len(d.tokens) for d in docs) / n
        df = {t: sum(1 for d in docs if t in d.tokens) for t in set(q_tokens)}
        bm25: dict[str, float] = {}
        for d in docs:
            score = 0.0
            for t in q_tokens:
                tf = d.tokens.count(t)
                if tf:
                    idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                    score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(d.tokens) / avgdl))
            bm25[d.chunk_id] = score
        qv = mock_embedding(query)
        cosine = {d.chunk_id: sum(a * b for a, b in zip(qv, d.vector, strict=True)) for d in docs}
        kw_rank = {cid: i for i, cid in enumerate(sorted((c for c in bm25 if bm25[c] > 0), key=lambda c: -bm25[c]), start=1)}
        vec_rank = {cid: i for i, cid in enumerate(sorted((c for c in cosine if cosine[c] > 0), key=lambda c: -cosine[c]), start=1)}
        fused = {cid: (1 / (60 + kw_rank[cid]) if cid in kw_rank else 0) + (1 / (60 + vec_rank[cid]) if cid in vec_rank else 0) for cid in bm25}
        ranked = sorted((cid for cid in fused if fused[cid] * 30 >= min_score and cid in kw_rank), key=lambda c: -fused[c])[:top_k]
        return [Hit(self.chunks[cid], round(fused[cid] * 30, 4), kw_rank.get(cid), vec_rank.get(cid)) for cid in ranked]


class AzureSearchIndex:
    name = "Azure AI Search (hybrid + semantic ranker)"

    def __init__(self, endpoint: str, index: str):
        from azure.identity import DefaultAzureCredential
        from azure.search.documents import SearchClient

        self.client = SearchClient(endpoint, index, DefaultAzureCredential())

    def search(self, query: str, domains: list[str] | None = None, top_k: int = 5, as_of: date | None = None, min_score: float = 0.01) -> list[Hit]:
        from azure.search.documents.models import VectorizableTextQuery

        flt = ["approval_status eq 'approved'", f"effective_date le {(as_of or date.today()).isoformat()}T00:00:00Z", "is_latest eq true"]
        if domains:
            flt.append("search.in(domain, '" + ",".join(domains) + "', ',')")
        results = self.client.search(
            search_text=query,
            vector_queries=[VectorizableTextQuery(text=query, k_nearest_neighbors=top_k * 2, fields="content_vector")],
            filter=" and ".join(flt),
            query_type="semantic",
            semantic_configuration_name="standards-semantic",
            top=top_k,
        )
        hits = []
        for r in results:
            chunk = Chunk(
                r["id"],
                r["standard_id"],
                r["standard_name"],
                r["domain"],
                r["version"],
                date.fromisoformat(r["effective_date"][:10]),
                r["approval_status"],
                r["content"],
                r.get("section", ""),
            )
            hits.append(Hit(chunk, r.get("@search.reranker_score") or r["@search.score"], None, None))
        return hits

    def upsert_standard(self, *args, **kwargs) -> int:  # indexing runs through the ingestion Function / indexer in Azure
        return 0


_index = None


def get_index():
    global _index
    if _index is None:
        s = get_settings()
        _index = (
            AzureSearchIndex(s.azure_search_endpoint, s.azure_search_index) if s.search_provider == "azure" and s.azure_search_endpoint else LocalHybridIndex()
        )
    return _index


async def index_standard(
    standard_id: str, name: str, domain: str, version: str, effective_date: date, approval_status: str, content: str, chunk_count: int | None = None
) -> int:
    """Chunking and embedding run in a worker thread so a large standard does not stall other requests; the swap into the index stays on the
    event loop and touches only that version's chunks. A draft or retired version is only counted, since search never returns it, and a
    count the caller already has is kept."""
    index = get_index()
    args = (standard_id, name, domain, version, effective_date, approval_status, content)
    if isinstance(index, LocalHybridIndex):
        if approval_status != SEARCHABLE:
            index.replace_chunks(standard_id, version, {})
            return chunk_count if chunk_count is not None else len(await asyncio.to_thread(chunk_text, content))
        return index.replace_chunks(standard_id, version, await asyncio.to_thread(index.build_chunks, *args))
    return await asyncio.to_thread(index.upsert_standard, *args)
