"""High level component orchestrating state encoding and prompt generation."""

from .state_encoder import StateEncoder
from .case_retriever import CaseRetriever
from .prompt_generator import PromptGenerator

from tads.KnowledgeLayer.knowledge_layer import KnowledgeLayer
from tads.Utils.case import Problem

class SemanticProcessingLayer:
    """Combine encoder, retriever and prompt generator into one pipeline.

    Attributes
    ----------
    state_encoder:
        :class:`StateEncoder` instance used to obtain embeddings.
    case_retriever:
        Searches the case base using the generated state vector.
    prompt_generator:
        Creates a textual prompt containing past cases and the new problem.
    """

    def __init__(self, knowledgebase: KnowledgeLayer) -> None:
        """Initialise all required sub components."""
        self.state_encoder = StateEncoder()
        self.case_retriever = CaseRetriever(knowledgebase)
        self.prompt_generator = PromptGenerator()


    def generate_prompt(self, problem: Problem, k : int = 3):
        """Encode ``problem`` and build a reasoning prompt.

        Parameters
        ----------
        problem:
            Current :class:`Problem` instance describing the CPS event.

        Returns
        -------
        tuple[str, list[float]]
            The generated prompt together with the computed state vector.
        """
        state_vector = self.state_encoder.encode(problem)
        cases = self.case_retriever.retrieve_cases(state_vector, k)
        prompt = self.prompt_generator.generate_prompt(
            previous_cases=cases, current_problem=problem
        )
        return prompt, state_vector


# Backwards compatibility
CommunicationUnit = SemanticProcessingLayer
