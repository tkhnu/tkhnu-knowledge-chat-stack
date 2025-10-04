#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, json, pickle, heapq
from pathlib import Path
from typing import List, Dict, Any
from fastapi import FastAPI
from pydantic import BaseModel
from dotenv import load_dotenv
import numpy as np
from sentence_transformers import SentenceTransformer

try: import faiss  # type: ignore
except Exception: faiss = None
try: from qdrant_client import QdrantClient
except Exception: QdrantClient = None
try: import cohere
except Exception: cohere = None
try: from sentence_transformers import CrossEncoder
except Exception: CrossEncoder = None
try: from openai import OpenAI
except Exception: OpenAI = None

load_dotenv()
INDEX_DIR = Path(os.getenv("INDEX_DIR", "indexes"))
RETRIEVAL_STORE = os.getenv("RETRIEVAL_STORE", "faiss").lower()
EMBED_MODEL = os.getenv("EMBED_MODEL", "all-MiniLM-L6-v2")

with open(INDEX_DIR / "chunks.jsonl", "r", encoding="utf-8") as f:
    CHUNKS = [json.loads(line) for line in f]
with open(INDEX_DIR / "bm25.pkl", "rb") as f:
    BM25_OBJ = pickle.load(f)
BM25 = BM25_OBJ["bm25"]; ST_MODEL = SentenceTransformer(EMBED_MODEL)

FAISS_INDEX = None; QDRANT = None
if RETRIEVAL_STORE == "faiss":
    if faiss is None: raise RuntimeError("faiss-cpu not installed")
    FAISS_INDEX = faiss.read_index(str(INDEX_DIR / "faiss.index"))
    EMBEDS = np.load(INDEX_DIR / "embeddings.npy")
elif RETRIEVAL_STORE == "qdrant":
    if QdrantClient is None: raise RuntimeError("qdrant-client not installed")
    QDRANT = QdrantClient(url=os.getenv("QDRANT_URL"), api_key=os.getenv("QDRANT_API_KEY"))
    QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "tkhnu_knowledge")
else:
    raise RuntimeError("Unknown RETRIEVAL_STORE")

COHERE = (cohere.Client(api_key=os.getenv("COHERE_API_KEY")) if (cohere and os.getenv("COHERE_API_KEY")) else None)
LOCAL_CE = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2") if (CrossEncoder and not COHERE) else None
OPENAI = OpenAI(api_key=os.getenv("OPENAI_API_KEY")) if (OpenAI and os.getenv("OPENAI_API_KEY")) else None
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

app = FastAPI(title="TKHNU Knowledge Chat", version="1.0.0")

class ChatRequest(BaseModel):
    query: str
    k_lex: int = 20
    k_vec: int = 20
    k_final: int = 8
    filters: Dict[str, Any] = {}
    rerank: bool = True
    synthesize: bool = True

def apply_filters(indices: List[int], filters: Dict[str, Any]) -> List[int]:
    if not filters: return indices
    out = []
    for i in indices:
        c = CHUNKS[i]; ok = True
        if "source" in filters and c.get("source") != filters["source"]: ok=False
        if "tag" in filters and filters["tag"] not in (c.get("tags") or []): ok=False
        if "year" in filters:
            y = (c.get("created") or c.get("updated") or "")[:4]
            if str(filters["year"]) != y: ok=False
        if ok: out.append(i)
    return out

def bm25_search(query: str, k: int):
    scores = BM25.get_scores(query.split())
    return heapq.nlargest(k, enumerate(scores), key=lambda x: x[1])

def vector_search(query: str, k: int):
    qv = ST_MODEL.encode([query], normalize_embeddings=True, convert_to_numpy=True)
    if RETRIEVAL_STORE == "faiss":
        D, I = FAISS_INDEX.search(qv, k)
        return [(int(i), float(d)) for i, d in zip(I[0], D[0])]
    else:
        res = QDRANT.search(collection_name=QDRANT_COLLECTION, query_vector=qv[0].tolist(), limit=k)
        return [(int(r.id), float(r.score)) for r in res]

def rrf_fuse(sets, k_final=10, k=60):
    rank_maps = [{idx: r+1 for r,(idx,_) in enumerate(s)} for s in sets]
    all_ids = set(); [all_ids.update(rm.keys()) for rm in rank_maps]
    scored = []
    for i in all_ids:
        sc = sum(1.0/(k+rm[i]) for rm in rank_maps if i in rm)
        scored.append((i,sc))
    scored.sort(key=lambda x: x[1], reverse=True)
    return [i for i,_ in scored[:k_final]]

def rerank_results(query: str, idxs: List[int]) -> List[int]:
    texts = [CHUNKS[i]["text"][:4000] for i in idxs]
    if COHERE:
        docs = [{"text": t} for t in texts]
        rr = COHERE.rerank(model="rerank-v3.5", query=query, documents=docs, top_n=len(docs))
        return [idxs[r.index] for r in rr.results]
    elif LOCAL_CE:
        pairs = [(query, t) for t in texts]
        scores = LOCAL_CE.predict(pairs)
        return [idx for _, idx in sorted(zip(scores, idxs), key=lambda x: x[0], reverse=True)]
    else:
        return idxs

def synthesize_answer(query: str, idxs: List[int]) -> str:
    from pathlib import Path as _P
    ctx_blocks = []
    for i in idxs:
        c = CHUNKS[i]; meta = f"[{_P(c['path']).name} | {c.get('source')} | {c.get('created','')[:10]}]"
        ctx_blocks.append(f"{meta}\n{c['text']}")
    context = "\n\n---\n\n".join(ctx_blocks)[:12000]
    system = "You are a helpful assistant. Answer with high precision and include inline citations as [file | source | date]."
    prompt = f"Question: {query}\n\nContext:\n{context}\n\nAnswer with citations and a short 'Next steps' section."
    if OPENAI:
        res = OPENAI.chat.completions.create(model=OPENAI_MODEL, messages=[{"role":"system","content":system},{"role":"user","content":prompt}], temperature=0.2)
        return res.choices[0].message.content
    return "LLM not configured. Top matches:\n\n" + context

@app.get("/health")
def health():
    return {"status": "ok", "chunks": len(CHUNKS), "store": RETRIEVAL_STORE}

@app.post("/chat")
def chat(req: ChatRequest):
    lex = bm25_search(req.query, req.k_lex); vec = vector_search(req.query, req.k_vec)
    lex_idx = apply_filters([i for i,_ in lex], req.filters)
    vec_idx = apply_filters([i for i,_ in vec], req.filters)
    fused = rrf_fuse([[(i,0) for i in lex_idx], [(i,0) for i in vec_idx]], k_final=req.k_final)
    final_idxs = rerank_results(req.query, fused) if req.rerank else fused
    answer = synthesize_answer(req.query, final_idxs) if req.synthesize else ""
    cites = [{
        "path": CHUNKS[i]["path"], "title": CHUNKS[i]["title"], "source": CHUNKS[i]["source"],
        "created": CHUNKS[i]["created"], "updated": CHUNKS[i]["updated"], "tags": CHUNKS[i]["tags"],
        "snippet": CHUNKS[i]["text"][:400]
    } for i in final_idxs]
    return {"answer": answer, "results": cites}
