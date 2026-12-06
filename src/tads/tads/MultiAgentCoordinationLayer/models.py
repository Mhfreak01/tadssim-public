"""Central OpenAI model configuration for the TADS agents.

All three agents of the Multi-Agent Coordination Layer (decision, evaluator,
actuator) take their default model and reasoning settings from this module so
that a model migration only has to happen in one place.

Model choice (OpenAI model catalogue, December 2026)
----------------------------------------------------
* ``gpt-6.2-sol``   -- OpenAI's recommended model for agents: strong reasoning,
  tool calling and structured outputs at moderate cost.  Used for the decision
  and evaluator agents, which carry the actual reasoning load.
* ``gpt-6.1-terra`` -- fast, cost-efficient model with tool calling.  Used for
  the actuator agent, which only has to translate an already validated action
  into a function call.
* ``gpt-6.2-astra`` -- the most capable model; opt in for the decision agent
  when quality matters more than latency and cost.

The previously used ``o3-mini``/``o4-mini`` were shut down on 2026-10-23 and
``gpt-4o``/``gpt-4o-mini`` are retired on 2027-01-14.

GPT-6 models are reasoning models: ``temperature``/``top_p`` must not be set,
the reasoning depth is controlled via ``reasoning.effort`` and tool calling
requires the Responses API (not Chat Completions).
"""

from __future__ import annotations

import os
from typing import Literal

from openai import AsyncOpenAI
from openai.types.shared import Reasoning

from agents import ModelSettings, set_default_openai_api, set_default_openai_client

ReasoningEffort = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"]
Verbosity = Literal["low", "medium", "high"]

# Model IDs ------------------------------------------------------------------
FLAGSHIP_MODEL = "gpt-6.2-astra"
AGENT_MODEL = "gpt-6.2-sol"
FAST_MODEL = "gpt-6.1-terra"

DEFAULT_DECISION_MODEL = AGENT_MODEL
DEFAULT_EVALUATOR_MODEL = AGENT_MODEL
DEFAULT_ACTUATOR_MODEL = FAST_MODEL

# Reasoning effort per agent role ------------------------------------------
# Decision: derives the action and a reasoning trace -> deep reasoning.
# Evaluator: chain-of-verification against document knowledge -> medium.
# Actuator: maps a validated action onto a tool call -> low latency.
DEFAULT_DECISION_EFFORT: ReasoningEffort = "high"
DEFAULT_EVALUATOR_EFFORT: ReasoningEffort = "medium"
DEFAULT_ACTUATOR_EFFORT: ReasoningEffort = "low"

_configured = False


def configure_openai() -> None:
    """Register the shared OpenAI client and select the Responses API.

    Safe to call multiple times; the configuration is applied once per
    process.  The Responses API is mandatory because GPT-6 models only
    support tool calling (function calling) on that endpoint.
    """
    global _configured
    if _configured:
        return
    client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    set_default_openai_client(client)
    set_default_openai_api("responses")
    _configured = True


def build_model_settings(
    effort: ReasoningEffort,
    verbosity: Verbosity | None = None,
) -> ModelSettings:
    """Create ``ModelSettings`` for a GPT-6 reasoning model.

    Parameters
    ----------
    effort:
        Reasoning effort passed as ``reasoning.effort``.
    verbosity:
        Optional verbosity of the final answer.  Agents that return
        structured output usually leave this unset.
    """
    return ModelSettings(reasoning=Reasoning(effort=effort), verbosity=verbosity)
