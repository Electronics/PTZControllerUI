import logging
import socket

from InquiryDecode import CameraProperties
from PTZCameraBase import PTZCameraBase
from SerialControl import JOYSTICK_NUM_STEPS

log = logging.getLogger("panasonic")
log.setLevel(logging.DEBUG)

BRIDGE_PORT = 1259


def _ptz_speed(val: int) -> str:
    return f"{max(1, min(99, 50 + val)):02d}"


def _scale_speed(val: int, max_input: int) -> int:
    if val == 0:
        return 0
    sign = 1 if val > 0 else -1
    t = (abs(val) - 1) / (max_input - 1)
    return sign * max(1, round(1 + 48 * t ** 1.3))


class PanasonicSerialCamera(PTZCameraBase):
    """
    Panasonic AW-HE40 controlled via a UDP→serial bridge (serial_bridge.py).

    Commands are ASCII strings sent as UDP datagrams to the bridge, which
    forwards them over RS-422 at 9600 baud with the required inter-command delay.

    socket.send() writes to the kernel buffer and returns immediately, so all
    command methods are non-blocking and safe to call from the UI thread.
    """

    is_serial = False
    simple_visca = False
    supports_network_config = False

    def __init__(self, name: str, host: str = "localhost", port: int = BRIDGE_PORT, mac: str = None):
        self.name = name
        self.host = host
        self.port = port
        self.ip = host
        self.mac = mac if mac is not None else f"panasonic:{host}"
        self.is_connected = False
        self.properties = CameraProperties()
        self._sock = None

    def __str__(self):
        return f"{self.name} [Panasonic {self.host}:{self.port}]"

    # --- Lifecycle ---

    def initialise(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self._sock.connect((self.host, self.port))
        except OSError as e:
            self._sock.close()
            self._sock = None
            log.error("Cannot resolve bridge address %s:%d: %s", self.host, self.port, e)
            return
        self.is_connected = True
        log.info("Panasonic UDP camera connected to %s:%d", self.host, self.port)

    def close(self):
        if self._sock is not None:
            self._sock.close()
            self._sock = None
        self.is_connected = False
        log.info("Panasonic UDP camera %s closed", self.host)

    # --- Internal send ---

    def _send(self, cmd: str):
        try:
            log.debug("Panasonic TX: %s", cmd)
            self._sock.send(cmd.encode("ascii"))
        except OSError as e:
            log.error("UDP send error to %s:%d: %s", self.host, self.port, e)
            self.is_connected = False

    # --- Movement ---

    def pan_tilt_speed(self, pan: int, tilt: int):
        self._send(f"#PTS{_ptz_speed(_scale_speed(pan, JOYSTICK_NUM_STEPS))}{_ptz_speed(_scale_speed(tilt, JOYSTICK_NUM_STEPS))}")

    def zoom_speed(self, speed: int):
        self._send(f"#Z{_ptz_speed(_scale_speed(speed, 7))}")

    # --- Focus ---

    def focus_speed(self, speed: int):
        self._send(f"#F{_ptz_speed(_scale_speed(speed, 7))}")

    def auto_focus(self, enable: bool):
        if enable:
            self._send("#D11")
        else:
            self._send("#D10")

    def focus_one_push(self):
        self._send("OSE:69:1")

    # --- Presets ---

    def recall_preset(self, num: int):
        self._send(f"#R{num:02d}")

    def store_preset(self, num: int):
        self._send(f"#M{num:02d}")

    # --- Home / reset ---

    def home(self):
        self._send("#R00")

    def zoom_to_wide(self):
        self._send("#AXZ555")

    # --- Iris ---

    def iris_step(self, direction: int):
        if direction > 0:
            self._send("#I99")
        elif direction < 0:
            self._send("#I01")

    # --- Properties refresh ---

    def refresh_properties(self):
        pass
