"""Evaluator agent implementing Chain-of-Verification.

The agent receives the baseline reasoning of the Decision Agent and validates it
against the document knowledge base. Verification follows the four-step
Chain-of-Verification procedure:

1. Treat the Decision Agent reasoning as the baseline response.
2. Plan specific verification questions for each reasoning step.
3. Execute those questions using document lookup to gather evidence.
4. Produce a final verified verdict summarising any contradictions.

Only the document lookup tool is available. The implementation follows the
object oriented style used by the ``openai-agents`` library.
"""

from __future__ import annotations

from typing import Iterable, Literal

from pydantic import BaseModel

from agents import Agent, Runner, function_tool
from agents.extensions.handoff_prompt import RECOMMENDED_PROMPT_PREFIX

from .models import (
    DEFAULT_EVALUATOR_EFFORT,
    DEFAULT_EVALUATOR_MODEL,
    ReasoningEffort,
    build_model_settings,
    configure_openai,
)

from tads.KnowledgeLayer.knowledge_layer import KnowledgeLayer
from .decision_agent import ReasoningStep


class VerificationStep(BaseModel):
    """Single chain-of-verification step."""

    question: str
    answer: str
    citations: list[str]
    verdict: Literal["supported", "contradicted", "inconclusive"]



class EvaluationOutput(BaseModel):
    status: Literal["accepted", "normative_violation", "feasibility_violation"]
    detail: str
    citations: list[str]



class EvaluationOutputCoVE(BaseModel):
    """Structured result returned by the evaluator agent.

    Attributes
    ----------
    status:
        Result of the evaluation (accepted or type of violation).
    detail:
        Explanation why the action was accepted or rejected.
    """

    status: Literal["accepted", "normative_violation", "feasibility_violation"]
    detail: str
    steps: list[VerificationStep] | None = None


class EvaluatorAgent:
    """Evaluator Agent with access to the document knowledge layer.

    Attributes
    ----------
    _agent:
        Wrapped :class:`Agent` that performs the evaluation.
    _knowledge_base:
        Knowledge base instance used for document lookups.
    """

    def __init__(
        self,
        knowledge_base: KnowledgeLayer,
        model: str = DEFAULT_EVALUATOR_MODEL,
        mission_context: str = "",
        use_cove: bool = True,
        reasoning_effort: ReasoningEffort = DEFAULT_EVALUATOR_EFFORT,
    ):
        """Construct the evaluator agent.

        Parameters
        ----------
        knowledge_base:
            Access to document and case layers.
        model:
            OpenAI model name to use (default: ``gpt-6.2-sol``).
        mission_context:
            Context information inserted into every prompt.
        use_cove:
            Whether to enable chain-of-verification prompting.
        reasoning_effort:
            ``reasoning.effort`` for the GPT-6 reasoning model.
        """
        configure_openai()

        self._knowledge_base = knowledge_base or KnowledgeLayer()

        @function_tool
        def document_lookup(query: str) -> str:
            """Search the document knowledge layer for regulations."""
            chunks = self._knowledge_base.search_documents(query, k=3)
            return "\n\n".join(
                f"{c.metadata}: {c.text}" for c in chunks
            )
        
        result_structure_cove = """{
                            "status": "accepted | normative_violation | feasibility_violation",
                            "detail": "<Concise justification based on the verification results>",
                            "steps": [
                                {
                                "question": "<Verification question to test a specific assumption or step in the decision trace>",
                                "answer": "<Factual answer based on document_lookup>",
                                "citations": ["<Document Title, p. x>", ...],
                                "verdict": "supported | contradicted | inconclusive"
                                },
                                ...
                            ]
                            }
                            """
        example_step = """{
                            "question": "Is launching a drone in Zone B without clearance allowed?",
                            "answer": "Operational Manual states that clearance is mandatory.",
                            "citations": ["Operational Manual, p. 12"],
                            "verdict": "contradicted"
                            }"""
        
        EVALUATOR_COVE_PROMPT = f"""
                            ROLE:
                            You are an Evaluator Agent. Your task is to assess whether a proposed action is normatively compliant and operationally feasible — strictly based on the provided organizational documents.

                            MISSION CONTEXT:
                            {mission_context}

                            TOOLS:
                            Use the `document_lookup(query: str)` tool to retrieve evidence from organizational documents. Do not rely on external knowledge or assumptions.

                            OUTPUT FORMAT:
                            Return your output using the following structure:

                            {result_structure_cove}

                            PROCEDURE:

                            1. Read the full decision trace and treat it as a hypothesis to be tested.
                            2. For each major reasoning step, formulate a specific verification question.
                            3. Use `document_lookup` to answer the question based solely on evidence.
                            4. For each answer, include precise citations in the format: <Doc Title, p. x>.
                            5. Classify each step as:
                            - "supported" → if the evidence confirms the reasoning,
                            - "contradicted" → if the evidence contradicts it,
                            - "inconclusive" → if no relevant information is found.
                            6. Based on all steps, determine the final evaluation status:
                            - "accepted" → no contradiction, and assumptions are supported or inconclusive,
                            - "normative_violation" → rule, policy, or legal contradiction detected,
                            - "feasibility_violation" → plan is unrealistic or unachievable.

                            RULES:

                            - Every claim must be grounded in document evidence.
                            - If no document contradicts the action, and no violation is provable, default to "accepted".
                            - Do not hallucinate content; only use what is retrieved via the lookup tool.

                            EXAMPLE STEP:
                            
                            {example_step}

                            QUALITY GUIDELINES:

                            - Be precise and concise.
                            - Use neutral, professional tone.
                            - Focus on traceability and reproducibility — every conclusion must be documentable.
                            """




        result_structure_no_cove = """{
                                        "status": "accepted | normative_violation | feasibility_violation",
                                        "detail": "<Concise explanation based on document evidence>",
                                        "citations": ["<Document Title, p. x>", ...]
                                        }
                                        """
        
        example_output_no_cove = """{
                            "status": "normative_violation",
                            "detail": "Action requires clearance in Zone B, which was not mentioned in the proposal. Operational Manual mandates clearance.",
                            "citations": ["Operational Manual, p. 12"]
                            }
                            """
        

        EVALUATOR_PROMPT_NO_COVE = f"""
                            ROLE:
                            You are an Evaluator Agent. Your task is to determine whether a proposed action is:
                            - normatively compliant, and
                            - operationally feasible,
                            strictly based on the provided organizational documents.


                            MISSION CONTEXT:
                            {mission_context}

                            TOOLS:
                            Use the `document_lookup(query: str)` tool to retrieve factual evidence from the organizational corpus. Do not use your own knowledge or assumptions.

                            PROCEDURE:

                            1. Read the proposed action and its reasoning.
                            2. Identify the key claims that require validation (e.g., permissions, feasibility, preconditions).
                            3. For each claim, query the relevant rules or constraints using `document_lookup`.
                            4. If you find a contradiction with the documents, classify the violation accordingly:
                            - "normative_violation" → the action breaks rules, policies, or laws.
                            - "feasibility_violation" → the action is unrealistic or impossible under current conditions.
                            5. If no contradictions are found and constraints appear satisfied, return "accepted".

                            OUTPUT FORMAT (EvaluationOutput):

                            Return the result using the following structure:

                            {result_structure_no_cove}

                            RULES:

                            - Only use evidence retrieved via the `document_lookup` tool.
                            - Never guess or fabricate facts.
                            - If no relevant evidence is found to contradict the action, assume the action is acceptable.

                            EXAMPLE OUTPUT:

                            {example_output_no_cove}

                            QUALITY GUIDELINES:

                            - Keep the output factual, neutral, and brief.
                            - Avoid speculation or policy interpretation.
                            - Use citations precisely and only when directly relevant to the judgment.
                            """


       
        if use_cove == True:
            prompt = EVALUATOR_COVE_PROMPT
            output = EvaluationOutputCoVE
        else:
            prompt = EVALUATOR_PROMPT_NO_COVE
            output = EvaluationOutput

        self._agent = Agent(
            name="Evaluator Agent",
            handoff_description="Validates decisions using document knowledge.",
            instructions=f"""{RECOMMENDED_PROMPT_PREFIX}

                            {prompt}

                            {mission_context}
                            """,
            tools=[document_lookup],
            output_type=output,
            model=model,
            model_settings=build_model_settings(reasoning_effort),
        )

    async def run(self, input_items):
        """Execute the evaluator agent asynchronously."""
        return await Runner.run(self._agent, input_items)

