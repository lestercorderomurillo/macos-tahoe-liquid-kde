"""Material blend controls shared by the installer and installed Settings."""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox,
                             QFrame, QFormLayout, QGridLayout, QHBoxLayout, QScrollArea, QSizePolicy, QTabBar, QTabWidget, QVBoxLayout, QWidget)
from material_templates import PARAMETERS, TITLES, anchor, initial, material
from wizard_window import GlassButton, GlassDoubleSpinBox, GlassSample, SettingsSwitch, WindowHeader, light_control_surface
from acrylic_glass_editor import GradientSwatch, MaterialSlider, create_acrylic_glass_editor


class MaterialTabs(QTabBar):
    """Keep native tab navigation and paint the active segment with the Settings glass."""
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        light = light_control_surface(self)
        track = self.tabRect(0).united(self.tabRect(self.count() - 1)).adjusted(1, 1, -1, -1)
        radius = track.height() / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 16) if light else QColor(255, 255, 255, 22))
        painter.drawRoundedRect(track, radius, radius)
        for index in range(self.count()):
            rect = self.tabRect(index).adjusted(3, 3, -3, -3)
            active = index == self.currentIndex()
            if active:
                painter.setPen(Qt.PenStyle.NoPen)
                radius = rect.height() / 2
                painter.setBrush(QColor(0, 0, 0, 24))
                painter.drawRoundedRect(rect.translated(0, 1), radius, radius)
                painter.setBrush(QColor("white") if light else QColor("#646468"))
                if self.hasFocus() and self.testAttribute(Qt.WidgetAttribute.WA_KeyboardFocusChange):
                    painter.setPen(QPen(self.palette().highlight().color(), 2))
                painter.drawRoundedRect(rect, radius, radius)
            font = QFont(self.font())
            if active:
                font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(self.palette().text().color())
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.tabText(index))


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
        toggle.setChecked(values["DarkGradientOverlay"])
        slider.setAccessibleDescription(f'{state["position"]}%')

    def change(**changes):
        nonlocal state
        state = state | changes
        host.select("material_blend", state)
        display()

    def edit():
        dialog = host.settings_dialog("Advanced settings")
        dialog.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        dialog.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        dialog.setAutoFillBackground(False)
        outer = QVBoxLayout(dialog)
        outer.setContentsMargins(0, 0, 0, 0)
        surface = QFrame(dialog)
        surface.setObjectName("materialDialogSurface")
        surface.setStyleSheet("QFrame#materialDialogSurface {background: palette(window); "
                              "border: 1px solid palette(mid); border-radius: 18px;}")
        outer.addWidget(surface)
        body = QVBoxLayout(surface)
        body.setContentsMargins(16, 12, 16, 14)
        body.setSpacing(10)
        header = WindowHeader(surface)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.addWidget(host.label("Advanced settings"), alignment=Qt.AlignmentFlag.AlignCenter)
        header.setFixedHeight(header_layout.sizeHint().height() + 6)
        body.addWidget(header)
        tabs = QTabWidget(dialog)
        tabs.setTabBar(MaterialTabs(tabs))
        tabs.setDocumentMode(True)
        tabs.setStyleSheet("QTabWidget#materialTabs::pane {border: 0; background: transparent;}"
                           "QTabWidget#materialTabs QWidget#materialPage {background: transparent;}")
        tabs.tabBar().setExpanding(True)
        tabs.tabBar().setUsesScrollButtons(False)
        tabs.tabBar().setElideMode(Qt.TextElideMode.ElideNone)
        tabs.setObjectName("materialTabs")
        body.addWidget(tabs)
        editors = {}
        initial_values = {}
        for index, title in enumerate((*TITLES, "Gradient")):
            page = QWidget()
            page.setObjectName("materialPage")
            tabs.addTab(page, host.t(title))
            fields = {}
            editors[title] = fields
            if title == "Gradient":
                values = material(state, golden=golden)["values"]
                grid = QGridLayout(page)
                grid.setContentsMargins(8, 16, 8, 4)
                grid.setAlignment(Qt.AlignmentFlag.AlignTop)
                for col, label in enumerate(("Light", "Dark", "Opacity"), 1):
                    grid.addWidget(host.label(label), 0, col, Qt.AlignmentFlag.AlignCenter)
                for r, stop in enumerate(("Top", "Center", "Bottom"), 1):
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
                grid.addWidget(host.label("Center position"), 4, 0, 1, 2)
                fields["GradientCenterPosition"] = number(values["GradientCenterPosition"], 0, 1, .01)
                grid.addWidget(fields["GradientCenterPosition"], 4, 3, Qt.AlignmentFlag.AlignCenter)
            else:
                form = QFormLayout(page)
                form.setContentsMargins(8, 16, 8, 4)
                form.setHorizontalSpacing(18)
                overrides = state["templates"].get(title, {})
                values = anchor(state, index)["values"] | overrides
                for key, (label, low, high, step) in PARAMETERS.items():
                    fields[key] = number(values[key], low, high, step)
                    if key == "NoiseStrength":
                        fields[key].setDecimals(0)
                    form.addRow(host.label(label), fields[key])
            initial_values[title] = {key: read(field, key) for key, field in fields.items()}
        native = scroll_page = None
        if host.settings_mode:
            scroll_page = QScrollArea(dialog)
            scroll_page.setObjectName("pageScroll")
            scroll_page.setFrameShape(QScrollArea.Shape.NoFrame)
            scroll_page.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            native = create_acrylic_glass_editor(host, autosave=False, viewport=scroll_page.viewport())
            if native is not None:
                scroll_page.setWidgetResizable(True)
                native.body.setContentsMargins(0, 16, 0, 4)
                native.body.setSpacing(10)
                scroll_page.setWidget(native)
                tabs.addTab(scroll_page, host.t("Acrylic Glass"))
            else:
                scroll_page.hide()
        tabs.setMinimumWidth(tabs.tabBar().sizeHint().width() + 12)
        preferred_width = min(640, dialog.screen().availableGeometry().width() - 32)
        dialog.setMinimumWidth(preferred_width)
        def fit_page(index):
            page = tabs.widget(index)
            width = max(dialog.width(), preferred_width)
            if page is scroll_page:
                width = max(width, native.minimumSizeHint().width() + 56)
            height = page.sizeHint().height() if page is not scroll_page else 370
            tabs.setFixedHeight(tabs.tabBar().sizeHint().height() + height + 8)
            body.invalidate()
            body.activate()
            dialog.setFixedHeight(body.sizeHint().height())
            dialog.resize(width, dialog.height())
        tabs.currentChanged.connect(fit_page)
        tabs.setCurrentIndex(min(2, (state["position"] + 25) // 50))
        buttons = QDialogButtonBox()
        save = GlassButton(host.t("Save"))
        save.setDefault(True)
        buttons.addButton(save, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(GlassButton(host.t("Cancel")), QDialogButtonBox.ButtonRole.RejectRole)
        def accept():
            if native is not None and native.apply_button.isEnabled():
                native.save()
                if native.apply_button.isEnabled():
                    tabs.setCurrentWidget(scroll_page)
                    return
            dialog.accept()
        buttons.accepted.connect(accept)
        buttons.rejected.connect(dialog.reject)
        body.addWidget(buttons)
        fit_page(tabs.currentIndex())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            templates = dict(state["templates"])
            gradient = dict(state["gradient"])
            for index, (title, fields) in enumerate(editors.items()):
                values = {key: read(field, key) for key, field in fields.items()}
                edits = {k: v for k, v in values.items() if v != initial_values[title][k]}
                if not edits:
                    continue
                if title == "Gradient":
                    gradient.update(edits)
                else:
                    base = anchor(state, index)["values"]
                    overrides = templates.get(title, {}) | edits
                    templates[title] = {k: v for k, v in overrides.items() if v != base[k]}
            if templates != state["templates"] or gradient != state["gradient"]:
                change(templates=templates, gradient=gradient)
        dialog.deleteLater()

    footer = QWidget()
    footer.setFixedWidth(preview.width())
    gradient_row = QHBoxLayout(footer)
    gradient_row.setContentsMargins(0, 0, 0, 0)
    column.addWidget(footer, alignment=Qt.AlignmentFlag.AlignHCenter)
    toggle = SettingsSwitch(host.t("Add Gradient"))
    toggle.clicked.connect(lambda checked: change(gradient=state["gradient"] | {"DarkGradientOverlay": checked}))
    gradient_row.addWidget(toggle)
    gradient_row.addStretch()
    preview.options.clicked.connect(edit)
    slider.valueChanged.connect(lambda value: change(position=value))
    display()
    return section


def read(field, key):
    return field.color.name() if key.endswith("Color") else field.value()


def number(value, low, high, step):
    field = GlassDoubleSpinBox()
    field.setFixedWidth(max(field.width(), field.fontMetrics().horizontalAdvance("000.000") + 45))
    field.setDecimals(3 if step < .01 else 2)
    field.setRange(low, high)
    field.setSingleStep(step)
    field.setValue(value)
    return field
