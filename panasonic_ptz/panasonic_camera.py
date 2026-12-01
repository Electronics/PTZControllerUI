import logging
import socket

from InquiryDecode import CameraProperties
from PTZCameraBase import PTZCameraBase
from SerialControl import JOYSTICK_NUM_STEPS

log = logging.getLogger("panasonic")
log.setLevel(logging.DEBUG)

BRIDGE_PORT = 1259

# ---------------------------------------------------------------------------
# Protocol split for AW-HE40 serial RS-422
#
# Section 3.1  aw_ptz  (#-prefix commands) — works over serial
# Section 3.2  aw_cam  (no # prefix)       — HTTP CGI only, NOT over serial
#
# WB, shutter, gain, AE mode are all aw_cam → not available in serial-only mode.
# Queries: aw_ptz query commands (e.g. #D1, #D3, #APC, #GZ, #GF) work over
# serial via the bridge's ?-prefix query protocol.
# ---------------------------------------------------------------------------

# Pan/tilt slider scale: maps APC hex-from-centre to slider units.
# These are based on the observed maximum travel for a typical AW-HE40.
# Increase if the slider clips before the camera reaches its physical limit;
# decrease if the camera travels past the slider's range.
_PAN_MAX_RAW  = 21239   # raw units from centre at pan limit  → slider ±5120
_TILT_MAX_RAW = 10923   # raw units from centre at tilt-up limit → slider ±1280
#                         (tilt-down range is smaller; that's normal for a desk mount)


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
    Panasonic AW-HE40 controlled via a UDP→RS-422 serial bridge (serial_bridge.py).

    Only aw_ptz (#-prefix) commands are available.  aw_cam commands (WB, shutter,
    gain, AE mode) require HTTP and are silently skipped in serial-only mode.

    Queries use the bridge's ?-prefix protocol: the bridge strips '?', sends the
    bare command to serial, reads the camera response, and UDP's it back.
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

    # --- Internal send / query ---

    def _send(self, cmd: str):
        if self._sock is None:
            return
        try:
            log.debug("Panasonic TX: %s", cmd)
            self._sock.send(cmd.encode("ascii"))
        except OSError as e:
            log.error("UDP send error to %s:%d: %s", self.host, self.port, e)
            self.is_connected = False

    def _query(self, cmd: str, timeout: float = 0.5) -> "str | None":
        """Send ?cmd to bridge; bridge reads serial response and UDP's it back."""
        if self._sock is None:
            return None
        self._sock.settimeout(timeout)
        try:
            self._sock.send(("?" + cmd).encode("ascii"))
            return self._sock.recv(256).decode("ascii", errors="replace").strip()
        except OSError:
            return None
        finally:
            self._sock.settimeout(None)

    # --- Movement (aw_ptz via serial) ---

    def pan_tilt_speed(self, pan: int, tilt: int):
        self._send(f"#PTS{_ptz_speed(_scale_speed(pan, JOYSTICK_NUM_STEPS))}{_ptz_speed(_scale_speed(tilt, JOYSTICK_NUM_STEPS))}")

    def zoom_speed(self, speed: int):
        self._send(f"#Z{_ptz_speed(_scale_speed(speed, 7))}")

    # --- Focus (aw_ptz via serial) ---

    def focus_speed(self, speed: int):
        self._send(f"#F{_ptz_speed(_scale_speed(speed, 7))}")

    def auto_focus(self, enable: bool):
        self._send("#D11" if enable else "#D10")

    def focus_one_push(self):
        pass  # OSE:69:1 is aw_cam (HTTP-only)

    # --- Presets (aw_ptz via serial) ---

    def recall_preset(self, num: int):
        self._send(f"#R{num:02d}")

    def store_preset(self, num: int):
        self._send(f"#M{num:02d}")

    # --- Home / reset (aw_ptz via serial) ---

    def home(self):
        self._send("#R00")

    def zoom_to_wide(self):
        self._send("#AXZ555")

    # --- Iris (aw_ptz via serial) ---

    def iris_step(self, direction: int):
        if direction > 0:
            self._send("#I99")
        elif direction < 0:
            self._send("#I01")

    # --- Exposure / WB (aw_cam HTTP-only — no-op over serial) ---

    def set_exposure_mode(self, mode: str):
        pass

    def shutter_step(self, direction: int):
        pass

    def gain_step(self, direction: int):
        pass

    def set_wb_mode(self, mode: str):
        pass

    def set_info_display(self, enable: bool):
        pass

    # --- Preset recall speed (aw_ptz via serial) ---

    def set_preset_speed_table(self, table: int):
        # table: 0=SLOW, 1=MID, 2=HIGH
        self._send(f"#PST{max(0, min(2, table))}")

    # --- Properties refresh (serial queries via bridge ?-prefix) ---

    def refresh_properties(self):
        self._refresh_af()
        self._refresh_iris_mode()
        self._refresh_pan_tilt()
        self._refresh_zoom()
        self._refresh_focus()
        self._refresh_preset_speed()

    def _refresh_af(self):
        # #D1 query → response d1[0=manual / 1=auto]
        r = self._query("#D1")
        if r and r.lower().startswith("d1") and len(r) >= 3:
            try:
                self.properties.autoFocus = int(r[2]) == 1
                log.debug("Panasonic AF mode: %s", self.properties.autoFocus)
            except ValueError:
                pass

    def _refresh_iris_mode(self):
        # #D3 query → response d3[0=manual iris / 1=auto iris]
        r = self._query("#D3")
        if r and r.lower().startswith("d3") and len(r) >= 3:
            try:
                auto_iris = int(r[2]) == 1
                self.properties.exposureMode = 0 if auto_iris else 3
                log.debug("Panasonic iris mode: %s", "auto" if auto_iris else "manual")
            except ValueError:
                pass

    def _refresh_pan_tilt(self):
        # #APC query → response aPC[Pan4][Tlt4]  (4 hex digits each, centre=8000h)
        # Both axes negated: Panasonic and VISCA directions are opposite.
        r = self._query("#APC")
        if r and len(r) >= 11 and r[:3].lower() == "apc":
            try:
                pan_raw = int(r[3:7], 16) - 0x8000
                tilt_raw = int(r[7:11], 16) - 0x8000
                self.properties.pan = -round(pan_raw * 5120 / _PAN_MAX_RAW)
                self.properties.tilt = -round(tilt_raw * 1280 / _TILT_MAX_RAW)
                log.debug("Panasonic pan_raw=%d tilt_raw=%d → pan=%d tilt=%d",
                          pan_raw, tilt_raw, self.properties.pan, self.properties.tilt)
            except ValueError:
                pass

    def _refresh_zoom(self):
        # #GZ query → response gz[D]  (3 hex digits, 555h=wide, FFFh=tele; "---" if standby)
        # Scale to slider range 0–16384.
        r = self._query("#GZ")
        if r and len(r) >= 5 and r[:2].lower() == "gz":
            zoom_str = r[2:5]
            if zoom_str == "---":
                return
            try:
                pana = int(zoom_str, 16)
                self.properties.zoom = round((pana - 0x555) * 0x4000 / (0xFFF - 0x555))
                log.debug("Panasonic zoom=%d", self.properties.zoom)
            except ValueError:
                pass

    def _refresh_focus(self):
        # #GF query → response gf[D]  (3 hex digits, 555h=Near, FFFh=Far; "---" if standby)
        # Scale to slider range 0–65535.
        r = self._query("#GF")
        if r and len(r) >= 5 and r[:2].lower() == "gf":
            focus_str = r[2:5]
            if focus_str == "---":
                return
            try:
                pana = int(focus_str, 16)
                self.properties.focus = round((pana - 0x555) * 65535 / (0xFFF - 0x555))
                log.debug("Panasonic focus=%d", self.properties.focus)
            except ValueError:
                pass

    def _refresh_preset_speed(self):
        # #PST query → response pST[D]  (0=SLOW, 1=MID, 2=HIGH)
        r = self._query("#PST")
        if r and len(r) >= 4 and r[:3].lower() == "pst":
            try:
                self.properties.presetSpeedTable = int(r[3])
                log.debug("Panasonic preset speed table: %d", self.properties.presetSpeedTable)
            except ValueError:
                pass
