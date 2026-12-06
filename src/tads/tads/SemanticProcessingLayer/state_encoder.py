"""State Encoder for transforming raw CPS events."""

from __future__ import annotations

from tads.Utils.case import *
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

class StateEncoder:
    """Encode :class:`Problem` instances into embedding vectors.

    Attributes
    ----------
    embedding_fn:
        SentenceTransformer embedding function generating the vectors.
    """
    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        """Create a new encoder using ``model_name`` for the embeddings."""
        self.embedding_fn = SentenceTransformerEmbeddingFunction(model_name=model_name)


    def encode(self, problem: Problem):
        """Return an embedding vector for ``problem``."""
        return self.embedding_fn([problem.as_embedding_input()])[0]
