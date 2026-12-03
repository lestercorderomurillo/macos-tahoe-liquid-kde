"""Material blend controls shared by the installer and installed Settings."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox,
                             QFormLayout, QGridLayout, QHBoxLayout, QVBoxLayout)
from material_templates import PARAMETERS, TITLES, anchor, initial, material
from wizard_window import GlassButton, GlassDoubleSpinBox, GlassSample, SettingsSwitch
from acrylic_glass_editor import GradientSwatch, MaterialSlider


def material_controls(host):
    state = host.choices["material_blend"] or initial(host.choices["glass_style"], host.edition == "Golden Gate")
    preview = GlassSample(host)
    host.body.addWidget(preview, alignment=Qt.AlignmentFlag.AlignHCenter)
    slider = MaterialSlider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(state["position"])
    slider.setAccessibleName(host.t("Liquid Glass"))
    slider.setObjectName("materialBlend")
    host.body.addWidget(slider)
    row = QHBoxLayout()
    host.body.addLayout(row)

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

    def edit(index=None):
        gradient = index is None
        title = "Gradient" if gradient else TITLES[index]
        dialog = host.settings_dialog(title)
        body = QVBoxLayout(dialog)
        fields = {}
        if gradient:
            values = material(state)["values"]
            grid = QGridLayout()
            body.addLayout(grid)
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
            form = QFormLayout()
            body.addLayout(form)
            overrides = state["templates"].get(title, {})
            values = anchor(state, index)["values"] | overrides
            for key, (label, low, high, step) in PARAMETERS.items():
                fields[key] = number(values[key], low, high, step)
                if key == "NoiseStrength":
                    fields[key].setDecimals(0)
                form.addRow(host.label(label), fields[key])
        buttons = QDialogButtonBox()
        save = GlassButton(host.t("Save"))
        save.setDefault(True)
        buttons.addButton(save, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(GlassButton(host.t("Cancel")), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        body.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            edits = {key: field.color.name() if key.endswith("Color") else field.value()
                     for key, field in fields.items()}
            if gradient:
                change(gradient=state["gradient"] | {k: v for k, v in edits.items() if v != values[k]})
            else:
                base = anchor(state, index)["values"]
                change(templates=state["templates"] | {title: {k: v for k, v in edits.items() if v != base[k]}})

    for index, title in enumerate(TITLES):
        if index:
            row.addStretch()
        select = GlassButton(host.t(title))
        select.clicked.connect(lambda _, position=index * 50: slider.setValue(position))
        row.addWidget(select)
        button = GlassButton("…")
        button.setFixedWidth(32)
        button.setAccessibleName(host.t(title) + "…")
        button.setObjectName("edit-" + title)
        button.clicked.connect(lambda _, i=index: edit(i))
        row.addWidget(button)
    gradient_row = QHBoxLayout()
    host.body.addLayout(gradient_row)
    toggle = SettingsSwitch(host.t("Gradient"))
    toggle.clicked.connect(lambda checked: change(gradient=state["gradient"] | {"DarkGradientOverlay": checked}))
    gradient_row.addWidget(toggle)
    gradient_row.addStretch()
    options = GlassButton("…")
    options.setFixedWidth(32)
    options.setAccessibleName(host.t("Gradient") + "…")
    options.setObjectName("edit-Gradient")
    options.clicked.connect(lambda: edit())
    gradient_row.addWidget(options)
    slider.valueChanged.connect(lambda value: change(position=value))
    display()


def number(value, low, high, step):
    field = GlassDoubleSpinBox()
    field.setFixedWidth(max(field.width(), field.fontMetrics().horizontalAdvance("000.000") + 45))
    field.setDecimals(3 if step < .01 else 2)
    field.setRange(low, high)
    field.setSingleStep(step)
    field.setValue(value)
    return field
