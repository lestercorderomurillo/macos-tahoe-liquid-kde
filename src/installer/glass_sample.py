"""Render the toolbar material against the landscape, before a compositor is installed."""
import math
from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QPushButton, QWidget


class GlassSample(QWidget):
    photo_height = 154
    capsules = ((9, 60), (76, 38), (121, 150))

    def __init__(self, host):
        from wizard_window import picture
        super().__init__(host)
        self.setFixedSize(280, self.photo_height + 28)
        self.scene = picture("landscape.jpg", 280, self.photo_height, cover=True)
        self.search = host.t("Search")
        self.values = {}
        self.cache_key = None
        self.options = QPushButton("…", self)
        self.options.setGeometry(76, 10, 38, 27)
        self.options.setStyleSheet("QPushButton {background:transparent;border:0;color:transparent;} "
                                  "QPushButton:focus {border:2px solid palette(highlight);border-radius:13px;}")
        self.options.setCursor(Qt.CursorShape.PointingHandCursor)
        self.options.setObjectName("materialAdvanced")
        self.options.setAccessibleName(host.t("Advanced settings"))
        self.options.setToolTip(self.options.accessibleName())

    def render_toolbar(self, dark):
        v = self.values
        width, height = self.width(), self.photo_height
        smooth = Qt.TransformationMode.SmoothTransformation
        blur = 1 + v["BlurStrength"]
        scene = self.scene.toImage().scaled(max(1, round(width / blur)), max(1, round(height / blur)),
                                            Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
        scene = scene.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
        scene = scene.convertToFormat(QImage.Format.Format_RGB888)
        pixels = scene.constBits().asstring(scene.sizeInBytes())
        stride = scene.bytesPerLine()
        alpha = 1 - v["SurfaceTransparencyDark" if dark else "SurfaceTransparencyLight"] / 100
        tint = 28 if dark else 250
        result = []
        for left, size in self.capsules:
            tile = bytearray(size * 27 * 3)
            for y in range(27):
                for x in range(size):
                    # The normal of the capsule points away from its center segment.
                    dx = x + .5 - min(max(x + .5, 13.5), size - 13.5)
                    dy = y - 13
                    length = max(.001, math.hypot(dx, dy))
                    depth = max(0, 13.5 - length)
                    edge = max(0, 1 - depth / max(.001, v["RefractionWidth"] / 4))
                    magnification = 4.5 * v["MagnifyGlassStrength"] * edge ** 2
                    separation = v["RgbDriftStrength"] * edge ** 2 / 4
                    samples = []
                    for channel, offset in enumerate((-separation, 0, separation)):
                        sx = max(0, min(width - 1, round(left + x - (x + .5 - size / 2) * magnification - dx / length * offset)))
                        sy = max(0, min(height - 1, round(10 + y - dy * magnification - dy / length * offset)))
                        samples.append(pixels[sy * stride + 3 * sx + channel])
                    luma = sum(c * w for c, w in zip(samples, (.2126, .7152, .0722)))
                    shine = max(0, 1 - depth / max(.001, v["HighlightWidth"] / 8))
                    light = 70 * v["HighlightStrength"] * shine * max(0, -(dx + dy) / length)
                    noise = v["NoiseStrength"] * (((x * 157 + y * 113 + x * y * 17) % 101) / 100 - .5)
                    for channel, c in enumerate(samples):
                        c = luma + (c - luma) * v["Saturation"]
                        c = ((c - 128) * v["Contrast"] + 128) * v["Brightness"]
                        tile[(y * size + x) * 3 + channel] = max(0, min(255, round(
                            c * (1 - alpha) + tint * alpha + light + noise)))
            result.append(QImage(bytes(tile), size, 27, size * 3, QImage.Format.Format_RGB888).copy())
        return result

    def paintEvent(self, event):
        from wizard_window import light_control_surface
        dark = not light_control_surface(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        frame = QPainterPath()
        frame.addRoundedRect(QRectF(0, 0, self.width(), self.photo_height), 9, 9)
        p.setClipPath(frame)
        p.drawPixmap(0, 0, self.scene)
        if not self.values:
            return
        key = (dark, self.values)
        if self.cache_key != key:
            self.tiles = self.render_toolbar(dark)
            self.cache_key = key
        for (x, w), text, tile in zip(self.capsules, ("‹   ›", "…", self.search), self.tiles):
            box = QRectF(x, 10, w, 27)
            clip = QPainterPath()
            clip.addRoundedRect(box, 13.5, 13.5)
            p.save()
            p.setClipPath(clip)
            p.drawImage(box, tile)
            if self.values["DarkGradientOverlay"]:
                gradient = QLinearGradient(box.topLeft(), box.bottomLeft())
                for name, pos in (("Top", 0), ("Center", self.values["GradientCenterPosition"]), ("Bottom", 1)):
                    prefix = "Gradient" + name
                    color = QColor(self.values[prefix + ("DarkColor" if dark else "Color")])
                    color.setAlphaF(self.values[prefix + "Opacity"])
                    gradient.setColorAt(pos, color)
                p.fillRect(box, gradient)
            p.restore()
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 130), 1))
            p.drawPath(clip)
            p.setPen(Qt.GlobalColor.white if dark else Qt.GlobalColor.black)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
