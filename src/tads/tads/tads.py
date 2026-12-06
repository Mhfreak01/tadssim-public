#!/usr/bin/env python3
# coding: utf-8
"""
ROS 2 Humble + asyncio Brücke:
* Sync‑Callback ➜ asyncio.Queue
* Hintergrund‑Coroutine macht Heavy‑Lifting & OpenAI‑Calls
"""

import asyncio, threading, rclpy, os
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from tads_msgs.msg import Problem, Decision
from collections import deque  # nur noch für Typ‑Hint
from typing import Literal

# --- eigene Layer ------------------------------------------------------------
from agents import function_tool
from tads.MultiAgentCoordinationLayer.multi_agent_coordination_layer import (
    MultiAgentCoordinationLayer,
)
from tads.SemanticProcessingLayer.semantic_processing_layer import (
    SemanticProcessingLayer,
)
from tads.KnowledgeLayer.knowledge_layer import KnowledgeLayer
from tads.Utils.case import Problem as CaseProblem
from tads.Utils.mission import MISSION_CONTEXT


class TADSNode(Node):
    """ROS‑Node, der intern komplett asynchron arbeitet."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        super().__init__("tads_node")
        self.loop = loop
        self.queue: asyncio.Queue[Problem] = asyncio.Queue()
        # Anomalietypen, für die eine Entscheidung wartet oder gerade läuft.
        # Weitere Meldungen desselben Typs werden verworfen, sonst stauen sich
        # bei einer sichtbaren Mine Dutzende gleicher Entscheidungen auf.
        self._pending_types: set[str] = set()

        # ROS‑Topics ----------------------------------------------------------
        self.create_subscription(Problem, "/anomaly", self._anomaly_callback, 10)
        self._pub = self.create_publisher(Decision, "/decision", 10)

        # Zustand der Plattform, der in jeden Fall eingeht. Die Simulation
        # liefert keinen Batteriestand, deshalb ist er ein Parameter.
        self.declare_parameter("mission", "Mine detection")
        self.declare_parameter("system", "Rover")
        self.declare_parameter("location", "Urban Forest")
        self.declare_parameter("terrain", "Uneven")
        self.declare_parameter("battery_level", "100%")
        # Web-Monitor: Events der Agenten werden per HTTP an diese URL gesendet.
        # Default ist der lokale tads_web-Server; MCL_EVENT_URL überschreibt den
        # Default, ein leerer String schaltet das Senden ab. Ist kein Server
        # erreichbar, wird das still ignoriert.
        self.declare_parameter(
            "event_url", os.getenv("MCL_EVENT_URL", "http://localhost:8000/event")
        )

        # Tool für den Actuator Agent. Als Closure definiert, damit der Logger
        # des Nodes erreichbar ist.
        node = self

        @function_tool
        def navigateTo(location: Literal["A", "B", "C", "D"]) -> str:
            """Navigate the rover to one of the four fixed coordination points A, B, C or D."""
            node.get_logger().info(f"Navigiere zu {location}.")
            return f"navigateTo({location}) acknowledged"

        @function_tool
        def continueMission() -> str:
            """Take no new navigation command: the rover keeps its current route and mission. Use when the anomaly needs no reaction, e.g. low confidence, no threat, or when moving would be unsafe."""
            node.get_logger().info("Mission wird fortgesetzt.")
            return "continueMission acknowledged"

        self.navigateTo = navigateTo
        self.continueMission = continueMission

        # Layer‑Init ----------------------------------------------------------
        self.kl = KnowledgeLayer()
        self.spl = SemanticProcessingLayer(self.kl)
        self.mcl = MultiAgentCoordinationLayer(
            tools=[self.navigateTo, self.continueMission],
            knowledge_layer=self.kl,
            mission_context=MISSION_CONTEXT,
            # Models: per-agent defaults from MultiAgentCoordinationLayer/models.py
            # (gpt-6.2-sol for decision/evaluator, gpt-6.1-terra for the actuator).
            cot=True,
            cove=True,
            event_url=str(self.get_parameter("event_url").value) or None,
        )
        self.get_logger().info(
            f"Web-Monitor: {self.get_parameter('event_url').value or 'aus'}"
        )

        # Hintergrund‑Coroutine starten
        self.loop.create_task(self._worker())
        self.get_logger().info("TADSNode bereit. (async‑Bridge aktiv)")

    # --------------------------------------------------------------------- #
    # ROS → asyncio Bridge
    # --------------------------------------------------------------------- #

    def _anomaly_callback(self, msg: Problem) -> None:
        """Schneller, *synchroner* ROS‑Callback → legt Nachricht in Queue."""
        if msg.anomaly_type in self._pending_types:
            self.get_logger().info(
                f"Anomalie '{msg.anomaly_type}' verworfen – Entscheidung dazu läuft bereits",
                throttle_duration_sec=10.0,
            )
            return
        self._pending_types.add(msg.anomaly_type)
        self.get_logger().debug("Anomaly empfangen")
        self.loop.call_soon_threadsafe(self.queue.put_nowait, msg)

    async def _worker(self) -> None:
        """Bearbeitet eingehende Anomalien seriell im asyncio‑Kontext."""
        while rclpy.ok():
            problem_msg = await self.queue.get()
            try:
                await self._handle_problem(problem_msg)
            except Exception as exc:  # eine fehlgeschlagene Entscheidung darf den Worker nicht beenden
                self.get_logger().error(f"Entscheidung fehlgeschlagen: {exc!r}")
            finally:
                self._pending_types.discard(problem_msg.anomaly_type)

    async def _handle_problem(self, problem_msg: Problem) -> None:
        """Aufwändige Entscheidungslogik – darf beliebig `await` nutzen."""
        param = lambda name: str(self.get_parameter(name).value)
        case = CaseProblem(
            mission=param("mission"),
            system=param("system"),
            location=param("location"),
            terrain=param("terrain"),
            sensor_event=(
                f"{problem_msg.anomaly_type} detected "
                f"(detector confidence {problem_msg.confidence:.2f})"
            ),
            battery_level=param("battery_level"),
        )
        self.get_logger().info(f"Anomalie: {case.sensor_event}")

        prompt, _ = self.spl.generate_prompt(case)
        result = await self.mcl.run(prompt)

        decision = result["decision"].final_output
        evaluation = result["evaluation"].final_output
        action_result = (
            result["action_result"].final_output if result["action_result"] else None
        )

        self.get_logger().info(
            f"Entscheidung: {decision} ")
        self.get_logger().info(
            f"Aktion: {action_result} ")

        msg = Decision()
        msg.action_name = action_result.action if action_result else "No action taken"
        msg.params = action_result.arguments if action_result else ""

        self._pub.publish(msg)


# ------------------------------------------------------------------------- #
# Main – startet Event‑Loop und ROS‑Executor nebeneinander
# ------------------------------------------------------------------------- #
def main() -> None:
    rclpy.init()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    node = TADSNode(loop)
    executor = MultiThreadedExecutor(num_threads=2)
    executor.add_node(node)

    # ROS Executor läuft in Hintergrund‑Thread
    ros_thread = threading.Thread(target=executor.spin, daemon=True)
    ros_thread.start()

    try:
        loop.run_forever()  # hier laufen alle `await`‑Aufrufe
    except KeyboardInterrupt:
        pass
    finally:
        node.get_logger().info("Shutting down…")
        executor.shutdown()
        node.destroy_node()
        rclpy.shutdown()
        loop.stop()


if __name__ == "__main__":
    main()
