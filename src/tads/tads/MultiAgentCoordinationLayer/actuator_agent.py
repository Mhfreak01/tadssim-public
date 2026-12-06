"""OpenAI based Actor Agent for executing CPS actions.

This module implements the Actor Agent as outlined in the README. The agent is a
wrapper around the ``openai-agents`` framework and relies on OpenAI function
calling to execute actions. The available tools directly correspond to the
allowed actions in the CPS. Results of each run are recorded in an execution log
so they can later be handed to the retention module.
"""

from __future__ import annotations

from typing import Iterable, Literal

from pydantic import BaseModel

from agents import Agent, FunctionTool, Runner
from agents.extensions.handoff_prompt import RECOMMENDED_PROMPT_PREFIX

from .models import (
    DEFAULT_ACTUATOR_EFFORT,
    DEFAULT_ACTUATOR_MODEL,
    ReasoningEffort,
    build_model_settings,
    configure_openai,
)


class ActionOutput(BaseModel):
    """Structured result returned by the actor agent.

    Attributes
    ----------
    status:
        ``"success"`` if the action could be executed, ``"error"`` otherwise.
    detail:
        Human readable description of the outcome.
    """

    action:  str
    arguments: str
    detail: str


class ActuatorAgent:
    """Actuator agent that invokes CPS actions via OpenAI function calling.

    Attributes
    ----------
    _agent:
        Wrapped :class:`Agent` performing the language model interaction.
    execution_log:
        List of textual results from executed actions.
    """

    def __init__(
        self,
        tools: Iterable[FunctionTool],
        model: str = DEFAULT_ACTUATOR_MODEL,
        mission_context: str = "",
        reasoning_effort: ReasoningEffort = DEFAULT_ACTUATOR_EFFORT,
    ):
        """Create an actor agent capable of calling ``tools``.

        Parameters
        ----------
        tools:
            Iterable of :class:`FunctionTool` objects representing allowed actions.
        model:
            OpenAI model name to use (default: ``gpt-6.1-terra``).
        mission_context:
            Additional context inserted into every prompt.
        reasoning_effort:
            ``reasoning.effort`` for the GPT-6 reasoning model.  Low by
            default because the action has already been validated.
        """
        configure_openai()

        self.execution_log: list[str] = []
        
        result_strucure = """{
                                "action": "FUNCTION",
                                "arguments": "PARAMETER",
                                "detail": "<brief explanation of what was done or what failed>"
                                }"""

        result_example = """{
                                "action": "navigateTo",
                                "arguments": "A",
                                "detail": "<brief explanation of what was done or what failed>"
                                }
                                
                            {
                                "action": "navigateTo",
                                "arguments": "B",
                                "detail": "<brief explanation of what was done or what failed>"
                                }
                            {
                                "action": "navigateTo",
                                "arguments": "C",
                                "detail": "<brief explanation of what was done or what failed>"
                                }
                            {
                                "action": "continueMission",
                                "arguments": "",
                                "detail": "<brief explanation of what was done or what failed>"
                                }    """
                            

        ACTOR_AGENT_PROMPT = f"""
                                ROLE:
                                You are an Actor Agent. Your task is to execute validated CPS actions using only the available tools.

                                MISSION CONTEXT:
                                {mission_context}
                                
                                TOOLS:
                                You have access to a predefined set of action tools. You must only invoke actions listed in this toolset.

                                PROCEDURE:

                                1. Receive an action request, which includes the action name and its arguments.
                                2. Check whether the action name matches a known tool.
                                3. If the action is supported:
                                - Use the appropriate tool with the given arguments.
                                - If arguments are missing, apply reasonable default values consistent with the action type.
                                4. If the action is not supported or cannot be executed, return an error response.

                                RESPONSE FORMAT (ActionOutput):

                                You must always return a JSON object in the following structure:

                                {result_strucure}

                                You will get a decision and translate it to a reasonable action.
                                
                                RULES:

                                - Never fabricate actions or tools.
                                - Never use external knowledge or reasoning to simulate execution.
                                - Always call tools explicitly — do not simulate or describe their effects.
                                - If execution fails (e.g., due to invalid arguments), provide a clear error description.
                                - Do not include internal logs, reasoning, or meta-comments.


                                EXAMPLE RESPONSE:
                                {result_example}
                                """




        instructions = (f"{RECOMMENDED_PROMPT_PREFIX} {ACTOR_AGENT_PROMPT}")

        self._agent = Agent(
            name="Actor Agent",
            handoff_description="Executes validated CPS actions.",
            instructions=instructions,
            tools=list(tools),
            output_type=ActionOutput,
            model=model,
            model_settings=build_model_settings(reasoning_effort, verbosity="low"),
        )

    async def run(self, input_items):
        """Execute the actor agent asynchronously."""
        result = await Runner.run(self._agent, input_items)
        if result.final_output:
            self.execution_log.append(result.final_output.detail)
        return result
