"""
BorderOverlay - Generic edge/border blinking overlay for UI alerts.

This widget renders a translucent gradient from a screen edge (top, bottom,
left, or right). It supports synchronized blinking across instances and a
configurable color theme. Intended for generic border alerts (e.g., warnings),
not tied to a specific subsystem.
"""

from PyQt5.QtWidgets import QWidget
from PyQt5.QtCore import QTimer, Qt
from PyQt5.QtGui import QPainter, QColor, QLinearGradient


class BorderOverlay(QWidget):
    """Generic border/edge overlay with synchronized blinking or solid mode.

    Properties:
    - side: 'top'|'bottom'|'left'|'right'
    - mode: 'blink' or 'solid'
    - color_theme: preset name or hex string (e.g., '#FF0000')
    - blink_interval_ms: shared blink cadence (affects all instances)
    """

    # Shared timer and state so all overlays blink in sync
    _shared_timer = None
    _shared_visible_state = True
    _instances = []

    def __init__(self, side: str, color_theme: str = "warning", blink_interval_ms: int = 300, parent=None, mode: str = "blink"):
        """
        Args:
            side: One of 'top', 'bottom', 'left', 'right'.
            color_theme: Visual theme (e.g., 'warning'). Controls gradient colors.
            blink_interval_ms: Blink period for synchronized visibility toggling.
            parent: Parent widget.
        """
        super().__init__(parent)

        self.side = side.lower()
        self.color_theme = color_theme
        self._enabled = False
        self._blink_interval_ms = blink_interval_ms
        self._mode = mode if mode in ("blink", "solid") else "blink"

        # Transparent, mouse-through overlay
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        # Register instance and set up shared timer if needed
        BorderOverlay._instances.append(self)
        if BorderOverlay._shared_timer is None:
            BorderOverlay._shared_timer = QTimer()
            BorderOverlay._shared_timer.timeout.connect(self._update_shared_blink)
            BorderOverlay._shared_timer.setInterval(self._blink_interval_ms)
            BorderOverlay._shared_timer.start()
        else:
            # Update cadence to the latest requested interval
            try:
                BorderOverlay._shared_timer.setInterval(self._blink_interval_ms)
            except Exception:
                pass

    def set_enabled(self, enabled: bool):
        """Enable/disable the overlay blinking and visibility."""
        self._enabled = enabled
        if enabled:
            self.show()
            self.raise_()
        else:
            self.hide()
        self.update()

    def set_mode(self, mode: str):
        """Set display mode: 'blink' or 'solid'."""
        self._mode = mode if mode in ("blink", "solid") else "blink"
        self.update()

    def set_color(self, color: str):
        """Set gradient base color via hex string or preset name."""
        self.color_theme = color
        self.update()

    @classmethod
    def _update_shared_blink(cls):
        """Toggle shared blink state and repaint enabled instances."""
        cls._shared_visible_state = not cls._shared_visible_state
        for instance in list(cls._instances):
            if instance._enabled:
                instance.update()

    def paintEvent(self, event):
        if not self._enabled:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()
        gradient = self._create_gradient(rect.width(), rect.height())
        painter.setBrush(gradient)
        painter.setPen(Qt.NoPen)
        painter.drawRect(rect)
        
        # Respect blink state unless in solid mode
        if self._mode == "blink" and not BorderOverlay._shared_visible_state:
            # Overpaint as transparent to hide when blink state is off
            painter.setCompositionMode(QPainter.CompositionMode_Source)
            painter.setBrush(Qt.transparent)
            painter.setPen(Qt.NoPen)
            painter.drawRect(rect)

    def _create_gradient(self, width: int, height: int) -> QLinearGradient:
        """Create gradient based on side and theme."""
        # Determine direction from edge inward
        if self.side == "left":
            grad = QLinearGradient(0, 0, width, 0)
        elif self.side == "right":
            grad = QLinearGradient(width, 0, 0, 0)
        elif self.side == "top":
            grad = QLinearGradient(0, 0, 0, height)
        else:  # bottom
            grad = QLinearGradient(0, height, 0, 0)

        # Theme colors (default: red warning). Support hex.
        def _parse_color(spec: str):
            try:
                if isinstance(spec, str) and spec.startswith('#') and len(spec) in (4, 7):
                    return QColor(spec)
            except Exception:
                pass
            if spec == "warning":
                return QColor(255, 0, 0)
            if spec in ("info", "blue"):
                return QColor(0, 128, 255)
            if spec in ("success", "green"):
                return QColor(0, 200, 0)
            if spec in ("orange", "attention"):
                return QColor(255, 165, 0)
            return QColor(255, 0, 0)  # default red

        base = _parse_color(self.color_theme)
        c0 = QColor(base.red(), base.green(), base.blue(), 200)
        c1 = QColor(base.red(), base.green(), base.blue(), 120)
        c2 = QColor(base.red(), base.green(), base.blue(), 60)

        grad.setColorAt(0.0, c0)
        grad.setColorAt(0.3, c1)
        grad.setColorAt(0.6, c2)
        grad.setColorAt(1.0, QColor(c0.red(), c0.green(), c0.blue(), 0))
        return grad

    def closeEvent(self, event):
        if self in BorderOverlay._instances:
            BorderOverlay._instances.remove(self)
        if not BorderOverlay._instances and BorderOverlay._shared_timer:
            BorderOverlay._shared_timer.stop()
            BorderOverlay._shared_timer = None
        super().closeEvent(event)
