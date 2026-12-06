"""
Case-Based Memory Layer implemented with ChromaDB.

In this module the `CaseBasedMemoryLayer' is implemented, which provides a persistent storage for cases.
It is used to store and retrieve cases based on their similarity to a given problem.

"""

from __future__ import annotations

from typing import List

# Importing the necessary Type Models for Cases
from tads.Utils.case import *

# Importing ChromaDB for persistent storage, similarity search, and embedding functions
import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

class CaseKnowledge:
    """Persistent storage for past cases based on ChromaDB.

    Attributes
    ----------
    _client:
        :class:`chromadb.PersistentClient` managing the database files.
    _collection:
        Collection object used for storing and searching cases.
    """

    def __init__(self, db_path: str = "src/CaseKnowledge.db") -> None:
        """Create or open the underlying Chroma collection.

        Parameters
        ----------
        db_path:
            File path where the collection should be stored.
        """
        self._client = chromadb.PersistentClient(path=db_path)
        self._collection = self._client.get_or_create_collection(name="CaseKnowledge")

    def add_case(self, case: Case, state_vector) -> str:
        """Store ``case`` together with its embedding.

        Parameters
        ----------
        case:
            The :class:`Case` instance to store.
        state_vector:
            Pre-computed embedding of ``case.problem``.
        """
        cid = case.case_id

        # Convert the problem to a string suitable for embedding
        problem = case.problem
        doc = problem.as_embedding_input()

        self._collection.add(
            documents=[doc],
            ids=[cid],
            embeddings=state_vector,
            metadatas=[case.get_case_data()],
        )

        return f"New Case {cid} has been added to the Case-Based Memory Layer"


    def similarity_search(self, state_vector, distance_threshold: float = 0.5, k: int = 3) -> list[Case]:
        """Return the most relevant cases for the given ``state_vector``.

        Parameters
        ----------
        state_vector:
            Embedding representing the current problem.
        distance_threshold:
            Only cases with a smaller distance are returned.
        k:
            Maximum number of results to return.
        """
        result = self._collection.query(query_embeddings=state_vector, n_results=k)
        episodes: List[Case] = []

        # Check if Results are not empty
        if result["metadatas"] and result["ids"] and result["distances"]:
            for meta, cid, dist in zip(result["metadatas"][0], result["ids"][0], result["distances"][0]):

                if dist < distance_threshold:  # Threshold for distance

                    retrieved_problem = Problem(
                        mission=str(meta['mission']),
                        system=str(meta['system']),
                        location=str(meta["location"]),
                        terrain=str(meta["terrain"]),
                        sensor_event=str(meta["sensor_event"]),
                        battery_level=str(meta["battery_level"]),
                    )

                    retrieved_solution = Solution(
                        action_taken=str(meta["action_taken"]),
                        reasoning=str(meta["reasoning"])
                    )

                    retrieved_outcome = Outcome(
                        mission_status=str(meta["mission_status"]),
                        time_penalty=str(meta["time_penalty"]),
                        energy_usage=str(meta["energy_usage"]),
                        safety_impact=str(meta.get("safety_impact", "unknown"))
                    )

                    retrieved_metadata = Metadata(
                        timestamp=str(meta.get("timestamp")),
                        agent_id=str(meta.get("agent_id", "unknown")),
                        environment=str(meta.get("environment", "unknown"))
                    )

                    episodes.append(
                        Case(
                            case_id=cid,
                            problem=retrieved_problem,
                            solution=retrieved_solution,
                            outcome=retrieved_outcome,
                            metadata=retrieved_metadata
                        )
                    )

        return episodes
