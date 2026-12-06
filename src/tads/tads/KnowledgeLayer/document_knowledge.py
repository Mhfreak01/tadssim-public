"""Document Knowledge Layer based on ChromaDB.

This module demonstrates how regulatory documents can be stored and queried using
ChromaDB with a SentenceTransformer embedding. PDF documents are loaded,
split into smaller chunks and added to a persistent database.
The implementation mirrors the example shown in the thesis.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import List

from tqdm import tqdm
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

import tiktoken

@dataclass
class DocumentChunk:
    """Smallest unit of a document stored in the knowledge layer."""

    id: str
    text: str
    metadata: dict


class DocumentKnowledge:
    """Wrapper around a persistent Chroma collection.

    Attributes
    ----------
    embedding_fn:
        SentenceTransformer embedding used to vectorise text chunks.
    _client:
        Underlying :class:`chromadb.PersistentClient` instance.
    _collection:
        Persistent collection used for storage and retrieval.
    """

    def __init__(self, db_path: str = "src/DocumentKnowledge.db") -> None:
        self.embedding_fn = SentenceTransformerEmbeddingFunction(model_name="BAAI/bge-base-en-v1.5")
        self._client = chromadb.PersistentClient(path=db_path)
        self._collection = self._client.get_or_create_collection(
            name="DocumentKnowledge", embedding_function=self.embedding_fn #type: ignore[call-arg]
        )

    def ingest_pdfs(self, directory: str) -> int:
        """Load all PDF files from a directory and store their chunks.

        Parameters
        ----------
        directory:
            Path to the directory containing PDF files.

        Returns
        -------
        int
            Number of document chunks inserted into the collection.
        """
        pdf_dir = Path(directory)
        if not pdf_dir.exists():
            raise FileNotFoundError(f"Verzeichnis {pdf_dir} nicht gefunden.")

        text_splitter = RecursiveCharacterTextSplitter.from_tiktoken_encoder(
            chunk_size=300, chunk_overlap=100
        )

        all_chunks: List[Document] = []
        for pdf_file in tqdm(list(pdf_dir.glob("*.pdf")), desc="PDF-Dateien einlesen"):
            loader = PyPDFLoader(str(pdf_file))
            pages = loader.load()
            for idx, page in enumerate(pages):
                meta = {"source": pdf_file.stem, "page": idx + 1}
                doc = Document(page_content=page.page_content, metadata=meta)
                all_chunks.extend(text_splitter.split_documents([doc]))


        ids = [str(uuid.uuid4()) for _ in all_chunks]


        # o200k_base is the tokenizer of the current GPT-4o/GPT-5/GPT-6 families.
        encoding = tiktoken.get_encoding("o200k_base")

        # Initialisierung
        total_tokens = 0
        chunk_token_lengths = []

        for chunk in all_chunks:
            token_count = len(encoding.encode(chunk.page_content))
            chunk_token_lengths.append(token_count)
            total_tokens += token_count

        # Ausgabe
        print(f"Anzahl Chunks: {len(all_chunks)}")
        print(f"Gesamtanzahl Tokens: {total_tokens}")
        print(f"Durchschnitt Tokens pro Chunk: {total_tokens / len(all_chunks):.2f}")
        print(f"Max Tokens in einem Chunk: {max(chunk_token_lengths)}")
        print(f"Min Tokens in einem Chunk: {min(chunk_token_lengths)}")


        self._collection.add(
            documents=[c.page_content for c in all_chunks],
            ids=ids,
            metadatas=[c.metadata for c in all_chunks],
        )
        return len(all_chunks)


    def similarity_search(self, query: str, k: int = 3) -> List[DocumentChunk]:
        """Return the most relevant chunks for the query.

        Parameters
        ----------
        query:
            Natural language search string.
        k:
            Maximum number of results to return.
        """
        result = self._collection.query(query_texts=[query], n_results=k)
        chunks = []
        if result["documents"] and result["metadatas"] and result["ids"]:
            for txt, meta, cid in zip(result["documents"][0], result["metadatas"][0], result["ids"][0]):
                chunks.append(DocumentChunk(id=cid, text=txt, metadata=dict(meta)))
        return chunks
