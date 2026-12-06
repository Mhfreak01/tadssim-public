#!/usr/bin/env python3
"""
ROS 2 Humble Node – Viereck (A → B → C → D → A) mit Abbruch bei Anomalie
===========================================================================

Der Node schickt nacheinander Navigationsziele an Nav2 (``/navigate_to_pose``).
Bevor das erste Ziel gesendet wird, wartet er, bis Nav2 wirklich einsatzbereit
ist:

1. der Action-Server ``/navigate_to_pose`` ist erreichbar,
2. der Nav2-Lifecycle-Manager meldet über ``<manager>/is_active``, dass alle
   verwalteten Knoten aktiv sind (vorher lehnt der ``bt_navigator`` jedes Ziel
   kommentarlos ab),
3. die Transformation ``map -> base_link`` existiert (Lokalisierung läuft).

Abgelehnte Ziele werden nicht übersprungen, sondern nach einer Wartezeit erneut
gesendet. Sobald auf ``/anomaly`` eine Meldung eintrifft, wird das aktive Ziel
abgebrochen und die Fahrt pausiert, bis auf ``/decision`` die Entscheidung der
Agenten eintrifft: ``continueMission`` setzt die Fahrt beim unterbrochenen Ziel
fort (weitere Anomalien werden für ``anomaly_cooldown`` Sekunden ignoriert),
jede andere Aktion (``navigateTo``) beendet die Quadratfahrt, Nav2 fährt dann
das Ziel der Agenten.

Parameter (siehe ``launch/square_nav.launch.py``):
  origin                  [x, y, yaw]: Ecke A des Quadrats im ``map``-Frame
  side_len                Kantenlänge in Metern
  loops                   Anzahl der Runden
  xy_goal_tolerance       Zieltoleranz [m], wird im controller_server gesetzt
  yaw_goal_tolerance_deg  Zieltoleranz [deg], wird im controller_server gesetzt
  anomaly_cooldown        Sekunden nach continueMission, in denen Anomalien ignoriert werden
  goal_retry_delay        Wartezeit [s] vor dem erneuten Senden eines
                          abgelehnten Ziels
  max_goal_retries        Versuche pro Ziel, bevor es als fehlgeschlagen gilt
  lifecycle_manager       Name des Nav2-Lifecycle-Managers
  goal_checker            Name des Goal-Checker-Plugins im controller_server
  global_frame / robot_frame  Frames für die TF-Prüfung
"""
import math

import rclpy
from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseStamped
from nav2_msgs.action import NavigateToPose
from rcl_interfaces.msg import Parameter, ParameterType, ParameterValue
from rcl_interfaces.srv import SetParameters
from rclpy.action import ActionClient
from rclpy.duration import Duration
from rclpy.logging import get_logger
from rclpy.node import Node
from rclpy.time import Time
from std_srvs.srv import Trigger
from tf2_ros import Buffer, TransformListener

from rover_square_nav.quaternation import quaternion_from_euler
from tads_msgs.msg import Problem, Decision


class MultiGoalNav(Node):
    """Sendet Navigationsziele für ein Quadrat mit Rückkehr an Nav2.
    Pause bei einer Anomalie; Fortsetzung oder Übergabe je nach /decision.
    """

    # ----------------------------- INITIALISIERUNG -----------------------------
    def __init__(self) -> None:
        super().__init__("multi_goal_nav")

        # Separate Logger
        self.log_info = self.get_logger()                        # INFO
        self.log_warn = get_logger(f"{self.get_name()}_warn")    # WARN
        self.log_error = get_logger(f"{self.get_name()}_error")  # ERROR

        # Parameter
        self.declare_parameter("origin", [0.0, 0.0, 0.0])
        self.declare_parameter("side_len", 10.0)
        self.declare_parameter("loops", 1)
        self.declare_parameter("xy_goal_tolerance", 0.5)
        self.declare_parameter("yaw_goal_tolerance_deg", 30.0)
        self.declare_parameter("anomaly_cooldown", 30.0)
        self.declare_parameter("goal_retry_delay", 3.0)
        self.declare_parameter("max_goal_retries", 20)
        self.declare_parameter("lifecycle_manager", "lifecycle_manager_navigation")
        self.declare_parameter("goal_checker", "goal_checker")
        self.declare_parameter("global_frame", "map")
        self.declare_parameter("robot_frame", "base_link")

        origin = list(self.get_parameter("origin").value)
        if len(origin) != 3:
            raise ValueError("Parameter 'origin' muss [x, y, yaw] enthalten")
        side_len = float(self.get_parameter("side_len").value)
        loops = max(1, int(self.get_parameter("loops").value))
        self._xy_tol = float(self.get_parameter("xy_goal_tolerance").value)
        self._yaw_tol_deg = float(self.get_parameter("yaw_goal_tolerance_deg").value)
        self._anomaly_cooldown = float(self.get_parameter("anomaly_cooldown").value)
        self._retry_delay = float(self.get_parameter("goal_retry_delay").value)
        self._max_retries = int(self.get_parameter("max_goal_retries").value)
        manager = str(self.get_parameter("lifecycle_manager").value).strip("/")
        self._goal_checker = str(self.get_parameter("goal_checker").value)
        self._global_frame = str(self.get_parameter("global_frame").value)
        self._robot_frame = str(self.get_parameter("robot_frame").value)

        # Action-Client Nav2
        self._ac = ActionClient(self, NavigateToPose, "/navigate_to_pose")

        # Nav2-Lifecycle-Manager: meldet, ob alle Nav2-Knoten aktiv sind
        self._is_active_cli = self.create_client(Trigger, f"/{manager}/is_active")
        self._is_active_future = None
        self._lifecycle_active = False

        # Parameter-Client – Goal-Checker des controller_server
        self._param_cli = self.create_client(SetParameters, "/controller_server/set_parameters")
        self._tolerance_set = False

        # TF: Lokalisierung (map -> base_link) muss stehen
        self._tf_buffer = Buffer()
        self._tf_listener = TransformListener(self._tf_buffer, self)

        # Ziele (A-B-C-D-A, ggf. mehrere Runden)
        self._goals = self._create_square_goals(origin, side_len, loops)
        self._idx = 0
        self._reached = 0
        self._failed = 0
        self._retries = 0

        # Status
        self._current_goal_handle = None  # Handle des aktiven Goals
        self._goal_in_flight = False
        self._navigation_aborted = False  # wird true, wenn die Agenten die Navigation übernehmen
        self._paused = False              # Anomalie gemeldet, Entscheidung steht aus
        self._anomaly_ignore_until = None # nach continueMission: Anomalien ignorieren bis
        self._paused_ticks = 0
        self._nav2_ready = False
        self._next_send_time = None       # frühester Zeitpunkt für den nächsten Versuch
        self._wait_ticks = 0

        self.log_info.info(
            f"Quadrat: Ecke A=({origin[0]:.1f}, {origin[1]:.1f}), Kante={side_len:.1f} m, "
            f"Runden={loops}, {len(self._goals)} Ziele"
        )

        # Zyklischer Timer: Bereitschaft prüfen und Ziele versenden
        self._tick = self.create_timer(1.0, self._tick_cb)

        # Anomalie- und Entscheidungs-Subscription
        self._anom_sub = self.create_subscription(Problem, "/anomaly", self._anomaly_cb, 10)
        self._dec_sub = self.create_subscription(Decision, "/decision", self._decision_cb, 10)

    # ------------------------- GOAL-ERZEUGUNG  -----------------------------
    @staticmethod
    def _pose(x: float, y: float, yaw: float) -> PoseStamped:
        q = quaternion_from_euler(0.0, 0.0, yaw)
        ps = PoseStamped()
        ps.header.frame_id = "map"
        ps.pose.position.x = float(x)
        ps.pose.position.y = float(y)
        (ps.pose.orientation.x, ps.pose.orientation.y,
         ps.pose.orientation.z, ps.pose.orientation.w) = (float(v) for v in q)
        return ps

    def _create_square_goals(self, origin, side: float, loops: int):
        ox, oy, yaw = (float(v) for v in origin)
        c, s = math.cos(yaw), math.sin(yaw)

        def corner(dx: float, dy: float) -> PoseStamped:
            # Quadrat um yaw gedreht, Ecke A liegt im Ursprung
            return self._pose(ox + c * dx - s * dy, oy + s * dx + c * dy, yaw)

        a, b, cc, d = corner(0.0, 0.0), corner(0.0, side), corner(side, side), corner(side, 0.0)
        goals = [a]
        for _ in range(loops):
            goals += [b, cc, d, a]
        return goals

    # ------------------------- BEREITSCHAFT VON NAV2  -----------------------------
    def _check_nav2_ready(self) -> bool:
        """Prüft nicht-blockierend, ob Nav2 Ziele annehmen kann."""
        missing = []

        if not self._ac.server_is_ready():
            missing.append("/navigate_to_pose nicht erreichbar")

        if not self._lifecycle_active:
            if self._is_active_future is None:
                if self._is_active_cli.service_is_ready():
                    self._is_active_future = self._is_active_cli.call_async(Trigger.Request())
                else:
                    missing.append(f"{self._is_active_cli.srv_name} nicht erreichbar")
            elif self._is_active_future.done():
                res = self._is_active_future.result()
                self._is_active_future = None
                if res is not None and res.success:
                    self._lifecycle_active = True
                    self.log_info.info("Nav2-Lifecycle-Manager meldet: alle Knoten aktiv")
            if not self._lifecycle_active and not missing:
                missing.append("Nav2-Knoten noch nicht aktiv (Lifecycle-Manager)")

        if not self._tf_buffer.can_transform(self._global_frame, self._robot_frame, Time()):
            missing.append(f"TF {self._global_frame} -> {self._robot_frame} fehlt (Lokalisierung)")

        if missing:
            self._wait_ticks += 1
            if self._wait_ticks == 1 or self._wait_ticks % 10 == 0:
                self.log_info.info("Warte auf Nav2: " + "; ".join(missing))
            return False

        self._wait_ticks = 0
        return True

    # ------------------------- PARAMETER-ANPASSUNG  -----------------------------
    def _set_goal_tolerance(self) -> None:
        if self._tolerance_set:
            return
        if not self._param_cli.service_is_ready():
            self.log_warn.warn("/controller_server/set_parameters nicht erreichbar – behalte Standard-Toleranz bei")
            self._tolerance_set = True
            return

        req = SetParameters.Request()
        req.parameters = [
            Parameter(name=f"{self._goal_checker}.xy_goal_tolerance",
                      value=ParameterValue(type=ParameterType.PARAMETER_DOUBLE, double_value=self._xy_tol)),
            Parameter(name=f"{self._goal_checker}.yaw_goal_tolerance",
                      value=ParameterValue(type=ParameterType.PARAMETER_DOUBLE,
                                           double_value=math.radians(self._yaw_tol_deg))),
        ]
        self._param_cli.call_async(req).add_done_callback(self._tolerance_cb)
        self._tolerance_set = True

    def _tolerance_cb(self, future) -> None:
        res = future.result()
        if res is None or not all(r.successful for r in res.results):
            reasons = "; ".join(r.reason for r in (res.results if res else []) if not r.successful)
            self.log_warn.warn(f"Zieltoleranz konnte nicht gesetzt werden: {reasons or 'keine Antwort'}")
        else:
            self.log_info.info(
                f"Zieltoleranz gesetzt: xy={self._xy_tol} m, yaw={self._yaw_tol_deg} °"
            )

    # ------------------------- ANOMALIE-HANDLING  -----------------------------
    def _anomaly_cb(self, msg: Problem) -> None:
        """Anomalie gemeldet: aktives Ziel abbrechen und auf die Entscheidung warten."""
        if self._navigation_aborted or self._paused:
            return  # schon übergeben bzw. schon pausiert

        if (self._anomaly_ignore_until is not None
                and self.get_clock().now() < self._anomaly_ignore_until):
            return  # Mission wurde gerade fortgesetzt, dieselbe Anomalie nicht erneut melden

        self.log_warn.warn(
            f"⚠️  Anomalie entdeckt ({msg.anomaly_type}, {msg.confidence:.2f}) – "
            "Fahrt pausiert, warte auf Entscheidung der Agenten"
        )
        self._paused = True
        self._paused_ticks = 0

        if self._current_goal_handle is not None:
            self._current_goal_handle.cancel_goal_async()

    def _decision_cb(self, msg: Decision) -> None:
        """Entscheidung der Agenten: fortsetzen oder Navigation übergeben."""
        if self._navigation_aborted or not self._paused:
            return

        if msg.action_name == "continueMission":
            self._paused = False
            self._anomaly_ignore_until = (
                self.get_clock().now() + Duration(seconds=self._anomaly_cooldown)
            )
            self.log_info.info(
                f"Entscheidung: Mission fortsetzen – Ziel {self._idx + 1}/{len(self._goals)} "
                f"wird erneut gesendet (Anomalien {self._anomaly_cooldown:.0f} s ignoriert)"
            )
            return

        self._navigation_aborted = True
        self._tick.cancel()
        self.log_info.info(
            f"Entscheidung: {msg.action_name}({msg.params}) – Quadratfahrt beendet, "
            "die Agenten übernehmen die Navigation"
        )

    # ------------------------- GOAL-VERSAND & CALLBACKS  -----------------------------
    def _tick_cb(self) -> None:
        if self._navigation_aborted or self._goal_in_flight:
            return

        if self._paused:
            self._paused_ticks += 1
            if self._paused_ticks % 30 == 0:
                self.log_info.info("Pausiert – warte weiter auf Entscheidung auf /decision")
            return

        if self._idx >= len(self._goals):
            self._finish()
            return

        if self._next_send_time is not None and self.get_clock().now() < self._next_send_time:
            return
        self._next_send_time = None

        if not self._nav2_ready:
            if not self._check_nav2_ready():
                return
            self._nav2_ready = True
            self.log_info.info("Nav2 bereit")
            self._set_goal_tolerance()

        goal_msg = NavigateToPose.Goal()
        goal_msg.pose = self._goals[self._idx]
        goal_msg.pose.header.stamp = self.get_clock().now().to_msg()
        attempt = f", Versuch {self._retries + 1}" if self._retries else ""
        self.log_info.info(
            f"Sende Ziel {self._idx + 1}/{len(self._goals)}: "
            f"x={goal_msg.pose.pose.position.x:.1f}, y={goal_msg.pose.pose.position.y:.1f}{attempt}"
        )

        self._goal_in_flight = True
        self._ac.send_goal_async(goal_msg).add_done_callback(self._goal_response_cb)

    def _goal_response_cb(self, future) -> None:
        goal_handle = future.result()
        if goal_handle is None or not goal_handle.accepted:
            self._goal_in_flight = False
            self._retries += 1
            # Ablehnung bedeutet in Nav2 (Humble): der bt_navigator ist nicht aktiv.
            # Bereitschaft neu prüfen und das gleiche Ziel später erneut senden.
            self._nav2_ready = False
            self._lifecycle_active = False
            if self._retries >= self._max_retries:
                self.log_error.error(
                    f"Ziel {self._idx + 1} nach {self._retries} Versuchen abgelehnt – überspringe"
                )
                self._failed += 1
                self._advance()
                return
            self.log_warn.warn(
                f"Goal abgelehnt (Nav2 nicht aktiv?) – neuer Versuch in {self._retry_delay:.0f} s"
            )
            self._next_send_time = self.get_clock().now() + Duration(seconds=self._retry_delay)
            return

        self.log_info.info("Goal akzeptiert")
        self._retries = 0
        self._current_goal_handle = goal_handle
        goal_handle.get_result_async().add_done_callback(self._result_cb)

    def _result_cb(self, future) -> None:
        status = future.result().status
        if status == GoalStatus.STATUS_SUCCEEDED:
            self.log_info.info("Ziel erreicht")
            self._reached += 1
        elif status == GoalStatus.STATUS_CANCELED and self._paused:
            # Von uns wegen einer Anomalie abgebrochen: Ziel bleibt offen
            self.log_info.info("Ziel wegen Anomalie angehalten")
            self._current_goal_handle = None
            self._goal_in_flight = False
            return
        elif status == GoalStatus.STATUS_CANCELED:
            self.log_warn.warn("Goal wurde abgebrochen")
            self._failed += 1
        else:
            self.log_warn.warn(f"Goal beendet mit Status {status} (ABORTED={GoalStatus.STATUS_ABORTED})")
            self._failed += 1

        self._current_goal_handle = None
        self._goal_in_flight = False
        self._advance()

    def _advance(self) -> None:
        if self._navigation_aborted:
            return
        self._idx += 1
        self._retries = 0

    def _finish(self) -> None:
        self._tick.cancel()
        total = len(self._goals)
        if self._reached == total:
            self.log_info.info(f"Alle {total} Ziele erreicht – fertig")
        elif self._reached == 0:
            self.log_error.error(f"Kein Ziel erreicht ({self._failed} fehlgeschlagen) – fertig")
        else:
            self.log_warn.warn(
                f"Fertig: {self._reached}/{total} Ziele erreicht, {self._failed} fehlgeschlagen"
            )


# ----------------------------------------------------------------------
# Entry-Point
# ----------------------------------------------------------------------
def main():
    rclpy.init()
    node = MultiGoalNav()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
