from app.services.rag_service import add_document, chunk_text, search


def test_chunking_and_scoped_retrieval(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.rag_service.KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr("app.services.rag_service.INDEX_FILE", tmp_path / "documents.json")
    monkeypatch.setattr("app.services.rag_service.FAISS_FILE", tmp_path / "vectors.faiss")
    chunks = chunk_text("Database timeout troubleshooting guide " * 30)
    assert len(chunks) >= 1
    count = add_document(991, "Database Guide", " ".join(chunks), 77)
    assert count >= 1
    results = search("database timeout", 3, 77)
    assert results
    assert search("database timeout", 3, 999) == []
