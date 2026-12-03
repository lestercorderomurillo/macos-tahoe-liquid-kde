"""Render the preview with Acrylic Glass's production OpenGL programs."""
from ctypes import CFUNCTYPE, c_int, c_uint, c_float
from math import ceil, floor
from pathlib import Path
import random
import re
import struct

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import (QColor, QImage, QMatrix4x4, QOffscreenSurface, QOpenGLContext,
                         QSurfaceFormat, QVector2D, QVector4D)
from PyQt6.QtOpenGL import (QOpenGLBuffer, QOpenGLFramebufferObject, QOpenGLShader,
                            QOpenGLShaderProgram, QOpenGLTexture, QOpenGLVertexArrayObject)

SHADERS = Path(__file__).resolve().parents[1] / "offline/kwin-effects/acrylic-glass/src/shaders"


def shader_source(filename):
    source = (SHADERS / filename).read_text()
    return re.sub(r'^#include "(\w+\.glsl)"', lambda m: (SHADERS / m[1]).read_text(),
                  source, flags=re.MULTILINE)


def blur_kernel(strength):
    # BlurEffect::initBlurStrengthValues distributes 20 steps over five levels.
    if strength <= 0:
        return 0, 0.
    levels = []
    for level, (low, high) in enumerate(((.5, 1), (1, 1.5), (1, 2.5), (1.5, 4), (2.5, 5)), 1):
        steps = min(20 - len(levels), ceil((high - low) / 7.5 * 20))
        levels.extend((level, low + (high - low) * i / steps) for i in range(1, steps + 1))
    at = min(strength, 20) - 1
    lo = max(0, floor(at))
    count, upper = levels[min(lo + 1, 19)]
    return count, levels[lo][1] + (at - lo) * (upper - levels[lo][1])


def color_matrix(values):
    s, c, b = (values[key] for key in ("Saturation", "Contrast", "Brightness"))
    r, g, blue = ((1 - s) * weight for weight in (.2126, .7152, .0722))
    saturation = QMatrix4x4(r + s, r, r, 0, g, g + s, g, 0, blue, blue, blue + s, 0, 0, 0, 0, 1)
    shift = (1 - c) / 2
    contrast = QMatrix4x4(c, 0, 0, 0, 0, c, 0, 0, 0, 0, c, 0, shift, shift, shift, 1)
    brightness = QMatrix4x4()
    brightness.scale(b, b, b)
    return contrast * saturation * brightness


class GlassRenderer:
    def __init__(self, parent):
        self.context = QOpenGLContext(parent)
        fmt = QSurfaceFormat()
        fmt.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
        fmt.setVersion(3, 1)
        self.context.setFormat(fmt)
        if not self.context.create():
            raise RuntimeError("OpenGL 3.1 unavailable")
        self.surface = QOffscreenSurface(parent.screen())
        self.surface.setFormat(self.context.format())
        self.surface.create()
        self.programs = {}
        for name, args in {
            "glViewport": (c_int,) * 4, "glDrawArrays": (c_uint, c_int, c_int),
            "glEnable": (c_uint,), "glDisable": (c_uint,), "glBlendFunc": (c_uint, c_uint),
            "glBindTexture": (c_uint, c_uint), "glTexParameteri": (c_uint, c_uint, c_int),
            "glClearColor": (c_float,) * 4, "glClear": (c_uint,),
        }.items():
            address = self.context.getProcAddress(name.encode())
            if not address:
                raise RuntimeError(name + " unavailable")
            setattr(self, name, CFUNCTYPE(None, *args)(int(address)))

    def program(self, name):
        if name not in self.programs:
            program = QOpenGLShaderProgram(self.context)
            vertex = "vertex_core.vert" if name in ("downsample", "upsample") else "glass_core.vert"
            fragment = name + ("_core.glsl" if name == "glass" else "_core.frag")
            for kind, filename in ((QOpenGLShader.ShaderTypeBit.Vertex, vertex),
                                   (QOpenGLShader.ShaderTypeBit.Fragment, fragment)):
                if not program.addShaderFromSourceCode(kind, shader_source(filename)):
                    raise RuntimeError(program.log())
            if not program.link():
                raise RuntimeError(program.log())
            self.programs[name] = program
        return self.programs[name]

    def render(self, scene, boxes, values, dark, scale):
        previous = QOpenGLContext.currentContext()
        previous_surface = previous.surface() if previous else None
        if not self.context.makeCurrent(self.surface):
            raise RuntimeError("Cannot activate preview OpenGL context")
        try:
            return self.render_current(scene, boxes, values, dark, scale)
        finally:
            self.context.doneCurrent()
            if previous and previous_surface:
                previous.makeCurrent(previous_surface)

    def render_current(self, scene, boxes, v, dark, scale):
        width, height = scene.width(), scene.height()
        projection = QMatrix4x4()
        projection.ortho(QRectF(0, 0, width, height))
        scene_texture = QOpenGLTexture(scene.mirrored(), QOpenGLTexture.MipMapGeneration.DontGenerateMipMaps)
        vao = QOpenGLVertexArrayObject()
        buffer = QOpenGLBuffer()
        if not vao.create() or not buffer.create():
            raise RuntimeError("Cannot allocate preview geometry")
        vao.bind()
        buffer.bind()

        def draw(program, target, texture, uniforms, *, pixels=False, repeat=False):
            if not target.bind() or not program.bind():
                raise RuntimeError("Cannot bind preview pass")
            self.glViewport(0, 0, target.width(), target.height())
            self.glBindTexture(0x0DE1, texture)  # GL_TEXTURE_2D
            for param in (0x2801, 0x2800):  # MIN / MAG filter
                self.glTexParameteri(0x0DE1, param, 0x2600 if repeat else 0x2601)
            for param in (0x2802, 0x2803):  # WRAP_S / WRAP_T
                self.glTexParameteri(0x0DE1, param, 0x2901 if repeat else 0x812F)
            points = []
            for x, y in ((0, 0), (0, 1), (1, 0), (1, 1)):
                px, py = x * width, y * height
                points.extend((px, py, px if pixels else x, py if pixels else 1-y))
            buffer.allocate(struct.pack("16f", *points), 64)
            for attr, offset in (("position", 0), ("texcoord", 8)):
                program.enableAttributeArray(attr)
                program.setAttributeBuffer(attr, 0x1406, offset, 2, 16)
            program.setUniformValue("modelViewProjectionMatrix", projection)
            program.setUniformValue("texUnit", 0)
            for key, value in uniforms.items():
                program.setUniformValue(key, value)
            self.glDrawArrays(0x0005, 0, 4)  # GL_TRIANGLE_STRIP

        levels, offset = blur_kernel(v["BlurStrength"] if v.get("SurfaceBlur", 1) >= .5 else 0)
        offset *= scale
        texture = scene_texture.textureId()
        sw, sh = width, height
        chain = []
        self.glDisable(0x0BE2)
        for i in range(1, levels + 1):
            reduction = 2 ** i
            if i == levels and i > 1:
                reduction = 2 ** (i-1) * max(1, min(2, .75 + .4 * offset))
            target = QOpenGLFramebufferObject(max(1, floor(width/reduction+.5)),
                                              max(1, floor(height/reduction+.5)))
            chain.append(target)
            draw(self.program("downsample"), target, texture,
                 {"halfpixel": QVector2D(.5/sw, .5/sh), "offset": offset})
            texture, sw, sh = target.texture(), target.width(), target.height()
        for target in reversed(chain[:-1]):
            draw(self.program("upsample"), target, texture,
                 {"halfpixel": QVector2D(.5/sw, .5/sh), "offset": offset})
            texture, sw, sh = target.texture(), target.width(), target.height()

        result = QOpenGLFramebufferObject(width, height)
        if not result.bind():
            raise RuntimeError("Cannot allocate preview surface")
        self.glClearColor(0, 0, 0, 0)
        self.glClear(0x4000)
        optics = {
            "backgroundSize": QVector2D(width, height), "halfpixel": QVector2D(.5/sw, .5/sh),
            "offset": offset, "opacity": 1., "glassReveal": 1., "centerOpacity": float(v["BlurCoverage"]),
            "rgbDriftStrength": v["RgbDriftStrength"] * scale,
            "magnifyGlassStrength": float(v["MagnifyGlassStrength"]),
            "refractionWidth": v["RefractionWidth"] * scale,
            "edgeLensDepth": v.get("EdgeLensDepth", 0) * scale,
            "highlightWidth": v["HighlightWidth"] * scale, "highlightStrength": float(v["HighlightStrength"]),
            "colorMatrix": color_matrix(v), "darkGradientOverlay": int(v["DarkGradientOverlay"]),
            "gradientCenterPosition": float(v["GradientCenterPosition"]),
        }
        for stop in ("Top", "Center", "Bottom"):
            prefix = "Gradient" + stop
            color = QColor(v[prefix + ("DarkColor" if dark else "Color")])
            alpha = v[prefix+"Opacity"] * (v.get("DarkGradientStrength", 1) if dark else 1)
            optics["gradient"+stop] = QVector4D(color.redF(), color.greenF(), color.blueF(), alpha)
        noise = None
        if v["NoiseStrength"] > 1:
            # A fixed sample makes identical presets produce repeatable measurement frames.
            rng = random.Random(0)
            data = bytes(rng.randrange(v["NoiseStrength"]) for _ in range(256 * 256))
            image = QImage(data, 256, 256, 256, QImage.Format.Format_Grayscale8)
            noise = QOpenGLTexture(image, QOpenGLTexture.MipMapGeneration.DontGenerateMipMaps)
        for rect in boxes:
            w, h = rect.width()*scale, rect.height()*scale
            geometry = {"box": QVector4D(rect.center().x()*scale, rect.center().y()*scale, w/2, h/2),
                        "blurSize": QVector2D(w,h), "cornerRadius": QVector4D(*([h/2]*4))}
            self.glDisable(0x0BE2)
            draw(self.program("glass"), result, texture, optics | geometry, pixels=True)
            if noise:
                self.glEnable(0x0BE2)
                self.glBlendFunc(1, 1)
                draw(self.program("noise"), result, noise.textureId(), geometry | {
                    "noiseTextureSize": QVector2D(256,256), "opacity": float(v["BlurCoverage"])},
                    pixels=True, repeat=True)
        self.glDisable(0x0BE2)
        return result.toImage()
