#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import argparse, os, json, re, uuid, pickle
from pathlib import Path
from typing import List
import yaml, numpy as np
from sentence_transformers import SentenceTransformer
from rank_bm25 import BM25Okapi
try: import faiss  # type: ignore
except Exception: faiss = None
try:
    from qdrant_client import QdrantClient
    from qdrant_client.http import models as qm
except Exception: QdrantClient = None

def read_markdown(md_path: Path):
    txt = md_path.read_text(encoding="utf-8", errors="ignore")
    if txt.startswith("---"):
        end = txt.find("\n---", 3)
        if end != -1:
            fm_yaml = txt[3:end].strip(); body = txt[end+4:].strip()
            meta = yaml.safe_load(fm_yaml) or {}; return meta, body
    return {}, txt

def chunk_text(text: str, max_tokens: int = 700, overlap: int = 120):
    paras = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    chunks, cur, cur_len = [], [], 0
    for p in paras:
        words = p.split()
        if cur_len + len(words) > max_tokens and cur:
            chunks.append(" \n\n".join(cur))
            tail = " ".join(cur[-1].split()[-overlap:]) if cur else ""
            cur = [tail, p] if tail else [p]; cur_len = len(tail.split()) + len(words)
        else:
            cur.append(p); cur_len += len(words)
    if cur: chunks.append(" \n\n".join(cur)); return chunks

def build_indexes(sources: List[Path], index_dir: Path, model_name: str, store: str):
    index_dir.mkdir(parents=True, exist_ok=True)
    model = SentenceTransformer(model_name)

    chunks = []
    for src in sources:
        for md in src.rglob("*.md"):
            meta, body = read_markdown(md)
            source = meta.get("source") or ("evernote" if "evernote" in str(src) else "chatgpt")
            title = meta.get("title") or md.stem
            created = meta.get("created") or ""; updated = meta.get("updated") or ""; tags = meta.get("tags") or []
            doc_id = str(uuid.uuid4())
            for piece in chunk_text(body):
                cid = str(uuid.uuid4())
                chunks.append({"id": cid, "doc_id": doc_id, "source": source, "title": title,
                               "created": created, "updated": updated, "tags": tags, "path": str(md), "text": piece})

    tokenized = [c["text"].split() for c in chunks]
    bm25 = BM25Okapi(tokenized)

    texts = [c["text"] for c in chunks]
    embs = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=True)
    dim = embs.shape[1]

    if store == "faiss":
        if faiss is None: raise RuntimeError("faiss-cpu not installed.")
        index = faiss.IndexFlatIP(dim); index.add(embs)
        faiss.write_index(index, str(index_dir / "faiss.index"))
        np.save(index_dir / "embeddings.npy", embs)
    elif store == "qdrant":
        if QdrantClient is None: raise RuntimeError("qdrant-client not installed.")
        url = os.getenv("QDRANT_URL"); api_key = os.getenv("QDRANT_API_KEY")
        collection = os.getenv("QDRANT_COLLECTION", "tkhnu_knowledge")
        if not url or not api_key: raise RuntimeError("Set QDRANT_URL and QDRANT_API_KEY.")
        qc = QdrantClient(url=url, api_key=api_key, timeout=60)
        qc.recreate_collection(collection_name=collection, vectors_config=qm.VectorsConfig(size=dim, distance=qm.Distance.COSINE))
        qc.upload_collection(collection_name=collection, vectors=embs, payload=chunks, ids=[i for i in range(len(chunks))], batch_size=256, parallel=4)
    else:
        raise RuntimeError("Unknown store.")

    with open(index_dir / "chunks.jsonl", "w", encoding="utf-8") as f:
        for c in chunks: f.write(json.dumps(c, ensure_ascii=False) + "\n")
    with open(index_dir / "bm25.pkl", "wb") as f:
        pickle.dump({"bm25": bm25, "tokenized": tokenized}, f)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", nargs="+", required=True)
    ap.add_argument("--index-dir", required=True)
    ap.add_argument("--model", default="all-MiniLM-L6-v2")
    args = ap.parse_args()
    store = os.getenv("RETRIEVAL_STORE", "faiss").lower()
    srcs = [Path(p) for p in args.sources]
    build_indexes(srcs, Path(args.index_dir), args.model, store)

if __name__ == "__main__":
    main()
