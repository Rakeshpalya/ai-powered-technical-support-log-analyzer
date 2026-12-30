import heapq
import json
import math
import re
from collections import Counter
from pathlib import Path

from app.core.config import settings


KNOWLEDGE_DIR = Path(settings.data_dir) / "knowledge"
KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
INDEX_FILE = KNOWLEDGE_DIR / "documents.json"
TOKEN_PATTERN = re.compile(r"[^\W_]+(?:[_'-][^\W_]+)*", re.UNICODE)
BM25_K1 = 1.5
BM25_B = 0.75


def extract_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    return path.read_text(encoding="utf-8", errors="replace")


def chunk_text(text: str, chunk_size: int = 1000, overlap: int = 100) -> list[str]:
    if not text or chunk_size <= 0:
        return []
    text = " ".join(text.split())
    chunks = []
    start = 0
    while start < len(text):
        chunks.append(text[start:start + chunk_size])
        start += max(1, chunk_size - overlap)
    return chunks


def _tokenize(text: str) -> list[str]:
    return TOKEN_PATTERN.findall(text.casefold())


def _load_records() -> list[dict]:
    if not INDEX_FILE.exists():
        return []
    with INDEX_FILE.open(encoding="utf-8") as file:
        records = json.load(file)
    return records if isinstance(records, list) else []


def _save_records(records: list[dict]) -> None:
    with INDEX_FILE.open("w", encoding="utf-8") as file:
        json.dump(records, file, ensure_ascii=False)


def add_document(document_id: int, title: str, text: str, user_id: int) -> int:
    chunks = chunk_text(text)
    records = _load_records()
    records.append({"id": document_id, "user_id": user_id, "title": title, "chunks": chunks})
    _save_records(records)
    return len(chunks)


def search(query: str, limit: int = 5, user_id: int | None = None) -> list[dict]:
    query_terms = sorted(set(_tokenize(query)))
    if not query_terms or limit <= 0:
        return []

    records = _load_records()
    document_frequency: Counter[str] = Counter()
    document_count = 0
    total_length = 0

    for record in records:
        if user_id is not None and record.get("user_id") != user_id:
            continue
        chunks = record.get("chunks", [])
        if not isinstance(chunks, list):
            continue
        for chunk in chunks:
            if not isinstance(chunk, str):
                continue
            terms = _tokenize(chunk)
            if not terms:
                continue
            document_count += 1
            total_length += len(terms)
            document_frequency.update(set(terms))

    if document_count == 0:
        return []

    average_length = total_length / document_count
    ranked: list[tuple[float, int, dict]] = []
    sequence = 0

    for record in records:
        if user_id is not None and record.get("user_id") != user_id:
            continue
        chunks = record.get("chunks", [])
        if not isinstance(chunks, list):
            continue
        for chunk_index, chunk in enumerate(chunks):
            if not isinstance(chunk, str):
                continue
            terms = _tokenize(chunk)
            if not terms:
                continue

            term_counts = Counter(terms)
            score = 0.0
            for term in query_terms:
                frequency = term_counts.get(term, 0)
                if not frequency:
                    continue
                frequency_in_corpus = document_frequency[term]
                inverse_frequency = math.log(
                    1 + (document_count - frequency_in_corpus + 0.5)
                    / (frequency_in_corpus + 0.5)
                )
                length_normalization = BM25_K1 * (
                    1 - BM25_B + BM25_B * len(terms) / average_length
                )
                score += inverse_frequency * (
                    frequency * (BM25_K1 + 1) / (frequency + length_normalization)
                )

            if score > 0:
                result = {
                    "document_id": record["id"],
                    "title": record["title"],
                    "chunk": chunk_index,
                    "score": round(score, 4),
                    "text": chunk[:1000],
                }
                heapq_item = (score, -sequence, result)
                if len(ranked) < limit:
                    heapq.heappush(ranked, heapq_item)
                elif heapq_item[:2] > ranked[0][:2]:
                    heapq.heapreplace(ranked, heapq_item)
            sequence += 1

    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [result for _, _, result in ranked]


def delete_document(document_id: int, user_id: int | None = None) -> None:
    records = _load_records()
    records = [record for record in records
               if not (record["id"] == document_id and (user_id is None or record.get("user_id") == user_id))]
    _save_records(records)
