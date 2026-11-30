import logging
import queue
import threading
import time

import serial

from InquiryDecode import CameraProperties
from PTZCameraBase import PTZCameraBase

log = logging.getLogger("panasonic")
log.setLevel(logging.DEBUG)


def _ptz_speed(val: int) -> str:
    """
    Map a signed speed value to a Panasonic 2-digit speed string.

    Panasonic uses 1–99 with 50 = stop:
      - Values below 50 move in the negative direction (left/down/wide/near)
      - Values above 50 move in the positive direction (right/up/tele/far)

    Input val is added to 50 and clamped to 1–99.
    """
    return f"{max(1, min(99, 50 + val)):02d}"


class PanasonicSerialCamera(PTZCameraBase):
    """
    Panasonic AW-HE40 (and compatible) camera controlled over RS-422 serial.

    Commands are ASCII strings sent to two logical channels on the same wire:
      - PTZ head channel: strings starting with '#' (pan, tilt, zoom, focus, presets)
      - Camera control channel: strings without '#' (iris, focus mode, etc.)

    The camera echoes each command back as a response (lowercase mnemonic).
    A minimum of 130 ms must elapse between consecutive commands.

    Future transport swap: replace serial.Serial with a UDP socket that
    forwards the same ASCII strings (serial-over-UDP).
    """

    is_serial = True
    simple_visca = False
    supports_network_config = False

    def __init__(self, name: str, port: str = "COM4", baud: int = 9600, mac: str = None):
        self.name = name
        self.port = port
        self.baud = baud
        self.ip = f"serial:{port}"
        self.mac = mac if mac is not None else f"panasonic:{port}"
        self.is_connected = False
        self.properties = CameraProperties()
        self._serial = None
        self._queue = queue.Queue()
        self._stop = threading.Event()
        self._worker = None

    def __str__(self):
        return f"{self.name} [Panasonic {self.port}]"

    # --- Lifecycle ---

    def initialise(self):
        self._serial = serial.Serial(self.port, self.baud, timeout=1)
        self.is_connected = True
        self._stop.clear()
        self._worker = threading.Thread(
            target=self._run,
            daemon=True,
            name=f"panasonic-{self.port}",
        )
        self._worker.start()
        log.info("Panasonic serial camera connected on %s at %d baud", self.port, self.baud)

    def close(self):
        self._stop.set()
        if self._worker is not None:
            self._worker.join(timeout=2)
        if self._serial is not None and self._serial.is_open:
            self._serial.close()
        self.is_connected = False
        log.info("Panasonic serial camera on %s closed", self.port)

    # --- Internal serial worker ---

    def _run(self):
        while not self._stop.is_set():
            try:
                cmd = self._queue.get(timeout=0.1)
                self._send(cmd)
                time.sleep(0.13)  # 130 ms minimum between commands per Panasonic spec
            except queue.Empty:
                pass

    def _send(self, s: str):
        try:
            log.debug("Panasonic TX: %r", s)
            self._serial.write((s + "\r").encode("ascii"))
            response = self._serial.readline()
            log.debug("Panasonic RX: %r", response)
        except serial.SerialException as e:
            log.error("Serial error on %s: %s", self.port, e)
            self.is_connected = False

    def _enqueue(self, cmd: str, clear: bool = True):
        """
        Add a command string to the send queue.
        clear=True (default) discards any pending commands first, so a new
        movement command always takes immediate effect.
        clear=False appends without discarding (for non-overriding commands).
        """
        if clear:
            while not self._queue.empty():
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    break
        self._queue.put(cmd)

    # --- Movement ---

    def pan_tilt_speed(self, pan: int, tilt: int):
        """
        Combined pan+tilt speed command.
        pan:  negative = left,  positive = right,  0 = stop  (-18..18)
        tilt: negative = down,  positive = up,     0 = stop  (-17..17)
        """
        self._enqueue(f"#PTS{_ptz_speed(pan)}{_ptz_speed(tilt)}")

    def zoom_speed(self, speed: int):
        """
        speed: negative = wide,  positive = tele,  0 = stop  (-7..7)
        Scaled by 7 to spread across the Panasonic 1–49 offset range.
        """
        self._enqueue(f"#Z{_ptz_speed(speed * 7)}")

    # --- Focus ---

    def focus_speed(self, speed: int):
        """
        speed: negative = near,  positive = far,  0 = stop  (-7..7)
        Scaled by 7 to spread across the Panasonic 1–49 offset range.
        """
        self._enqueue(f"#F{_ptz_speed(speed * 7)}")

    def auto_focus(self, enable: bool):
        if enable:
            self._enqueue("#D11")
        else:
            self._enqueue("#D10")

    def focus_one_push(self):
        # Camera control channel (no '#' prefix); does not override movement queue
        self._enqueue("OSE:69:1", clear=False)

    # --- Presets ---

    def recall_preset(self, num: int):
        self._enqueue(f"#R{num:02d}")

    def store_preset(self, num: int):
        self._enqueue(f"#M{num:02d}")

    # --- Home / reset ---

    def home(self):
        # Recall preset 00 as the home position
        self._enqueue("#R00")

    def zoom_to_wide(self):
        # 0x555 = wide end of zoom range
        self._enqueue("#AXZ555")

    # --- Iris ---

    def iris_step(self, direction: int):
        if direction > 0:
            self._enqueue("#I99")  # open
        elif direction < 0:
            self._enqueue("#I01")  # close
        # direction == 0 (reset): no direct Panasonic equivalent; ignore

    # --- Properties refresh ---

    def refresh_properties(self):
        # Stub: position queries (#APC, #GZ, #GF) not yet implemented.
        # Sliders will not update for this camera type.
        pass
