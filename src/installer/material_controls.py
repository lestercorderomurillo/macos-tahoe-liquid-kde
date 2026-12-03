"""Material blend controls shared by the installer and installed Settings."""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QFormLayout, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget
from material_templates import PARAMETERS, TITLES, anchor, component_gradients, initial, material
from wizard_window import GRADIENT_COMPONENTS, MATERIAL_PAGES, SETTINGS_ROW_INSET, GlassButton, GlassDoubleSpinBox, GlassSample, SettingsSwitch
from acrylic_glass_editor import GradientSwatch, MaterialSlider, create_acrylic_glass_editor


class MaterialBlendRow(QWidget):
    """Clear and frosted endpoints and the three preset positions."""
    def __init__(self, preview):
        super().__init__(preview)
        self.setGeometry(0, preview.photo_height, preview.width(), 34)
        self.slider = MaterialSlider(Qt.Orientation.Horizontal, self)
        self.slider.setObjectName("materialBlend")
        self.slider.setGeometry(24, 9, self.width() - 48, 24)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = self.palette().windowText().color()
        ink.setAlpha(126)
        for filled, left in ((False, 2), (True, self.width() - 19)):
            back = QRectF(left, 15.5, 13, 10)
            front = back.translated(3, 3)
            painter.setBrush(ink if filled else Qt.BrushStyle.NoBrush)
            painter.setPen(Qt.PenStyle.NoPen if filled else QPen(ink, 1.15))
            painter.drawRoundedRect(back, 3, 3)
            if filled:
                painter.setPen(QPen(self.palette().window().color(), 1))
            painter.drawRoundedRect(front, 4, 4)
        ink.setAlpha(72)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        inset = self.slider.x() + 10
        for x in (inset, self.width() / 2, self.width() - inset):
            painter.drawEllipse(QPointF(x, 29), 1.1, 1.1)


def material_controls(host, *, inline=False):
    golden = host.edition == "Golden Gate"
    state = host.choices["material_blend"] or initial(host.choices["glass_style"], golden)
    preview = GlassSample(host)
    section = QWidget()
    row = QHBoxLayout(section)
    row.setContentsMargins(0, 0, 0, 0)
    if inline:
        row.addWidget(host.label("Liquid Glass"), 1, Qt.AlignmentFlag.AlignTop)
    column = QVBoxLayout()
    row.addLayout(column)
    host.body.addWidget(section)
    column.addWidget(preview, alignment=Qt.AlignmentFlag.AlignHCenter)
    blend_row = MaterialBlendRow(preview)
    slider = blend_row.slider
    slider.setRange(0, 100)
    slider.setValue(state["position"])
    slider.setAccessibleName(host.t("Liquid Glass"))
    slider.setPageStep(50)

    def display():
        values = material(state, golden=golden)["values"]
        preview.values = values
        preview.update()
        slider.setAccessibleDescription(f'{state["position"]}%')

    def change(**changes):
        nonlocal state
        state = state | changes
        host.select("material_blend", state)
        display()

    preview.options.clicked.connect(lambda: host.open_material_page("material-editor"))
    slider.valueChanged.connect(lambda value: change(position=value))
    display()
    return section


def material_page(host):
    golden = host.edition == "Golden Gate"
    state = host.choices["material_blend"] or initial(host.choices["glass_style"], golden)
    page = host.page
    if not host.settings_mode:
        host.body.addWidget(host.label(MATERIAL_PAGES[page], heading=True))
    if page == "material-editor":
        destinations = ["material-" + title.lower() for title in TITLES] + ["material-gradient"]
        if host.settings_mode:
            if host.material_native is None:
                host.material_native = create_acrylic_glass_editor(host, autosave=False,
                                                                  viewport=host.scroll.viewport())
                if host.material_native is not None:
                    host.material_native.hide()
            if host.material_native is not None:
                destinations.append("material-native")
        host.navigation_card(destinations, MATERIAL_PAGES, host.open_material_page)
    elif page == "material-gradient":
        host.navigation_card(["material-" + key for key in GRADIENT_COMPONENTS],
                             MATERIAL_PAGES, host.open_material_page)
    elif page == "material-native" and host.material_native is not None:
        host.body.addWidget(host.material_native)
        host.material_native.show()
    elif page != "material-native":
        key = page.removeprefix("material-")
        panel = host.option_card()
        host.body.addWidget(panel)
        title = MATERIAL_PAGES[page]
        if key in GRADIENT_COMPONENTS:
            blended = material(state, golden=golden)
            values = blended["values"] if key == "general" else blended["components"][key]
            fields = gradient_fields(host, panel, values | host.material_edits.get(page, {}))
        else:
            form = QFormLayout(panel)
            values = anchor(state, TITLES.index(title))["values"] | state["templates"].get(title, {})
            values |= host.material_edits.get(page, {})
            fields = {}
            for name, (label, low, high, step) in PARAMETERS.items():
                field = number(values[name], low, high, step)
                if name == "NoiseStrength":
                    field.setDecimals(0)
                fields[name] = field
                form.addRow(host.label(label), field)
        for name, field in fields.items():
            signal = (field.toggled if isinstance(field, SettingsSwitch) else field.changed
                      if isinstance(field, GradientSwatch) else field.valueChanged)
            def changed(_, field=field, name=name):
                host.material_edits.setdefault(page, {})[name] = read(field, name)
            signal.connect(changed)

    def finish(save):
        if save:
            native = host.material_native
            if native is not None and native.apply_button.isEnabled():
                native.save()
                if native.apply_button.isEnabled():
                    host.open_material_page("material-native")
                    return
            if host.material_edits:
                templates = dict(state["templates"])
                gradients = dict(component_gradients(state))
                for route, edits in host.material_edits.items():
                    key = route.removeprefix("material-")
                    if key in GRADIENT_COMPONENTS:
                        gradients[key] = gradients.get(key, {}) | edits
                    else:
                        title = MATERIAL_PAGES[route]
                        base = anchor(state, TITLES.index(title))["values"]
                        overrides = templates.get(title, {}) | edits
                        templates[title] = {k: v for k, v in overrides.items() if v != base[k]}
                host.select("material_blend", state | {"templates": templates, "gradient": gradients})
        host.close_material_pages()

    actions = QHBoxLayout()
    actions.addStretch()
    for label, save in (("Cancel", False), ("Save", True)):
        button = GlassButton(host.t(label))
        button.setObjectName("material" + label)
        button.clicked.connect(lambda _, save=save: finish(save))
        actions.addWidget(button)
    host.body.addLayout(actions)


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
