"""Material blend controls shared by the installer and installed Settings."""
from copy import deepcopy

from PyQt6.QtCore import QSignalBlocker, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QFormLayout, QGridLayout, QHBoxLayout, QToolButton, QWidget
from material_templates import PARAMETERS, TITLES, anchor_values, component_gradients, initial, material
from wizard_window import MATERIAL_COMPONENTS, MATERIAL_PAGES, SETTINGS_ROW_INSET, GlassButton, GlassComboBox, GlassDoubleSpinBox, GlassSample, SettingsSwitch
from acrylic_glass_editor import GradientSwatch, SettingsSlider, create_acrylic_glass_editor


class BlendSlider(SettingsSlider):
    """Preview freely while dragging and commit one material at release."""
    pointerFinished = pyqtSignal()
    dragging = False

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.dragging = True
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self.dragging and event.button() == Qt.MouseButton.LeftButton:
            nearest = min((0, 50, 100), key=lambda anchor: abs(self.value() - anchor))
            if abs(self.value() - nearest) <= 3:
                self.setValue(nearest)
            self.dragging = False
            self.pointerFinished.emit()


class MaterialBlendRow(QWidget):
    """Clear and frosted endpoints and the three preset positions."""
    def __init__(self, preview, labels):
        super().__init__(preview)
        self.setGeometry(0, preview.photo_height, preview.width(), 34)
        self.slider = BlendSlider(Qt.Orientation.Horizontal, self)
        self.slider.setObjectName("materialBlend")
        self.slider.setGeometry(24, 3, self.width() - 48, 22)
        inset = self.slider.x() + 10
        for value, label in zip((0, 50, 100), labels):
            x = inset + round((self.width() - 2 * inset) * value / 100)
            button = QToolButton(self)
            button.setObjectName(f"materialAnchor{value}")
            button.setText("•")
            button.setGeometry(x - 12, 23, 24, 11)
            button.setAccessibleName(label)
            button.setToolTip(label)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet("""
                QToolButton { background: transparent; border: none; color: palette(mid); padding: 0; }
                QToolButton:hover, QToolButton:focus { color: palette(highlight); }
            """)
            button.clicked.connect(lambda _, target=value: self.slider.setValue(target))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = self.palette().windowText().color()
        ink.setAlpha(126)
        for filled, left in ((False, 2), (True, self.width() - 19)):
            back = QRectF(left, 8.5, 13, 10)
            front = back.translated(3, 3)
            painter.setBrush(ink if filled else Qt.BrushStyle.NoBrush)
            painter.setPen(Qt.PenStyle.NoPen if filled else QPen(ink, 1.15))
            painter.drawRoundedRect(back, 3, 3)
            if filled:
                painter.setPen(QPen(self.palette().window().color(), 1))
            painter.drawRoundedRect(front, 4, 4)


def material_controls(host, *, inline=False):
    golden = host.edition == "Golden Gate"
    state = host.choices["material_blend"] or initial(host.choices["glass_style"], golden)
    preview = GlassSample(host)
    section = QWidget()
    row = QGridLayout(section)
    row.setContentsMargins(0, 0, 0, 0)
    row.setColumnStretch(0, 1)
    if inline:
        row.addWidget(host.label("Liquid Glass"), 0, 0, Qt.AlignmentFlag.AlignTop)
    options = GlassButton(host.t("Advanced settings"))
    options.setObjectName("materialAdvanced")
    options.setCursor(Qt.CursorShape.PointingHandCursor)
    options.clicked.connect(lambda: host.open_material_page("material-editor"))
    row.addWidget(options, 1, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
    row.addWidget(preview, 0, 1, 2, 1, Qt.AlignmentFlag.AlignBottom)
    host.body.addWidget(section)
    blend_row = MaterialBlendRow(preview, [host.t(title) for title in TITLES])
    slider = blend_row.slider
    slider.setRange(0, 100)
    slider.setValue(state["position"])
    slider.setAccessibleName(host.t("Liquid Glass"))
    slider.setPageStep(50)

    def display(position):
        blended = material(state | {"position": position}, golden=golden)
        preview.values = blended["components"]["control-center"]
        preview.update()
        title = host.t(TITLES[position // 50]) if position % 50 == 0 else ""
        slider.setAccessibleDescription(f"{position}% {title}".strip())

    def commit():
        nonlocal state
        if state["position"] != slider.value():
            state = state | {"position": slider.value()}
            host.select("material_blend", state)

    def change(position):
        display(position)
        if not slider.dragging:
            commit()

    slider.valueChanged.connect(change)
    slider.pointerFinished.connect(commit)
    display(slider.value())
    return section


def material_page(host):
    golden = host.edition == "Golden Gate"
    state = host.choices["material_blend"] or initial(host.choices["glass_style"], golden)
    if not host.settings_mode:
        host.body.addWidget(host.label(MATERIAL_PAGES[host.page], heading=True))
    if host.settings_mode and host.material_native is None:
        host.material_native = create_acrylic_glass_editor(host, autosave=False,
                                                          viewport=host.scroll.viewport())
    native = host.material_native
    if native is not None:
        host.body.addWidget(native)
        native.show()
    else:
        template_editor(host, state, golden)

    def finish(save):
        if save and native is not None and native.apply_button.isEnabled():
            native.save()
            if native.apply_button.isEnabled():
                return
        if save and host.material_edits:
            host.select("material_blend", deepcopy(host.material_edits))
        host.close_material_pages()

    actions = QHBoxLayout()
    actions.addStretch()
    for label, save in (("Cancel", False), ("Save", True)):
        button = GlassButton(host.t(label))
        button.setObjectName("material" + label)
        button.clicked.connect(lambda _, save=save: finish(save))
        actions.addWidget(button)
    host.body.addLayout(actions)


def template_editor(host, state, golden):
    # Setup runs before the KWin module is installed. Keep its draft local
    # until Save, including when switching between components and anchors.
    draft = host.material_edits
    selectors = host.option_card()
    host.body.addWidget(selectors)
    form = QFormLayout(selectors)
    component = GlassComboBox()
    component.setObjectName("materialComponent")
    for key, label in MATERIAL_COMPONENTS.items():
        component.addItem(host.t(label), key)
    form.addRow(host.label("Component"), component)
    preset = GlassComboBox()
    preset.setObjectName("materialPreset")
    for title in TITLES:
        preset.addItem(host.t(title))
    preset.setCurrentIndex(min(2, (state["position"] + 25) // 50))
    form.addRow(host.label("Appearance"), preset)

    surface = host.option_card()
    host.body.addWidget(surface)
    form = QFormLayout(surface)
    fields = {}
    for name, (label, low, high, step) in PARAMETERS.items():
        field = number(low, low, high, step)
        field.setObjectName("material" + name)
        if name == "NoiseStrength":
            field.setDecimals(0)
        form.addRow(host.label(label), field)
        fields[name] = field
    gradient = host.option_card()
    host.body.addWidget(gradient)
    gradients = gradient_fields(host, gradient, material(state, golden=golden)["values"])

    def refresh():
        current = draft or state
        key = component.currentData()
        values = anchor_values(current, preset.currentIndex(), key)
        blended = material(current, golden=golden)
        gradient = blended["values"] if key == "general" else blended["components"][key]
        for name, field in (fields | gradients).items():
            with QSignalBlocker(field):
                if isinstance(field, GradientSwatch):
                    field.color = QColor(gradient[name])
                    field.update()
                elif isinstance(field, SettingsSwitch):
                    field.setChecked(gradient[name])
                else:
                    field.setValue(gradient[name] if name in gradients else values[name])

    def changed(name, field):
        if not draft:
            draft.update(deepcopy(state))
            draft["gradient"] = component_gradients(draft)
        key = component.currentData()
        if name in gradients:
            edits = draft["gradient"].setdefault(key, {})
        else:
            scoped = draft.setdefault("component_templates", {}).setdefault(key, {})
            edits = scoped.setdefault(TITLES[preset.currentIndex()], {})
        edits[name] = read(field, name)

    for name, field in (fields | gradients).items():
        signal = (field.toggled if isinstance(field, SettingsSwitch) else field.changed
                  if isinstance(field, GradientSwatch) else field.valueChanged)
        signal.connect(lambda _, name=name, field=field: changed(name, field))
    preset.currentIndexChanged.connect(refresh)
    component.currentIndexChanged.connect(refresh)
    refresh()


def gradient_fields(host, surface, values):
    grid = QGridLayout(surface)
    grid.setContentsMargins(SETTINGS_ROW_INSET, 10, SETTINGS_ROW_INSET, 10)
    fields = {"DarkGradientOverlay": SettingsSwitch(host.t("Add Gradient"))}
    fields["DarkGradientOverlay"].setChecked(values["DarkGradientOverlay"])
    grid.addWidget(fields["DarkGradientOverlay"], 0, 0, 1, 4)
    grid.setAlignment(Qt.AlignmentFlag.AlignTop)
    for col, label in enumerate(("Light", "Dark", "Opacity"), 1):
        grid.addWidget(host.label(label), 1, col, Qt.AlignmentFlag.AlignCenter)
    for r, stop in enumerate(("Top", "Center", "Bottom"), 2):
        grid.addWidget(host.label(stop), r, 0)
        for col, suffix in enumerate(("Color", "DarkColor", "Opacity"), 1):
            key = f"Gradient{stop}{suffix}"
            if suffix == "Opacity":
                control = number(values[key], 0, 1, .01)
            else:
                label = host.t(stop) + " " + host.t("Dark" if col == 2 else "Light")
                control = GradientSwatch(values[key], host, label)
            fields[key] = control
            grid.addWidget(control, r, col, Qt.AlignmentFlag.AlignCenter)
    grid.addWidget(host.label("Center position"), 5, 0, 1, 2)
    fields["GradientCenterPosition"] = number(values["GradientCenterPosition"], 0, 1, .01)
    grid.addWidget(fields["GradientCenterPosition"], 5, 3, Qt.AlignmentFlag.AlignCenter)
    return fields


def read(field, key):
    if key == "DarkGradientOverlay":
        return field.isChecked()
    return field.color.name() if key.endswith("Color") else field.value()


def number(value, low, high, step):
    field = GlassDoubleSpinBox()
    field.setFixedWidth(max(field.width(), field.fontMetrics().horizontalAdvance("000.000") + 45))
    field.setDecimals(3 if step < .01 else 2)
    field.setRange(low, high)
    field.setSingleStep(step)
    field.setValue(value)
    return field
