"""Chunk the policy docs, store them in a local Chroma collection, and retrieve.

Build or rebuild the index:  python -m support_agent.rag.store
"""

from __future__ import annotations

import shutil
from functools import lru_cache
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from support_agent.config import PACKAGE_DIR, get_settings
from support_agent.rag.embeddings import get_embeddings

DOCS_DIR = PACKAGE_DIR / "rag" / "docs"


def load_chunks(docs_dir: Path = DOCS_DIR) -> list[Document]:
    """Split each policy doc by its '##' sections, then by size. Metadata keeps the source."""
    s = get_settings()
    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=[("#", "doc_title"), ("##", "section")], strip_headers=False
    )
    size_splitter = RecursiveCharacterTextSplitter(
        chunk_size=s.chunk_size, chunk_overlap=s.chunk_overlap
    )
    chunks: list[Document] = []
    for path in sorted(docs_dir.glob("*.md")):
        for section in header_splitter.split_text(path.read_text()):
            for i, piece in enumerate(size_splitter.split_documents([section])):
                piece.metadata.update({"source": path.name, "part": i})
                chunks.append(piece)
    return chunks


def build_index(rebuild: bool = True) -> Chroma:
    s = get_settings()
    if rebuild and s.chroma_path.exists():
        shutil.rmtree(s.chroma_path)
    s.chroma_path.parent.mkdir(parents=True, exist_ok=True)
    chunks = load_chunks()
    store = Chroma(
        collection_name=s.collection,
        embedding_function=get_embeddings(s.embeddings),
        persist_directory=str(s.chroma_path),
        collection_metadata={"hnsw:space": "cosine", "embeddings": s.embeddings},
    )
    ids = [f"{c.metadata['source']}::{c.metadata.get('section', '')}::{c.metadata['part']}"
           for c in chunks]
    store.add_documents(chunks, ids=ids)
    return store


@lru_cache
def get_store() -> Chroma:
    """Open the persisted index, building it on first use."""
    s = get_settings()
    if not s.chroma_path.exists():
        return build_index()
    store = Chroma(
        collection_name=s.collection,
        embedding_function=get_embeddings(s.embeddings),
        persist_directory=str(s.chroma_path),
    )
    if store._collection.count() == 0:  # noqa: SLF001 - empty or stale directory
        return build_index()
    return store


def retrieve(query: str, k: int | None = None) -> list[Document]:
    return get_store().similarity_search(query, k=k or get_settings().top_k)


if __name__ == "__main__":
    st = build_index()
    print(f"Indexed {st._collection.count()} chunks into {get_settings().chroma_path}")  # noqa: SLF001
