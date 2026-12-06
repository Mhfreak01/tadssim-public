"""Data models describing problems, solutions and outcomes used by the CPS."""

from pydantic import BaseModel, Field
import uuid
import datetime



# Submodelle
class Problem(BaseModel):
    """Description of the situation perceived by the CPS.

    Attributes
    ----------
    mission:
        The operative mission objective
    system:
        Robotic system used for mission-execution
    location:
        Where the problem occurred.
    terrain:
        Short description of the environment.
    sensor_event:
        Sensor reading or event that triggered the case.
    battery_level:
        Remaining battery level of the platform.
    """
    mission: str
    system: str
    location: str
    terrain: str
    sensor_event: str
    battery_level: str


    def as_embedding_input(self) -> str:
        """Convert the problem to a string suitable for embedding."""
        return f"MISS: {self.mission}, SYS: {self.system} LOC: {self.location}, TERR: {self.terrain}, SENS_EV: {self.sensor_event}, BATT: {self.battery_level}"



class Solution(BaseModel):
    """Action that was performed in response to a problem.

    Attributes
    ----------
    action_taken:
        Concrete action executed by the CPS.
    reasoning:
        Additional reasoning or context for the action.
    """

    action_taken: str
    reasoning: str



class Outcome(BaseModel):
    """Result of applying a solution.

    Attributes
    ----------
    mission_status:
        Overall mission success or failure description.
    time_penalty:
        Additional time consumed because of the action.
    energy_usage:
        Energy expended to execute the action.
    safety_impact:
        Impact on safety of the vehicle or environment.
    """

    mission_status: str
    time_penalty: str
    energy_usage: str
    safety_impact: str



class Metadata(BaseModel):
    """Auxiliary information about when and where the case occurred.

    Attributes
    ----------
    timestamp:
        ISO timestamp of when the case happened.
    agent_id:
        Identifier of the agent that recorded the case.
    environment:
        Free form description of the test environment.
    """

    timestamp: str = str(Field(default_factory=datetime.datetime.utcnow))
    agent_id: str
    environment: str


# Vollständiger Fall
class Case(BaseModel):
    """Full record of a past CPS episode.

    Attributes
    ----------
    case_id:
        Unique identifier for the case.
    problem:
        Description of the observed situation.
    solution:
        Action that was taken.
    outcome:
        Resulting outcome after executing the solution.
    metadata:
        Additional data describing when and where the case occurred.
    """

    case_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    problem: Problem
    solution: Solution
    outcome: Outcome
    metadata: Metadata

    def get_case_data(self) -> dict:
        """Build the input for the case based on its components.

        Returns
        -------
        dict
            Dictionary used as metadata when storing the case.
        """
        case_data = {
            "case_id": self.case_id,
            "mission": self.problem.mission,
            "system": self.problem.system,
            "location": self.problem.location,
            "terrain": self.problem.terrain,
            "sensor_event": self.problem.sensor_event,
            "battery_level": self.problem.battery_level,

            "action_taken": self.solution.action_taken,
            "reasoning": self.solution.reasoning,
            "mission_status": self.outcome.mission_status,
            "time_penalty": self.outcome.time_penalty,
            "energy_usage": self.outcome.energy_usage,
            "safety_impact": self.outcome.safety_impact,

            "timestamp": self.metadata.timestamp,
            "agent_id": self.metadata.agent_id,
            "environment": self.metadata.environment
        }

        return case_data
    
    def to_string(self) -> str:
        """Convert the case to a string representation."""
        return f"Case ID: {self.case_id} \n\nProblem: {self.problem} \n\nSolution: {self.solution} \n\nOutcome: {self.outcome} \n\nMetadata: {self.metadata}"


