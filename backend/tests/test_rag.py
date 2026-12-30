import builtins

import pytest

from app.services import rag_service
from app.services.rag_service import add_document, chunk_text, search


@pytest.fixture
def knowledge_store(tmp_path, monkeypatch):
    monkeypatch.setattr(rag_service, "KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr(rag_service, "INDEX_FILE", tmp_path / "documents.json")


def test_chunking_and_keyword_relevance_ranking(knowledge_store):
    chunks = chunk_text("Database timeout troubleshooting guide " * 30)
    assert len(chunks) >= 1

    add_document(991, "Database guide", "Database connection timeout retry pool exhausted", 77)
    add_document(992, "Frontend guide", "CSS button color layout frontend styles", 77)

    results = search("database connection timeout", 3, 77)

    assert results[0]["title"] == "Database guide"
    assert set(results[0]) == {"document_id", "title", "chunk", "score", "text"}
    assert results[0]["document_id"] == 991
    assert results[0]["chunk"] == 0
    assert results[0]["score"] > 0
    assert "Database connection timeout" in results[0]["text"]


def test_search_returns_relevant_chunks_across_multiple_documents(knowledge_store):
    add_document(1001, "Connection guide", "Database connection timeout and retry handling", 77)
    add_document(1002, "Pool guide", "Database connection pool sizing and monitoring", 77)
    add_document(1003, "Unrelated guide", "CSS rendering and browser layout", 77)

    results = search("database connection", 2, 77)

    assert len(results) == 2
    assert {result["title"] for result in results} == {"Connection guide", "Pool guide"}
    assert all(result["score"] > 0 for result in results)


def test_search_isolates_documents_by_user(knowledge_store):
    add_document(1101, "User 77 guide", "Database connection timeout", 77)
    add_document(1102, "User 88 guide", "Database connection timeout", 88)

    results = search("database timeout", 5, 77)

    assert [result["document_id"] for result in results] == [1101]
    assert search("database timeout", 5, 999) == []


def test_search_handles_missing_records_empty_query_and_empty_documents(knowledge_store):
    assert search("database timeout", 5, 77) == []
    assert search("", 5, 77) == []
    assert search("  !!! ", 5, 77) == []
    assert chunk_text("") == []
    assert add_document(1201, "Empty document", "", 77) == 0
    assert search("database timeout", 5, 77) == []


def test_search_does_not_import_or_initialize_ml_or_vector_libraries(
    knowledge_store, monkeypatch
):
    original_import = builtins.__import__
    forbidden_modules = {"torch", "sentence_transformers", "faiss"}

    def reject_ml_import(name, *args, **kwargs):
        if name.split(".", 1)[0] in forbidden_modules:
            raise AssertionError(f"Unexpected heavyweight import: {name}")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", reject_ml_import)
    add_document(1301, "Database guide", "Database connection timeout", 77)

    results = search("database timeout", 5, 77)

    assert results
    assert results[0]["title"] == "Database guide"
