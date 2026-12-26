import json
from pathlib import Path

import numpy as np
from pypdf import PdfReader

from app.core.config import settings


KNOWLEDGE_DIR = Path(settings.data_dir) / "knowledge"
KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
INDEX_FILE = KNOWLEDGE_DIR / "documents.json"
FAISS_FILE = KNOWLEDGE_DIR / "vectors.faiss"
_model = None
_index = None


def extract_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    return path.read_text(encoding="utf-8", errors="replace")


def chunk_text(text: str, chunk_size: int = 1000, overlap: int = 100) -> list[str]:
    text = " ".join(text.split())
    chunks = []
    start = 0
    while start < len(text):
        chunks.append(text[start:start + chunk_size])
        start += max(1, chunk_size - overlap)
    return chunks


def _embedding_model():
    global _model
    if _model is None:
        try:
            from sentence_transformers import SentenceTransformer
            _model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
        except Exception:
            _model = False
    return _model


def _load_records() -> list[dict]:
    if not INDEX_FILE.exists():
        return []
    return json.loads(INDEX_FILE.read_text(encoding="utf-8"))


def _save_records(records: list[dict]) -> None:
    INDEX_FILE.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")


def _rebuild_index(records: list[dict]) -> None:
    global _index
    model = _embedding_model()
    if not model:
        _index = None
        return
    try:
        import faiss
        chunks = [chunk for record in records for chunk in record["chunks"]]
        if not chunks:
            if FAISS_FILE.exists():
                FAISS_FILE.unlink()
            _index = None
            return
        vectors = model.encode(chunks, normalize_embeddings=True)
        dimension = int(vectors.shape[1])
        index = faiss.IndexFlatIP(dimension)
        index.add(np.asarray(vectors, dtype="float32"))
        faiss.write_index(index, str(FAISS_FILE))
        _index = index
    except Exception:
        _index = None


def add_document(document_id: int, title: str, text: str, user_id: int) -> int:
    chunks = chunk_text(text)
    records = _load_records()
    records.append({"id": document_id, "user_id": user_id, "title": title, "chunks": chunks})
    _save_records(records)
    _rebuild_index(records)
    return len(chunks)


def search(query: str, limit: int = 5, user_id: int | None = None) -> list[dict]:
    records = _load_records()
    if user_id is not None:
        records = [record for record in records if record.get("user_id") == user_id]
    if not records:
        return []

    matches = []
    model = _embedding_model()
    if model:
        try:
            import faiss
            owner_chunks = []
            for record in records:
                owner_chunks.extend([(record, index, chunk) for index, chunk in enumerate(record["chunks"])])
            chunks = [chunk for _, _, chunk in owner_chunks]
            vectors = model.encode(chunks, normalize_embeddings=True)
            index = faiss.IndexFlatIP(int(vectors.shape[1]))
            index.add(np.asarray(vectors, dtype="float32"))
            query_vector = model.encode([query], normalize_embeddings=True)
            scores, positions = index.search(np.asarray(query_vector, dtype="float32"), min(limit, len(owner_chunks)))
            for position, score in zip(positions[0], scores[0]):
                if position < 0 or position >= len(owner_chunks):
                    continue
                record, chunk_index, chunk = owner_chunks[position]
                matches.append({"document_id": record["id"], "title": record["title"],
                                "chunk": chunk_index, "score": round(float(score), 4),
                                "text": chunk[:1000]})
            return matches[:limit]
        except Exception:
            pass

    words = set(query.lower().split())
    for document in records:
        for index, chunk in enumerate(document["chunks"]):
            chunk_words = set(chunk.lower().split())
            score = len(words & chunk_words) / max(1, len(words))
            if score > 0:
                matches.append({"document_id": document["id"], "title": document["title"],
                                "chunk": index, "score": round(score, 4), "text": chunk[:1000]})
    matches.sort(key=lambda item: item["score"], reverse=True)
    return matches[:limit]


def delete_document(document_id: int, user_id: int | None = None) -> None:
    records = _load_records()
    records = [record for record in records
               if not (record["id"] == document_id and (user_id is None or record.get("user_id") == user_id))]
    _save_records(records)
    _rebuild_index(records)
