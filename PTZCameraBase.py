from abc import ABC, abstractmethod

from InquiryDecode import CameraProperties


class PTZCameraBase(ABC):
    """
    Protocol-agnostic base class for all PTZ camera types.
    Subclasses translate these semantic calls into their own wire protocol.

    Required attributes (must be set in subclass __init__):
        name (str)         — display name
        ip (str)           — unique key; serial cameras use "serial:COM4"
        mac (str)          — database primary key
        is_connected (bool)
        properties (CameraProperties)
    """

    # Class-level defaults; subclasses override as needed
    simple_visca: bool = False  # legacy DB compatibility flag
    is_serial: bool = False  # True skips IP ping in CameraPinger
    supports_network_config: bool = True

    # --- Lifecycle ---

    @abstractmethod
    def initialise(self):
        """Open communication channel and start any background threads."""
        ...

    @abstractmethod
    def close(self):
        """Close communication channel and clean up resources."""
        ...

    # --- Movement ---
    # pan:  negative = left,  positive = right,  0 = stop  (range: -18..18)
    # tilt: negative = down,  positive = up,     0 = stop  (range: -17..17)

    @abstractmethod
    def pan_tilt_speed(self, pan: int, tilt: int):
        """Move pan/tilt at the given signed speeds. 0,0 = stop."""
        ...

    # speed: negative = wide,  positive = tele,  0 = stop  (range: -7..7)

    @abstractmethod
    def zoom_speed(self, speed: int):
        """Move zoom at the given signed speed. 0 = stop."""
        ...

    # --- Focus ---
    # speed: negative = near,  positive = far,  0 = stop  (range: -7..7)

    def focus_speed(self, speed: int):
        pass

    def auto_focus(self, enable: bool):
        pass

    def focus_one_push(self):
        pass

    # --- Presets ---

    def recall_preset(self, num: int):
        pass

    def store_preset(self, num: int):
        pass

    # --- Home / reset ---

    def home(self):
        """Move to home position."""
        pass

    def pan_tilt_reset(self):
        """Hardware reset of pan/tilt mechanism."""
        pass

    def zoom_to_wide(self):
        """Zoom to the wide end (used by Home Camera)."""
        pass

    # --- Exposure (optional, no-op default) ---
    # direction: +1 = up/open, -1 = down/close, 0 = reset

    def iris_step(self, direction: int):
        pass

    def shutter_step(self, direction: int):
        pass

    def gain_step(self, direction: int):
        pass

    def exposure_comp_step(self, direction: int):
        pass

    def set_exposure_comp_on(self, enable: bool):
        pass

    def set_exposure_mode(self, mode: str):
        """mode: 'auto', 'shutter', 'iris', 'manual'"""
        pass

    # --- White balance (optional) ---

    def set_wb_mode(self, mode: str):
        """mode: 'auto', 'atw', 'indoor', 'outdoor', 'onepush', 'manual'"""
        pass

    def wb_one_push_trigger(self):
        pass

    # --- Image settings (optional) ---

    def aperture_step(self, direction: int):
        pass

    def set_backlight_comp(self, enable: bool):
        pass

    def set_wdr(self, level: str):
        """level: 'off', 'low', 'med', 'high'"""
        pass

    def set_high_resolution(self, enable: bool):
        pass

    def set_noise_reduction(self, level: int):
        """level: 0 = off, 1–5"""
        pass

    def set_high_sensitivity(self, enable: bool):
        pass

    def set_info_display(self, enable: bool):
        pass

    # --- Network config (Sony/PTZOptics only) ---

    def set_ip(self, **kwargs):
        pass

    # --- Properties refresh ---

    def refresh_properties(self):
        """
        Query the camera and populate self.properties.
        Called by updateCameraProperties in main.py.
        """
        pass

    def __str__(self):
        return f"{self.name} {self.ip}"

    def __repr__(self):
        return f"<{self.__class__.__name__} name={self.name!r}>"
