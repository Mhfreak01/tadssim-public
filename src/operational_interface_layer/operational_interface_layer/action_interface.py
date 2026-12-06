#!/usr/bin/env python3
import math, queue, functools, re
import rclpy
from rclpy.node import Node
from rclpy.action import ActionClient, GoalResponse
from geometry_msgs.msg import PoseStamped
from nav2_msgs.action import NavigateToPose
from tads_msgs.msg import Decision          # <‑ unser Custom‑Msg
from operational_interface_layer.quaternation import quaternion_from_euler

class ActionInterfaceNode(Node):
    """Empfängt abstrakte Aktionskommandos und setzt sie um (ROS 2 Humble)."""

    def __init__(self) -> None:
        super().__init__("action_interface")

        # ‑‑ Dispatcher‑Tabelle:  action_name → Handlerfunktion
        self._handlers = {
            "navigateTo": self._handle_navigate_to,
            "continueMission": self._handle_continue_mission,
        }

        # Zustandsverwaltung
        self._busy            = False          # Eine Aktion läuft gerade
        self._goal_handle     = None           # falls NavigateTo aktiv ist
        self._pending_cmds    = queue.Queue()  # FIFO für nachfolgende Befehle

        # ROS‑Entitäten
        self._nav2_client = ActionClient(self, NavigateToPose, "/navigate_to_pose")
        self.create_subscription(Decision, "/decision",
                                 self._cmd_cb, qos_profile=10)   # 10 = Depth

        self.get_logger().info("ActionInterfaceNode gestartet")

    # ------------------------------------------------------------------ #
    # 1) Haupteinstiegspunkt: Nachricht einlesen, in Warteschlange legen #
    # ------------------------------------------------------------------ #
    def _cmd_cb(self, msg: Decision):
        if msg.action_name not in self._handlers:
            self.get_logger().warn(f"Unbekannte Aktion '{msg.action_name}' – ignoriert")
            return

        self._pending_cmds.put(msg)
        self.get_logger().info(f"Aktion '{msg.action_name}' eingereiht "
                               f"(args={list(msg.params)})")

        if not self._busy:                       #  falls Leerlauf → sofort starten
            self._start_next_cmd()

    # ------------------------------------------------------------------ #
    # 2) Hole nächsten Befehl aus Queue und führe ihn aus                 #
    # ------------------------------------------------------------------ #
    def _start_next_cmd(self):
        if self._pending_cmds.empty():
            self._busy = False
            return

        cmd = self._pending_cmds.get()
        handler = self._handlers[cmd.action_name]
        try:
            self._busy = True
            handler(cmd)                         # kann synchron oder asynchron sein
        except Exception as e:                  # robuste Fehlerbehandlung
            self.get_logger().error(f"Fehler in Handler '{cmd.action_name}': {e}")
            self._busy = False
            self._start_next_cmd()              # nächsten Versuch starten

    # ------------------------------------------------------------------ #
    # 3) Spezifischer Handler:  navigateTo                                #
    # ------------------------------------------------------------------ #
    def _pose(self, x: float, y: float, yaw: float) -> PoseStamped:
        q = quaternion_from_euler(0.0, 0.0, yaw)
        ps = PoseStamped()
        ps.header.frame_id = "map"
        ps.pose.position.x = x
        ps.pose.position.y = y
        ps.pose.orientation.x, ps.pose.orientation.y, ps.pose.orientation.z, ps.pose.orientation.w = q
        return ps




    def _handle_continue_mission(self, cmd: Decision):
        """Keine neue Navigation: laufende Fahrt bleibt unangetastet."""
        self.get_logger().info("continueMission – aktuelle Route wird beibehalten")
        self._busy = False
        self._start_next_cmd()

    def _handle_navigate_to(self, cmd: Decision):

        # Warte (max 2 s) bis Nav2‑Server bereit ist
        if not self._nav2_client.wait_for_server(timeout_sec=2.0):
            raise RuntimeError("/navigate_to_pose‑Server nicht verfügbar")

        waypoints = {'A': self._pose(0.0, 0.0, 0.0),
                     'B': self._pose(0.0, 10.0,  0.0),
                     'C': self._pose(10.0, 10.0, 0.0),
                     'D': self._pose(10.0, 0.0, 0.0)}

        # params ist ein String wie "A", "Point B" oder "location='C'":
        # den Wegpunkt-Buchstaben daraus herausziehen.
        match = re.search(r"\b([ABCD])\b", cmd.params.upper())
        if not match:
            raise ValueError(f"Unbekannter Wegpunkt: {cmd.params!r}")
        waypoint = match.group(1)

        goal        = NavigateToPose.Goal()
        goal.pose   = waypoints[waypoint]

        self.get_logger().info(f"Sende NavigateTo‑Goal: {waypoint}")

        send_future = self._nav2_client.send_goal_async(
            goal
        )
        send_future.add_done_callback(
            functools.partial(self._nav_goal_response_cb, cmd=cmd)
        )

    # ------------------------- Rückruf: Goal‑Antwort ---------------------------
    def _nav_goal_response_cb(self, future, cmd):
        goal_handle = future.result()
        if not goal_handle.accepted:
            self.get_logger().warn("NavigateTo‑Goal abgelehnt")
            self._busy = False
            self._start_next_cmd()
            return

        self._goal_handle = goal_handle
        self.get_logger().info("NavigateTo‑Goal akzeptiert")

        goal_handle.get_result_async().add_done_callback(
            functools.partial(self._nav_result_cb, cmd=cmd)
        )


    # ------------------------- Resultat‑Callback -------------------------------
    def _nav_result_cb(self, future, cmd):
        result = future.result()
        status = result.status

        status_txt = {
            4: "SUCCEEDED",
            2: "CANCELED",
            5: "ABORTED",
        }.get(status, f"Status={status}")

        self.get_logger().info(f"NavigateTo beendet: {status_txt}")
        self._goal_handle = None
        self._busy = False
        self._start_next_cmd()                  # evt. nächstes Kommando starten

def main(args=None):
    rclpy.init(args=args)
    node = ActionInterfaceNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()
