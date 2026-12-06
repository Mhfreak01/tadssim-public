"""Prompt Generator generating LLM Decision Core prompts."""

from __future__ import annotations
from tads.Utils.case import *


class PromptGenerator:
    """Assemble prompts for the LLM decision agent.

    Parameters
    ----------
    header_information:
        Constant text inserted at the beginning of every prompt.
    """

    def __init__(self, header_information: str = ""):
        """Create a generator with a constant header."""
        self.header = header_information
        
    
    def generate_prompt(self, current_problem: Problem, previous_cases: list[Case]) -> str:
        """Create a new reasoning prompt.

        Parameters
        ----------
        current_problem:
            Description of the newly observed anomaly.
        previous_cases:
            List of relevant past :class:`Case` objects.

        Returns
        -------
        str
            Prompt string for the LLM decision core.
        """
        prompt = self.header

        # Previous Cases will be parsed into the prompt
        prompt += "\n[PREVIOUS CASES]\n\n"
        for case in previous_cases:
            prompt += case.to_string()
            prompt +="\n\n" 

        # Add current problem
        prompt += "[CURRENT PROBLEM]\n\n"
        prompt += f"{current_problem}"

        return prompt
