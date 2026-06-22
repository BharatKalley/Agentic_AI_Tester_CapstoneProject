"""LangChain RAG layer using EmbeddingGemma + FAISS, with safe fallback."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List

try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None
try:
    import pypdf
except Exception:
    pypdf = None


def read_pdf_text(pdf_path: str) -> str:
    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(f"SRS PDF not found: {pdf_path}")
    if fitz:
        doc = fitz.open(str(path))
        return "\n".join(page.get_text() for page in doc)
    if pypdf:
        reader = pypdf.PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    raise RuntimeError("Install pymupdf or pypdf to read PDF files.")


class KeywordRetriever:
    def __init__(self, chunks: List[str], k: int = 6):
        self.chunks = chunks
        self.k = k
        self.rag_backend = "Keyword fallback"

    def invoke(self, query: str):
        q = set(re.findall(r"[a-zA-Z0-9_/-]+", query.lower()))
        scored = []
        for chunk in self.chunks:
            low = chunk.lower()
            scored.append((sum(1 for token in q if token in low), chunk))
        return [type("Doc", (), {"page_content": c}) for _, c in sorted(scored, reverse=True)[: self.k]]


def _chunks(text: str, size: int = 1200, overlap: int = 180) -> List[str]:
    text = re.sub(r"\n{3,}", "\n\n", text)
    out, i = [], 0
    while i < len(text):
        out.append(text[i : i + size])
        i += max(1, size - overlap)
    return out or [text]


def build_retriever(pdf_path: str, k: int = 6):
    text = read_pdf_text(pdf_path)
    chunks = _chunks(text)
    model_name = os.getenv("EMBEDDING_MODEL", "google/embeddinggemma-300m")
    try:
        from langchain_huggingface import HuggingFaceEmbeddings
        from langchain_community.vectorstores import FAISS
        from langchain_core.documents import Document

        embeddings = HuggingFaceEmbeddings(
            model_name="google/embeddinggemma-300m",
             model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
            )
        docs = [Document(page_content=c, metadata={"source": pdf_path}) for c in chunks]
        retriever = FAISS.from_documents(docs, embeddings).as_retriever(search_kwargs={"k": k})
        retriever.rag_backend = f"FAISS + {model_name}"
        return retriever
    except Exception as exc:
        r = KeywordRetriever(chunks, k=k)
        r.rag_backend = f"Keyword fallback because FAISS/EmbeddingGemma was unavailable: {exc}"
        return r


def retrieve_context(retriever, query: str) -> str:
    return "\n\n".join(doc.page_content for doc in retriever.invoke(query))


def normalize_requirement_json(text: str) -> str:
    text = str(text).strip()
    match = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S | re.I)
    return match.group(1).strip() if match else text
