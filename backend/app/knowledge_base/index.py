"""Standards knowledge base for RAG: chunking, hybrid (keyword + vector) retrieval, metadata filtering and citations.

Local: in-memory BM25 + hashed bag-of-words vectors (MOCK embeddings) with reciprocal-rank fusion.
Azure: Azure AI Search hybrid query with semantic ranker and OData filters on the same metadata fields."""

import asyncio
import functools
import hashlib
import json
import math
import re
import sys
from array import array
from dataclasses import dataclass, field
from datetime import date

from app.core.child_process import child_slots, limit_memory, run_child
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


def _compact(name: str, piece: str) -> tuple[str, int, array]:
    """A chunk's tokens as one string with each token wrapped in spaces, so counting " t " counts token t exactly, plus the token count and
    the embedding as packed doubles: three objects per chunk instead of one per token and per dimension."""
    tokens = tokenize(f"{name} {piece}")
    return "".join(f" {t} " for t in tokens), len(tokens), array("d", mock_embedding(f"{name}\n{piece}"))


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
    vector: array = field(default_factory=lambda: array("d"))
    tokens: str = ""
    token_count: int = 0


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
        parts = [(piece, *_compact(name, piece)) for piece in chunk_text(content)]
        return self.make_chunks(standard_id, name, domain, version, effective_date, approval_status, parts)

    @staticmethod
    def make_chunks(
        standard_id: str, name: str, domain: str, version: str, effective_date: date, approval_status: str, parts: list[tuple[str, str, int, array]]
    ) -> dict[str, Chunk]:
        chunks = {}
        for i, (piece, tokens, token_count, vector) in enumerate(parts, start=1):
            chunk_id = f"{standard_id}-v{version}-{i}"
            chunks[chunk_id] = Chunk(chunk_id, standard_id, name, domain, version, effective_date, approval_status, piece, str(i), vector, tokens, token_count)
        return chunks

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
        wrapped = {t: f" {t} " for t in q_tokens}
        n = len(docs)
        avgdl = sum(d.token_count for d in docs) / n
        df = {t: sum(1 for d in docs if wrapped[t] in d.tokens) for t in wrapped}
        bm25: dict[str, float] = {}
        for d in docs:
            score = 0.0
            for t in q_tokens:
                tf = d.tokens.count(wrapped[t])
                if tf:
                    idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                    score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * d.token_count / avgdl))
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


class IndexingFailed(Exception):
    pass


IN_PROCESS_MAX_CHARS = 256 * 1024
BUILD_TIMEOUT_SECONDS = 60.0
BUILD_SECONDS_PER_MB = 5.0


def _pack(name: str, content: str) -> bytes:
    """A JSON line of the byte size of the joined texts and of each chunk's text length, token string length and token count, then the joined
    texts, the joined token strings and the embeddings. Each block is decoded in one call, so unpacking 20,000 chunks takes a fraction of a
    second on the server."""
    sizes, texts, tokens, vectors = [], [], [], array("d")
    for piece in chunk_text(content):
        wrapped, token_count, vector = _compact(name, piece)
        sizes.append((len(piece), len(wrapped), token_count))
        texts.append(piece)
        tokens.append(wrapped)
        vectors.extend(vector)
    text = "".join(texts).encode("utf-8", "surrogatepass")
    return json.dumps({"text_bytes": len(text), "sizes": sizes}).encode() + b"\n" + text + "".join(tokens).encode() + vectors.tobytes()


def _unpack(out: bytes) -> list[tuple[str, str, int, array]]:
    start = out.index(b"\n") + 1
    meta = json.loads(out[:start])
    sizes, body = meta["sizes"], memoryview(out)[start:]
    text_end, vectors_at = meta["text_bytes"], len(body) - len(sizes) * DIM * array("d").itemsize
    texts, tokens, vectors = str(body[:text_end], "utf-8", "surrogatepass"), str(body[text_end:vectors_at], "utf-8"), array("d")
    vectors.frombytes(body[vectors_at:])
    parts, text_at, token_at = [], 0, 0
    for i, (text_len, token_len, token_count) in enumerate(sizes):
        parts.append((texts[text_at : text_at + text_len], tokens[token_at : token_at + token_len], token_count, vectors[i * DIM : (i + 1) * DIM]))
        text_at += text_len
        token_at += token_len
    return parts


async def _build_in_child(name: str, content: str, user: str) -> bytes:
    data = content.encode("utf-8", "surrogatepass")
    own, total = child_slots(user)
    async with own, total:
        try:
            code, out = await run_child("app.knowledge_base.index", [name], data, BUILD_TIMEOUT_SECONDS + BUILD_SECONDS_PER_MB * len(data) / 1_048_576)
        except TimeoutError:
            code, out = 1, b""
    if code != 0 or not out.startswith(b"{"):
        raise IndexingFailed("The version could not be indexed within the time and memory limits; split it into smaller documents and upload again.")
    return out


async def index_standard(
    standard_id: str,
    name: str,
    domain: str,
    version: str,
    effective_date: date,
    approval_status: str,
    content: str,
    chunk_count: int | None = None,
    user: str = "",
) -> int:
    """A large approved version is chunked and embedded in a child process, so it cannot hold the server's interpreter while other requests
    wait; only unpacking the result and the swap into the index, which touches only that version's chunks, run here. A draft or retired
    version is only counted, since search never returns it, and a count the caller already has is kept."""
    index = get_index()
    args = (standard_id, name, domain, version, effective_date, approval_status, content)
    if isinstance(index, LocalHybridIndex):
        if approval_status != SEARCHABLE:
            index.replace_chunks(standard_id, version, {})
            return chunk_count if chunk_count is not None else len(await asyncio.to_thread(chunk_text, content))
        if len(content) <= IN_PROCESS_MAX_CHARS:
            return index.replace_chunks(standard_id, version, await asyncio.to_thread(index.build_chunks, *args))
        out = await _build_in_child(name, content, user)
        return index.replace_chunks(standard_id, version, await asyncio.to_thread(lambda: index.make_chunks(*args[:-1], _unpack(out))))
    return await asyncio.to_thread(index.upsert_standard, *args)


if __name__ == "__main__":
    limit_memory()
    sys.stdout.buffer.write(_pack(sys.argv[1], sys.stdin.buffer.read().decode("utf-8", "surrogatepass")))
