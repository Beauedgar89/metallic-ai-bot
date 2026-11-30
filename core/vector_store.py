"""Vector-backed retrieval layer for uploaded documents.

This module preserves the existing local document store while adding a ChromaDB
retrieval layer that can be used by the app and future Doc_Bot ingestion logic.
The design is intentionally adapter-based so a project-specific embedding or
retrieval implementation can be swapped in without changing the rest of the app.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Iterable

from core.llm_client import embed_texts

logger = logging.getLogger("app.core.vector_store")

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CHROMA_DIR = DATA_DIR / "chroma"


class DocumentRAGAdapter:
    """Thin adapter around a Chroma-backed retrieval index.

    Keep the local document store as the source of truth, but expose semantic
    retrieval through Chroma so the app can query uploaded docs by meaning as well
    as by metadata.
    """

    def __init__(self, collection_name: str = "metallic_documents") -> None:
        self.collection_name = collection_name
        self._collection = None

    def _get_collection(self):
        try:
            import chromadb
        except Exception as exc:  # pragma: no cover - environment dependent
            logger.warning("ChromaDB is not installed; vector retrieval disabled: %s", exc)
            return None

        CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        try:
            self._collection = client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )
        except Exception:
            self._collection = client.get_or_create_collection(name=self.collection_name)
        return self._collection

    def _chunk_text(self, text: str, chunk_size: int = 900, overlap: int = 120) -> list[str]:
        if not text or not text.strip():
            return []
        normalized = re.sub(r"\s+", " ", text).strip()
        if len(normalized) <= chunk_size:
            return [normalized]

        chunks: list[str] = []
        start = 0
        while start < len(normalized):
            end = min(len(normalized), start + chunk_size)
            chunk = normalized[start:end].strip()
            if not chunk:
                break
            chunks.append(chunk)
            if end >= len(normalized):
                break
            start = max(start + chunk_size - overlap, start + 1)
        return chunks

    def _embedding_function(self):
        """Return the Dataiku-connected OpenAI embedding callable.

        This project intentionally uses only the Dataiku-linked OpenAI embedding
        model for all vectorization. If that model is unreachable, the app should
        raise a clear error instead of silently using another method.
        """

        def _dataiku_embedding(texts):
            vectors = embed_texts(list(texts))
            if not vectors:
                raise RuntimeError("Dataiku embedding returned no vectors")
            return vectors

        return _dataiku_embedding

    def ingest_document(self, doc_meta: dict[str, Any], text: str) -> bool:
        """Index a document into Chroma using the doc metadata for filtering.

        This preserves the existing local upload behavior while adding the vector
        retrieval sidecar.
        """
        collection = self._get_collection()
        if collection is None:
            return False

        chunks = self._chunk_text(text)
        if not chunks:
            return False

        doc_id = doc_meta.get("doc_id") or doc_meta.get("filename") or str(abs(hash(str(doc_meta))))
        chunk_ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict[str, Any]] = []

        for idx, chunk in enumerate(chunks):
            chunk_ids.append(f"{doc_id}::{idx}")
            documents.append(chunk)
            metadatas.append(
                {
                    "doc_id": doc_id,
                    "filename": doc_meta.get("filename", ""),
                    "file_path": doc_meta.get("file_path", ""),
                    "text_path": doc_meta.get("text_path", ""),
                    "folder": doc_meta.get("folder", ""),
                    "subfolder": doc_meta.get("subfolder", ""),
                    "uploaded_by": doc_meta.get("uploaded_by", ""),
                    "description": doc_meta.get("description", ""),
                    "chunk_index": idx,
                }
            )

        try:
            embedding_fn = self._embedding_function()
            vectors = embedding_fn(documents)
            collection.add(
                ids=chunk_ids,
                documents=documents,
                embeddings=vectors,
                metadatas=metadatas,
            )
        except Exception as exc:  # pragma: no cover - runtime env only
            logger.warning("Could not ingest document into Chroma: %s", exc)
            return False

        logger.info("Indexed %d chunks for %s into Chroma", len(chunks), doc_meta.get("filename", "unknown"))
        return True

    def search(self, query: str, k: int = 5) -> list[dict[str, Any]]:
        collection = self._get_collection()
        if collection is None or not query or not query.strip():
            return []

        try:
            embedding_fn = self._embedding_function()
            query_vectors = embedding_fn([query.strip()])
            results = collection.query(
                query_embeddings=query_vectors,
                n_results=min(max(k, 1), 10),
            )
        except Exception as exc:  # pragma: no cover - runtime env only
            logger.warning("Chroma query failed: %s", exc)
            return []

        hits: list[dict[str, Any]] = []
        for idx, doc in enumerate(results.get("documents", [[]])[0]):
            meta = (results.get("metadatas", [[]])[0])[idx] if results.get("metadatas") else {}
            distance = (results.get("distances", [[]])[0])[idx] if results.get("distances") else None
            hits.append(
                {
                    "text": doc,
                    "metadata": meta,
                    "distance": distance,
                }
            )
        return hits

    def delete_document_chunks(self, filename: str) -> int:
        """Delete all Chroma chunks whose metadata filename matches this document."""
        collection = self._get_collection()
        if collection is None or not filename or not filename.strip():
            return 0

        try:
            existing = collection.get(
                where={"filename": filename},
                include=["metadatas", "documents"],
            )
            ids = existing.get("ids") or []
            if not ids:
                logger.info("No vector chunks found for filename %s", filename)
                return 0
            collection.delete(ids=ids)
            logger.info("Deleted %d Chroma chunks for %s", len(ids), filename)
            return len(ids)
        except Exception as exc:  # pragma: no cover - runtime env only
            logger.warning("Could not delete Chroma chunks for %s: %s", filename, exc)
            return 0

    def rebuild_from_entries(self, entries: Iterable[dict[str, Any]], text_loader=None) -> int:
        """Re-ingest a list of stored documents from the doc index.

        The text_loader can be a callable that accepts an entry dict and returns the
        extracted text. If it is not provided, a best-effort local text path load is
        attempted.
        """
        count = 0
        for entry in entries:
            try:
                if text_loader is not None:
                    text = text_loader(entry)
                else:
                    text_path = entry.get("text_path")
                    text = ""
                    if text_path:
                        txt_path = BASE_DIR / "data" / "docs" / "text" / text_path
                        if txt_path.exists():
                            text = txt_path.read_text(encoding="utf-8", errors="replace")
                if text:
                    doc_meta = {
                        "doc_id": entry.get("file_path") or entry.get("filename"),
                        "filename": entry.get("filename"),
                        "file_path": entry.get("file_path", ""),
                        "text_path": entry.get("text_path", ""),
                        "folder": entry.get("folder", ""),
                        "subfolder": entry.get("subfolder", ""),
                        "uploaded_by": entry.get("uploaded_by", ""),
                        "description": entry.get("description", ""),
                    }
                    if self.ingest_document(doc_meta, text):
                        count += 1
            except Exception as exc:  # pragma: no cover - runtime env only
                logger.warning("Could not rebuild vector index from entry %s: %s", entry, exc)
        return count


# Convenience singleton
_default_adapter = DocumentRAGAdapter()


def get_rag_adapter() -> DocumentRAGAdapter:
    return _default_adapter


def ingest_uploaded_document(doc_meta: dict[str, Any], text: str) -> bool:
    return get_rag_adapter().ingest_document(doc_meta, text)


def delete_document_chunks(filename: str) -> int:
    return get_rag_adapter().delete_document_chunks(filename)


def delete_document_and_chunks(filename: str) -> dict[str, int]:
    """Remove the document index entry and the Chroma chunks for an exact filename."""
    from core.doc_store import delete_document_entry
    return {
        "document_entries_removed": delete_document_entry(filename),
        "chunks_removed": delete_document_chunks(filename),
    }


def vector_search(query: str, k: int = 5) -> list[dict[str, Any]]:
    return get_rag_adapter().search(query, k=k)


def rebuild_vector_index(entries: Iterable[dict[str, Any]], text_loader=None) -> int:
    return get_rag_adapter().rebuild_from_entries(entries, text_loader=text_loader)
