from __future__ import annotations

from typing import Iterable

from agents import FunctionTool

from tads.KnowledgeLayer.knowledge_layer import KnowledgeLayer

from .actuator_agent import ActuatorAgent
from .decision_agent import DecisionAgent
from .evaluator_agent import EvaluatorAgent
from .models import (
    DEFAULT_ACTUATOR_MODEL,
    DEFAULT_DECISION_MODEL,
    DEFAULT_EVALUATOR_MODEL,
)


class MultiAgentCoordinationLayer:
    """High level orchestrator for the three agents.

    Attributes
    ----------
    decision:
        Instance of :class:`DecisionAgent` proposing actions.
    evaluator:
        Instance of :class:`EvaluatorAgent` validating the actions.
    actor:
        Instance of :class:`ActorAgent` executing approved actions.
    knowledge_base:
        Shared :class:`KnowledgeLayer` used by all agents.
    """

    def __init__(
        self,
        tools: Iterable[FunctionTool],
        knowledge_layer: KnowledgeLayer,
        mission_context: str = "",
        model: str | None = None,
        cot: bool = True,
        cove: bool = True,
        event_url: str | None = None,
        decision_model: str | None = None,
        evaluator_model: str | None = None,
        actuator_model: str | None = None,
    ) -> None:
        """Initialise the MCL and underlying agents.

        Parameters
        ----------
        tools:
            Actions that can be executed by the actor agent.
        knowledge_base:
            Knowledge Base queried by the evaluator agent.
        mission_context:
            Context string prepended to every prompt.
        model:
            Optional OpenAI model name used for *all* agents.  Leave ``None``
            to use the per-agent defaults from :mod:`.models`
            (``gpt-6.2-sol`` for decision and evaluator, ``gpt-6.1-terra``
            for the actuator).
        cot:
            Whether to enable chain-of-thought prompting for the decision agent.
        cove:
            Whether to enable chain-of-verification prompting for the evaluator.
        event_url:
            Optional URL of the web server that receives agent events.
        decision_model, evaluator_model, actuator_model:
            Per-agent model overrides; take precedence over ``model``.
        """

        self.mission_context = mission_context
        self.knowledge_layer = knowledge_layer
        self._event_url = event_url

        self.decision = DecisionAgent(
            actions=str(tools),
            model=decision_model or model or DEFAULT_DECISION_MODEL,
            mission_context=mission_context,
            use_chain_of_thought=cot,
        )
        self.evaluator = EvaluatorAgent(
            knowledge_layer,
            model=evaluator_model or model or DEFAULT_EVALUATOR_MODEL,
            mission_context=mission_context,
            use_cove=cove,
        )
        self.actor = ActuatorAgent(
            tools,
            model=actuator_model or model or DEFAULT_ACTUATOR_MODEL,
            mission_context=mission_context,
        )

    async def _publish_event(self, agent: str, message: str, meta: dict | None = None) -> None:
        """Send an event to the optional web interface.

        The function posts the event as JSON to ``self._event_url``.  Any
        network errors are silently ignored so that the decision process is not
        blocked if the web interface is unavailable.
        """
        if not self._event_url:
            return
        payload = {
            "agent": agent,
            "message": message,
            "meta": meta or {},
        }

        def _post() -> None:
            import json
            from urllib import request

            data = json.dumps(payload).encode("utf-8")
            req = request.Request(
                self._event_url, data=data, headers={"Content-Type": "application/json"}
            )
            try:
                request.urlopen(req, timeout=1)
            except Exception:
                pass

        import asyncio
        await asyncio.to_thread(_post)

    async def run(self, event_prompt: str):
        """Run the full decision-evaluation-action cycle.

        The decision agent proposes an action including the required arguments
        and a reasoning trace. These are validated by the evaluator before the
        actor executes the action.

        Parameters
        ----------
        event_prompt:
            Prompt describing the current CPS event.

        Returns
        -------
        dict
            Results produced by decision, evaluation and actor agents.
        """
        # The initial prompt originates from the CPS, therefore it is
        # represented as a ``system`` message rather than a user input. The
        # prompt is prepended to every message sent to the decision agent so it
        # always has full context.
        base_prompt = {"role": "system", "content": event_prompt}
        messages = [base_prompt]

        decision_res = await self.decision.run(messages)
        action = decision_res.final_output.action
        arguments = decision_res.final_output.arguments
        reasoning = decision_res.final_output.reasoning
        await self._publish_event(
            "decision",
            reasoning,
            {"action": action, "arguments": arguments},
        )

        # Pass the proposed action and its reasoning from the decision agent to
        # the evaluator.  Both pieces of information are included in a single
        # ``assistant`` message, because they were generated by another agent
        # rather than a human user.
        eval_res = await self.evaluator.run(reasoning)
        await self._publish_event(
            "evaluator",
            eval_res.final_output.detail,
            {"status": eval_res.final_output.status},
        )

        actor_res = None

        decision_tries = 0
        while eval_res.final_output.status != "accepted" and decision_tries < 10:
            # If the action is not accepted, the evaluator provides feedback
            # on how to improve it.
            feedback = eval_res.final_output.detail

            # The decision agent receives the feedback and generates a new
            # action based on it.
            decision_msgs = [
                base_prompt,
                {
                    "role": "assistant",
                    "content": f"Action: {action}\nArguments: {arguments}",
                },
                {"role": "assistant", "content": feedback},
            ]
            decision_res = await self.decision.run(decision_msgs)
            action = decision_res.final_output.action
            arguments = decision_res.final_output.arguments
            reasoning = decision_res.final_output.reasoning
            await self._publish_event(
                "decision",
                reasoning,
                {"action": action, "arguments": arguments},
            )

            # The evaluator is run again with the updated action and reasoning.
            eval_res = await self.evaluator.run(
                reasoning
            )
            await self._publish_event(
                "evaluator",
                eval_res.final_output.detail,
                {"status": eval_res.final_output.status},
            )

            decision_tries += 1

        # Once the action is accepted, it is passed to the actor agent
        actor_msgs = [
            {
                "role": "assistant",
                "content": f"Action: {action}\nArguments: {arguments}",
            },
        ]
        actor_res = await self.actor.run(actor_msgs)
        if actor_res.final_output:
            await self._publish_event(
                "actor",
                actor_res.final_output.detail,
                {
                    "action": actor_res.final_output.action,
                    "arguments": actor_res.final_output.arguments,
                },
            )

        return {
            "decision": decision_res,
            "evaluation": eval_res,
            "action_result": actor_res,
            "decision_tries": decision_tries
        }


