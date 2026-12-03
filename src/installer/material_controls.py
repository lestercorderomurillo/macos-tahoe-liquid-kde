"""Material blend controls shared by the installer and installed Settings."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QPainter
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox,
                             QFormLayout, QGridLayout, QHBoxLayout, QScrollArea, QSizePolicy, QTabBar, QTabWidget, QVBoxLayout, QWidget)
from material_templates import PARAMETERS, TITLES, anchor, initial, material
from wizard_window import GlassButton, GlassDoubleSpinBox, GlassSample, SettingsSwitch, paint_glass_control
from acrylic_glass_editor import GradientSwatch, MaterialSlider, create_acrylic_glass_editor


class MaterialTabs(QTabBar):
    """Keep native tab navigation and paint the active segment with the Settings glass."""
    def paintEvent(self, event):
        painter = QPainter(self)
        paint_glass_control(self, painter)
        for index in range(self.count()):
            rect = self.tabRect(index).adjusted(3, 3, -3, -3)
            active = index == self.currentIndex()
            if active:
                paint_glass_control(self, painter, bounds=rect)
            font = QFont(self.font())
            font.setBold(active)
            painter.setFont(font)
            painter.setPen(self.palette().highlight().color() if active else self.palette().text().color())
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.tabText(index))


def material_controls(host):
    state = host.choices["material_blend"] or initial(host.choices["glass_style"], host.edition == "Golden Gate")
    preview = GlassSample(host)
    host.body.addWidget(preview, alignment=Qt.AlignmentFlag.AlignHCenter)
    slider = MaterialSlider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(state["position"])
    slider.setAccessibleName(host.t("Liquid Glass"))
    slider.setObjectName("materialBlend")
    overlay = QVBoxLayout(preview)
    overlay.setContentsMargins(14, 0, 14, 10)
    overlay.addStretch()
    overlay.addWidget(slider)

    def display():
        values = material(state)["values"]
        preview.strength = values["BlurStrength"]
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
        body = QVBoxLayout(dialog)
        tabs = QTabWidget(dialog)
        tabs.setTabBar(MaterialTabs(tabs))
        tabs.setDocumentMode(True)
        tabs.tabBar().setUsesScrollButtons(False)
        tabs.tabBar().setElideMode(Qt.TextElideMode.ElideNone)
        tabs.setObjectName("materialTabs")
        body.addWidget(tabs)
        editors = {}
        initial_values = {}
        for index, title in enumerate((*TITLES, "Gradient")):
            page = QWidget()
            tabs.addTab(page, host.t(title))
            fields = {}
            editors[title] = fields
            if title == "Gradient":
                values = material(state)["values"]
                grid = QGridLayout(page)
                grid.setAlignment(Qt.AlignmentFlag.AlignTop)
                for col, label in enumerate(("Light", "Dark", "Opacity"), 1):
                    grid.addWidget(host.label(label), 0, col)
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
                grid.addWidget(fields["GradientCenterPosition"], 4, 3)
            else:
                form = QFormLayout(page)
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
            scroll_page.setFrameShape(QScrollArea.Shape.NoFrame)
            scroll_page.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            native = create_acrylic_glass_editor(host, autosave=False, viewport=scroll_page.viewport())
            if native is not None:
                scroll_page.setWidgetResizable(True)
                scroll_page.setWidget(native)
                tabs.addTab(scroll_page, host.t("Acrylic Glass"))
            else:
                scroll_page.hide()
        tabs.setMinimumWidth(tabs.tabBar().sizeHint().width() + 12)
        def fit_page(index):
            page = tabs.widget(index)
            dialog.setMinimumWidth(native.minimumSizeHint().width() + 56 if page is scroll_page else 0)
            height = page.sizeHint().height() if page is not scroll_page else 370
            tabs.setFixedHeight(tabs.tabBar().sizeHint().height() + height + 8)
            dialog.adjustSize()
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
    host.body.addWidget(footer, alignment=Qt.AlignmentFlag.AlignHCenter)
    toggle = SettingsSwitch(host.t("Add Gradient"))
    toggle.clicked.connect(lambda checked: change(gradient=state["gradient"] | {"DarkGradientOverlay": checked}))
    gradient_row.addWidget(toggle)
    gradient_row.addStretch()
    options = GlassButton("…")
    options.setFixedWidth(32)
    options.setAccessibleName(host.t("Advanced settings"))
    options.setToolTip(options.accessibleName())
    options.setObjectName("materialAdvanced")
    options.clicked.connect(edit)
    gradient_row.addWidget(options)
    slider.valueChanged.connect(lambda value: change(position=value))
    display()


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
