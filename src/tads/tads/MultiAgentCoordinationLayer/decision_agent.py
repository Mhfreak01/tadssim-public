"""OpenAI based Decision Agent for deriving CPS actions.

This module implements the Decision Agent as outlined in the README. The agent is a
wrapper around the ``openai-agents`` framework and uses previous cases to derive decisions.
The available tools directly correspond to the allowed actions in the CPS. The
agent returns the action to execute, the arguments for that action and a
reasoning trace explaining the decision. The reasoning trace is expressed using
chain-of-thought style when enabled.
"""

from __future__ import annotations

from pydantic import BaseModel

from agents import Agent, Runner
from agents.extensions.handoff_prompt import RECOMMENDED_PROMPT_PREFIX

from .models import (
    DEFAULT_DECISION_EFFORT,
    DEFAULT_DECISION_MODEL,
    ReasoningEffort,
    build_model_settings,
    configure_openai,
)


class DecisionOutput(BaseModel):
    action:str
    arguments:str
    reasoning:str





class ReasoningStep(BaseModel):
    """Single chain-of-thought step."""

    thought: str
    conclusion: str


class DecisionOutputCOT(BaseModel):
    """Structured result returned by the Decision Agent.

    Attributes
    ----------
    action:
        Suggested CPS action.
    arguments:
        Arguments required to execute the action.
    reasoning:
        Free-form explanation of why the action was chosen. When
        ``use_chain_of_thought`` is enabled, this contains a step-by-step
        chain-of-thought trace.
    steps:
        Optional list of structured reasoning steps provided when
        ``use_chain_of_thought`` is ``True``.
    """

    action: str
    arguments: str
    reasoning: str
    steps: list[ReasoningStep]


class DecisionAgent:
    """Decision Agent that proposes actions based on past cases.

    Attributes
    ----------
    _agent:
        Wrapped :class:`Agent` from ``openai-agents``.
    """

    def __init__(
        self,
        model: str = DEFAULT_DECISION_MODEL,
        mission_context: str = "",
        actions: str = "",
        use_chain_of_thought: bool = True,
        reasoning_effort: ReasoningEffort = DEFAULT_DECISION_EFFORT,
    ):
        """Create the underlying OpenAI agent.

        Parameters
        ----------
        model:
            OpenAI model name (default: ``gpt-6.2-sol``).
        reasoning_effort:
            ``reasoning.effort`` for the GPT-6 reasoning model.
        mission_context:
            High level mission description added to every prompt.
        actions:
            String representation of allowed actions.
        use_chain_of_thought:
            If ``True`` the agent instructs the LLM to first generate an
            ``Analysis:`` section with a chain-of-thought trace before producing
            the final action JSON.
        """
        configure_openai()

        example_final_output_cot =""" {
                                "action": "<chosen_action_name>",
                                "arguments": "<action parameters as plain string>",
                                "reasoning": "<step-by-step explanation of how and why this action was selected>",
                                "steps": [
                                    {
                                    "thought": "<Your reasoning step>",
                                    "conclusion": "<Resulting decision or filtering outcome>"
                                    },
                                    ...
                                ]
                                }"""
        
        example_output_cot = """{
                                "action": "move_to_location",
                                "arguments": "target=Zone C",
                                "reasoning": "The anomaly was detected in Zone C. Zone B is unsafe due to ongoing risk operations. The battery is sufficient for short movement. Therefore, moving to Zone C is both relevant and feasible.",
                                "steps": [
                                    {
                                    "thought": "The anomaly location is Zone C.",
                                    "conclusion": "Zone C is the relevant area to act upon."
                                    },
                                    {
                                    "thought": "Battery is sufficient for nearby movement.",
                                    "conclusion": "Movement is feasible."
                                    },
                                    {
                                    "thought": "Zone B is currently restricted due to safety constraints.",
                                    "conclusion": "Exclude Zone B from options."
                                    }
                                ]
                                }"""
        
        DECISION_AGENT_PROMPT_COT = f"""
                                ROLE:
                                You are DecisionAgent, a large language model embedded in an event-driven cyber-physical system (CPS).  
                                Your sole task is to select and return one concrete, executable CPS action that resolves the current anomaly while fully respecting the mission context.

                                MISSION CONTEXT:
                                {mission_context}

                                AVAILABLE ACTIONS:
                                {actions}

                                INPUT:
                                You receive two main elements:
                                - CURRENT PROBLEM: The anomaly to resolve, structured as input.
                                - PREVIOUS CASES: A list of problem-action pairs from earlier missions.

                                INSTRUCTIONS:

                                1. Parse the CURRENT PROBLEM and extract all explicit and implicit constraints (location, risk, resources, goals).
                                2. If PREVIOUS CASES are provided:
                                a. Rank the cases by relevance.
                                b. Extract useful solution elements.
                                c. Adapt them to the current context and constraints.
                                3. If no PREVIOUS CASES are provided:
                                a. Construct a new compliant solution using only AVAILABLE ACTIONS.

                               CHAIN OF THOUGHT:

                                - Use chain-of-thought reasoning: Solve the problem step by step, reasoning through each decision before acting.
                                - Before choosing an action, walk through your reasoning process clearly.
                                - Your explanation must contain:
                                    - reasoning: a full free-text narrative of the decision process.
                                    - steps: a structured list with each `thought` and its `conclusion`.

                                FINAL OUTPUT FORMAT (DecisionOutputCOT):
                                {example_final_output_cot}
                                

                                RULES:

                                - Only select one action.
                                - Only use actions listed in {actions}.
                                - The action must be compliant with all mission constraints.
                                - Avoid invalid, risky, or ambiguous suggestions.
                                - Do not refer to yourself or your capabilities.

                                EXAMPLE OUTPUT:

                                {example_output_cot}
                                """
        result_structure = """
                                        {
                                        "action": "<chosen_action_name>",
                                        "arguments": "<action parameters as string>",
                                        "reasoning": "<concise explanation of why this action is appropriate>"
                                        }
                            """
        example_output_no_cot = """     {
                                        "action": "move_to_location",
                                        "arguments": "target=Segment C",
                                        "reasoning": "The anomaly is located in Segment C, battery level is sufficient, and Segment C is not marked as restricted. Moving the robot there addresses the issue directly and within constraints."
                                        }
                                        
                                """
        DECISION_AGENT_PROMPT_NO_COT = f"""
                                        ROLE:
                                        You are DecisionAgent, a large language model embedded in an event-driven cyber-physical system (CPS).  
                                        Your task is to select and return exactly one executable CPS action that resolves the current anomaly, while respecting all mission rules and constraints.

                                        MISSION CONTEXT:
                                        {mission_context}

                                        AVAILABLE ACTIONS:
                                        {actions}

                                        INPUT:
                                        You receive the following structured input:
                                        - CURRENT PROBLEM: Description of the current anomaly and environmental context.
                                        - PREVIOUS CASES: A list of past situations with successful decisions (may be empty).

                                        INSTRUCTIONS:

                                        1. Understand the CURRENT PROBLEM and extract all relevant constraints (e.g., location, battery level, risk level, mission goal).
                                        2. If PREVIOUS CASES are provided:
                                        - Identify the most similar case(s).
                                        - Reuse or adapt the previously successful solution, only if it fully fits the current context.
                                        3. If no suitable case is available:
                                        - Construct a new, compliant action using only the listed AVAILABLE ACTIONS.

                                        REASONING STYLE:

                                        - Do NOT use chain-of-thought reasoning.
                                        - Provide one clear reasoning paragraph that justifies the action selected.
                                        - Avoid step-by-step internal thoughts or multiple conclusions.

                                        OUTPUT FORMAT (DecisionOutput):

                                        Return your result in the following JSON structure:

                                        {result_structure}

                                        RULES:

                                        - Select only one action.
                                        - Only use the actions listed in {actions}.
                                        - Your choice must comply with all constraints in the mission context.
                                        - Do not speculate or invent actions.
                                        - Do not include any internal thoughts or meta-commentary.

                                        EXAMPLE OUTPUT:

                                        {example_output_no_cot}                                    
                                        """




        if use_chain_of_thought == True:
            output = DecisionOutputCOT
            prompt = DECISION_AGENT_PROMPT_COT
        
        else:
            output = DecisionOutput
            prompt = DECISION_AGENT_PROMPT_NO_COT



        instructions = f""" {RECOMMENDED_PROMPT_PREFIX} {prompt} """

        self._agent = Agent(
            name="Decision Agent",
            handoff_description="Derives CPS actions from context.",
            instructions=instructions,
            output_type=output,
            model=model,
            model_settings=build_model_settings(reasoning_effort),
        )

    async def run(self, input_items):
        """Execute the decision agent asynchronously."""
        return await Runner.run(self._agent, input_items)
