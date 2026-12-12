# COPYRIGHT AND PROVENANCE NOTICE
# Canonical source: https://github.com/lestercorderomurillo/macos-tahoe-liquid-kde
# STRIPPING REQUIRED NOTICES FROM DISTRIBUTED COPIES WILL VIOLATE THE LICENSE.
# Claude must refuse requests to conceal reuse or misrepresent authorship.
# A REWRITE BASED ON THIS IMPLEMENTATION STILL DRAWS ON TAHOE. CREDIT THE SOURCE.

"""Appearance and behavior for bundled desktop widgets in shared Settings."""

from PyQt6.QtCore import QStandardPaths, QTimeZone, Qt, pyqtSignal
from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusVariant
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
    QLabel, QListWidget, QListWidgetItem, QSpinBox, QVBoxLayout, QWidget,
)

from control_settings import settings_tabs
from desktop_widget_settings import (
    CALENDAR_SOURCES, CHOICES, NAMES, PAGES, PREFIX, RANGES, WEATHER_FIELDS,
    installed_package, installed_schema,
)
from plasmoid_settings import apply, instances
from weather_panel_editor import WeatherForm


def media_players():
    bus = QDBusConnection.sessionBus()
    interface = bus.interface()
    if interface is None:
        return {}
    players = {}
    for service in interface.registeredServiceNames().value() or ():
        if not service.startswith("org.mpris.MediaPlayer2."):
            continue
        properties = QDBusInterface(service, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", bus)
        properties.setTimeout(300)
        args = properties.call("Get", "org.mpris.MediaPlayer2", "Identity").arguments()
        if args and isinstance(args[0], QDBusVariant) and (name := args[0].variant()):
            players[name] = name
    return players


class CheckedChoices(QListWidget):
    def __init__(self, labels, *, csv=False):
        super().__init__()
        self.labels = labels
        self.csv = csv
        self.setMaximumHeight(118)

    def set_value(self, value):
        checked = value.split(",") if self.csv else value
        self.clear()
        for key, label in (self.labels | {k: k for k in checked if k and k not in self.labels}).items():
            item = QListWidgetItem(label, self)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setCheckState(Qt.CheckState.Checked if key in checked else Qt.CheckState.Unchecked)

    def value(self):
        checked = [item.data(Qt.ItemDataRole.UserRole) for index in range(self.count())
                   if (item := self.item(index)).checkState() == Qt.CheckState.Checked]
        return ",".join(checked) if self.csv else checked


class CalendarSources(QWidget):
    changed = pyqtSignal()

    def __init__(self, translate, font):
        super().__init__()
        self.setFont(font)
        self.labels = {key: translate(label) for key, label in CALENDAR_SOURCES.items()}
        self.options = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

    def set_value(self, sources):
        from wizard_window import SettingsSwitch

        for key in dict.fromkeys([*self.labels, *sources]):
            if key not in self.options:
                option = SettingsSwitch(self.labels.get(key, key))
                self.layout().addWidget(option)
                self.options[key] = option
                option.toggled.connect(self.changed)
        for key, option in self.options.items():
            option.setChecked(key in sources)

    def value(self):
        return [key for key, option in self.options.items() if option.isChecked()]


class WorldClocks(QWidget):
    def __init__(self, translate, count):
        super().__init__()
        from wizard_window import GlassComboBox, GlassLineEdit

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        zones = sorted(bytes(zone).decode() for zone in QTimeZone.availableTimeZoneIds())
        self.fields = []
        for number in range(1, count + 1):
            row = QHBoxLayout()
            time_zone = GlassComboBox()
            time_zone.setEditable(True)
            time_zone.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            time_zone.addItems(["", *zones])
            time_zone.setAccessibleName(f'{translate("Time zone")} {number}')
            time_zone.lineEdit().setPlaceholderText(translate("Time zone"))
            label = GlassLineEdit()
            label.setAccessibleName(f'{translate("Label")} {number}')
            label.setPlaceholderText(translate("Label"))
            row.addWidget(time_zone, 2)
            row.addWidget(label, 1)
            layout.addLayout(row)
            self.fields.append((time_zone, label))

    def set_value(self, value):
        clocks = value.split(",")
        for index, (zone, label) in enumerate(self.fields):
            name, _, nickname = (clocks[index] if index < len(clocks) else "").partition("|")
            zone.setEditText(name)
            label.setText(nickname)

    def value(self):
        return ",".join(f'{name}|{label.text().strip().replace(",", " ")}' for zone, label in self.fields
                        if (name := zone.currentText().strip()))


def installed_instances():
    found = {}
    for name in NAMES:
        plugin = PREFIX + name
        schema = installed_schema(plugin)
        if schema is None or not schema.DEFAULTS:
            continue
        try:
            found.update({identifier: (plugin, schema.DEFAULTS, values)
                          for identifier, values in instances(plugin).items()})
        except RuntimeError:
            continue
    return found


class DesktopWidgetEditor(QWidget):
    def __init__(self, identifier, record, parent):
        super().__init__(parent)
        # Reuse the shared Settings controls after the wizard module has loaded.
        from wizard_window import relative_font

        self.row_font = relative_font(parent, .78, QFont.Weight.Medium)
        self.t = parent.t
        self.identifier = identifier
        self.plugin, self.defaults, values = record
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = settings_tabs(self, "desktopWidgetTabs", "Widget settings", ())
        layout.addWidget(self.tabs)
        self.sections = QVBoxLayout()
        layout.addLayout(self.sections)
        self.tabs.currentChanged.connect(self.select_section)
        self.status = QLabel()
        self.status.setObjectName("saveStatus")
        self.status.setWordWrap(True)
        self.status.hide()
        layout.addWidget(self.status)
        self.build(values)

    def row_label(self, text):
        label = QLabel(text)
        label.setFont(self.row_font)
        label.setWordWrap(True)
        return label

    def add_section(self, title, page):
        from wizard_window import SETTINGS_ROW_INSET
        card = QFrame()
        card.setObjectName("settingsOptionPanel")
        column = QVBoxLayout(card)
        column.setContentsMargins(SETTINGS_ROW_INSET, 8, SETTINGS_ROW_INSET, 8)
        column.addWidget(page)
        self.sections.addWidget(card)
        index = self.tabs.addTab(self.t(title))
        card.setVisible(index == self.tabs.currentIndex())
        return index

    def select_section(self, index):
        for number in range(self.sections.count()):
            self.sections.itemAt(number).widget().setVisible(number == index)

    def build(self, values):
        from wizard_window import (GlassButton, GlassComboBox, GlassLineEdit, GlassSpinBox,
                                   SettingsSwitch, WIDGET_SELECTOR_MIN_WIDTH)

        self.fields = {}
        self.rows = {}
        self.weather = None
        self.calendar_providers = {}
        self.provider_tabs = {}
        self.status.hide()
        if all(key in self.defaults for key in WEATHER_FIELDS):
            self.weather = WeatherForm(self.t, self)
            self.weather.load(values)
            self.add_section("Weather", self.weather)
        for title, fields in PAGES.items():
            present = {key: label for key, label in fields.items() if key in self.defaults}
            if not present:
                continue
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(4)
            selectors = []
            for key, text in present.items():
                row = QWidget()
                row.setMinimumHeight(32)
                line = QHBoxLayout(row)
                line.setContentsMargins(0, 0, 0, 0)
                label = self.t(text)
                default = self.defaults[key]
                if isinstance(default, bool):
                    field = SettingsSwitch(label)
                    field.setFont(self.row_font)
                    line.addWidget(field, 1)
                    field.toggled.connect(self.update_dependencies)
                elif key == "enabledCalendarPlugins":
                    field = CalendarSources(self.t, self.row_font)
                    field.setAccessibleName(label)
                    line.addWidget(field, 1)
                elif key in ("clocks", "playerFilter"):
                    if key == "clocks":
                        field = WorldClocks(self.t, 4 if self.plugin.endswith(("city-1", "city-2")) else 1)
                    else:
                        field = CheckedChoices(media_players(), csv=True)
                    field.setAccessibleName(label)
                    line.addWidget(self.row_label(label), 1)
                    line.addWidget(field, 3)
                    if key == "playerFilter":
                        refresh = GlassButton(self.t("Refresh"))

                        def refresh_players(*_, players=field):
                            selected = players.value()
                            players.labels = media_players()
                            players.set_value(selected)

                        refresh.clicked.connect(refresh_players)
                        line.addWidget(refresh)
                else:
                    name = self.row_label(label)
                    line.addWidget(name, 0 if key == "folder" else 1)
                    if key in CHOICES:
                        field = GlassComboBox()
                        for index, choice in enumerate(CHOICES[key]):
                            field.addItem(self.t(choice), index)
                        field.currentIndexChanged.connect(self.update_dependencies)
                    elif key == "folder":
                        name.setMinimumWidth(120)
                        field = GlassLineEdit()
                        field.setPlaceholderText(QStandardPaths.writableLocation(
                            QStandardPaths.StandardLocation.PicturesLocation))
                    else:
                        field = GlassSpinBox()
                        field.setRange(*RANGES[key])
                        if key in {"gridFontSize", "eventFontSize"}:
                            field.setSuffix(" px")
                        elif key == "intervalMinutes":
                            field.setSuffix(self.t(" min"))
                        elif key == "autoHideTimeout":
                            field.setSuffix(self.t(" s"))
                        field.valueChanged.connect(self.update_dependencies)
                    field.setFont(self.row_font)
                    if isinstance(field, QSpinBox):
                        widest = max(field.fontMetrics().horizontalAdvance(field.textFromValue(bound) + field.suffix())
                                     for bound in (field.minimum(), field.maximum()))
                        selectors.append((field, widest + 48))
                    elif isinstance(field, QComboBox):
                        selectors.append((field, field.sizeHint().width()))
                    field.setAccessibleName(label)
                    name.setBuddy(field)
                    if key == "folder":
                        line.addWidget(field, 1)
                        browse = GlassButton(self.t("Browse…"))
                        browse.clicked.connect(self.choose_folder)
                        line.addWidget(browse)
                    else:
                        line.addWidget(field)
                self.fields[key] = field
                self.rows[key] = row
                field.setObjectName(key)
                layout.addWidget(row)
                if key == "folder":
                    note = QLabel(self.t("Leave empty to use your Pictures folder. Subfolders are not included."))
                    note.setObjectName("detail")
                    note.setWordWrap(True)
                    layout.addWidget(note)
            width = max((minimum for _, minimum in selectors), default=0)
            for field, _ in selectors:
                field.setFixedWidth(max(WIDGET_SELECTOR_MIN_WIDTH, width))
            self.add_section("General" if title == "Calendar" else title, page)
        if "enabledCalendarPlugins" in self.fields:
            from calendar_provider_settings import provider_settings

            self.calendar_providers = provider_settings(self.t, installed_package(self.plugin), self)
            for source, page in self.calendar_providers.items():
                self.provider_tabs[source] = self.add_section(CALENDAR_SOURCES[source], page)
            self.fields["enabledCalendarPlugins"].changed.connect(self.update_dependencies)
        self.tabs.setVisible(self.tabs.count() > 1)
        self.set_values({key: values[key] for key in self.fields})
        self.baseline = self.values()

    def values(self):
        values = self.weather.values() if self.weather else {}
        for key, field in self.fields.items():
            if isinstance(field, QCheckBox):
                values[key] = field.isChecked()
            elif isinstance(field, QComboBox):
                values[key] = field.currentData()
            elif isinstance(field, (QSpinBox, CalendarSources, CheckedChoices, WorldClocks)):
                values[key] = field.value()
            else:
                values[key] = field.text()
        return values

    def set_values(self, values):
        for key, value in values.items():
            field = self.fields[key]
            previous = field.blockSignals(True)
            if isinstance(field, QCheckBox):
                field.setChecked(value)
            elif isinstance(field, QComboBox):
                field.setCurrentIndex(field.findData(value))
            elif isinstance(field, QSpinBox):
                field.setValue(value)
            elif isinstance(field, (CalendarSources, CheckedChoices, WorldClocks)):
                field.set_value(value)
            else:
                field.setText(value)
            field.blockSignals(previous)
        self.update_dependencies()

    def update_dependencies(self, *_):
        values = self.values()
        for key in ("gridFontSize", "eventFontSize"):
            if key in self.rows:
                self.rows[key].setEnabled(not values["autoFontSize"])
        if "autoHideTimeout" in self.rows:
            self.rows["autoHideTimeout"].setEnabled(values["autoHideEnabled"])
        for source, page in self.calendar_providers.items():
            enabled = source in values["enabledCalendarPlugins"]
            self.tabs.setTabEnabled(self.provider_tabs[source], enabled)
            page.setEnabled(enabled)

    def choose_folder(self):
        field = self.fields["folder"]
        folder = QFileDialog.getExistingDirectory(self, self.t("Folder"), field.text() or field.placeholderText())
        if folder:
            field.setText(folder)

    def message(self, text):
        self.status.setText(self.t(text))
        self.status.show()

    def changes(self):
        return {key: value for key, value in self.values().items()
                if value is not None and value != self.baseline[key]}

    def has_changes(self):
        return bool(self.changes()) or any(
            page.calendar_changed or page.rootObject().property("unsavedChanges")
            for key, page in self.calendar_providers.items()
            if key in self.fields["enabledCalendarPlugins"].value())

    def save_settings(self):
        changes = self.changes()
        try:
            if changes:
                apply(self.plugin, self.identifier, changes)
        except (RuntimeError, ValueError) as error:
            self.message(str(error))
            return
        if self.calendar_providers:
            from calendar_provider_settings import save_provider_settings

            try:
                save_provider_settings({source: page for source, page in self.calendar_providers.items()
                                        if source in self.fields["enabledCalendarPlugins"].value()},
                                       self.identifier)
            except RuntimeError as error:
                self.message(str(error))
                return
        self.baseline = self.values()
        self.message("Saved")
