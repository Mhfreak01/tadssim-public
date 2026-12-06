"""Utility for retrieving similar cases from the knowledge base."""

from tads.Utils.case import *
from tads.KnowledgeLayer.knowledge_layer import KnowledgeLayer



class CaseRetriever:
    """Helper for fetching similar cases from the knowledge base.

    Attributes
    ----------
    knowledgebase:
        Instance of :class:`KnowledgeLayer` used for the queries.
    """


    def __init__(self, knowledgelayer: KnowledgeLayer):
        """Create a new retriever bound to ``knowledgelayer``."""
        self.knowledgelayer = knowledgelayer


    def retrieve_cases(
        self, state_vector, k: int = 3, distance_threshold: float = 0.5
    ) -> list[Case]:
        """Retrieve the most similar cases from the knowledge base.

        Parameters
        ----------
        state_vector:
            Embedding of the current problem.
        k:
            Maximum number of cases to return.
        distance_threshold:
            Maximum allowed distance for a case to be considered relevant.

        Returns
        -------
        list[Case]
            Retrieved cases ordered by similarity.
        """
        cases = self.knowledgelayer.search_cases(state_vector, k, distance_threshold)
        return cases



