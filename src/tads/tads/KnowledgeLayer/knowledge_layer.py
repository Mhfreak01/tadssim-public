"""Convenience wrapper exposing both document and case memory layers."""

from __future__ import annotations

from typing import Iterable

from .document_knowledge import DocumentKnowledge
from .case_knowledge import CaseKnowledge, Case, Problem


class KnowledgeLayer:
    """Unified access to document and case-based layers.

    Attributes
    ----------
    document_layer:
        :class:`DocumentKnowledge` handling regulatory documents.
    case_layer:
        :class:`CaseKnowledge` storing past episodes.
    """

    def __init__(
        self,
        doc_db_path: str = "src/Document_Knowledge_Layer.db",
        case_db_path: str = "src/Case_Based_Memory_Layer.db",
    ) -> None:
        """Create the two underlying database layers.

        Parameters
        ----------
        doc_db_path:
            Path to the persistent document database.
        case_db_path:
            Path to the persistent case database.
        """
        self.document_layer = DocumentKnowledge(doc_db_path)
        self.case_layer = CaseKnowledge(case_db_path)

    # Document layer helpers
    def ingest_documents(self, directory: str) -> int:
        """Ingest PDF documents into the document layer.

        Parameters
        ----------
        directory:
            Directory containing PDF files to ingest.

        Returns
        -------
        int
            Number of chunks added to the database.
        """
        return self.document_layer.ingest_pdfs(directory)

    def search_documents(self, query: str, k: int = 3):
        """Retrieve relevant document chunks.

        Parameters
        ----------
        query:
            Natural language query string.
        k:
            Maximum number of chunks to return.
        """
        return self.document_layer.similarity_search(query, k)

    # Case layer helpers
    def add_case(self, case: Case, state_vector) -> str:
        """Store a new case in the case layer."""
        return self.case_layer.add_case(case, state_vector)

    def search_cases(
        self, state_vector, k: int = 3, distance_threshold: float = 0.5
    ) -> list[Case]:
        """Retrieve similar cases from memory.

        Parameters
        ----------
        state_vector:
            Embedding representing the current problem.
        k:
            Maximum number of cases to return.
        distance_threshold:
            Similarity threshold for a case to be included.
        """
        return self.case_layer.similarity_search(state_vector, distance_threshold, k)

