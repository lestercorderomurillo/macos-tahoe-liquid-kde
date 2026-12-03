"""Preview the edited material on a toolbar over the bundled landscape."""
import logging

from PyQt6.QtCore import QPointF, Qt, QRectF
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QPushButton, QWidget


class GlassSample(QWidget):
    photo_height = 154
    capsules = (QRectF(5, 9, 77, 37), QRectF(90, 9, 38, 37), QRectF(136, 9, 135, 37))

    def __init__(self, host):
        from wizard_window import picture
        super().__init__(host)
        self.setFixedSize(280, self.photo_height + 34)
        self.scene = picture("landscape.jpg", self.width(), self.photo_height, cover=True)
        self.search = host.t("Search")
        self.unavailable = host.t("Unavailable")
        self.values = {}
        self.cache_key = None
        self.renderer = self.surface_image = None
        self.error = ""
        self.options = QPushButton("…", self)
        self.options.setGeometry(47, 9, 35, 37)
        self.options.setStyleSheet("QPushButton {background:transparent;border:0;color:transparent;} "
                                   "QPushButton:focus {border:2px solid palette(highlight);border-radius:13px;}")
        self.options.setCursor(Qt.CursorShape.PointingHandCursor)
        self.options.setObjectName("materialAdvanced")
        self.options.setAccessibleName(host.t("Advanced settings"))
        self.options.setToolTip(self.options.accessibleName())

    def render_surface(self, dark, scale):
        from glass_preview_renderer import GlassRenderer
        if self.renderer is None:
            self.renderer = GlassRenderer(self)
        scene = self.scene.toImage().scaled(round(self.width()*scale), round(self.photo_height*scale),
                                            Qt.AspectRatioMode.IgnoreAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation)
        return self.renderer.render(scene, self.capsules, self.values, dark, scale)

    def paintEvent(self, event):
        from wizard_window import light_control_surface
        dark = not light_control_surface(self)
        scale = self.devicePixelRatioF()
        key = (dark, scale, self.values)
        if self.values and key != self.cache_key and not self.error:
            try:
                self.surface_image = self.render_surface(dark, scale)
            except (ImportError, RuntimeError, OSError) as error:
                self.error = str(error)
                self.setToolTip(self.unavailable + " · " + self.error)
                logging.getLogger(__name__).warning("Glass preview unavailable: %s", error)
            self.cache_key = key
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        photo = QRectF(0, 0, self.width(), self.photo_height)
        frame = QPainterPath()
        frame.addRoundedRect(photo, 9, 9)
        p.setClipPath(frame)
        p.drawPixmap(0, 0, self.scene)
        if self.surface_image is not None:
            p.drawImage(photo, self.surface_image)
            # The client surface is composited on top of KWin's glass pass.
            tint = QColor("#1c1c1c" if dark else "#fafafa")
            tint.setAlphaF(1 - self.values["SurfaceTransparencyDark" if dark else "SurfaceTransparencyLight"]/100)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tint)
            for rect in self.capsules:
                p.drawRoundedRect(rect, rect.height()/2, rect.height()/2)
        elif self.error:
            badge = QRectF(6, self.photo_height-24, self.width()-12, 20)
            p.fillRect(badge, QColor(32,32,32,205))
            p.setPen(Qt.GlobalColor.white)
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, self.unavailable)
        ink = QColor("white" if dark else "#1c1c1e")
        p.setPen(QPen(ink, 1.45, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        # Share and More, overlapping tabs, and the search capsule.
        p.drawRoundedRect(QRectF(19,24,13,12), 2, 2)
        p.drawLine(QPointF(25.5,29), QPointF(25.5,17))
        p.drawPolyline(QPointF(22,20.5), QPointF(25.5,17), QPointF(29,20.5))
        for x in (55, 61, 67):
            p.setBrush(ink)
            p.drawEllipse(QPointF(x,27.5), 1, 1)
        p.setBrush(Qt.BrushStyle.NoBrush)
        back = QPainterPath()
        back.addRoundedRect(QRectF(101,19,13,13), 1.8, 1.8)
        front = QPainterPath()
        front.addRoundedRect(QRectF(105,23,13,13), 1.8, 1.8)
        p.save()
        p.setClipPath(frame.subtracted(front), Qt.ClipOperation.IntersectClip)
        p.drawPath(back)
        p.restore()
        p.drawPath(front)
        p.drawEllipse(QRectF(146,22,8,8))
        p.drawLine(QPointF(153,29), QPointF(157,33))
        p.drawText(self.capsules[2].adjusted(34,0,-4,0),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.search)
