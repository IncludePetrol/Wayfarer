"""Settings and route-planning window."""

from __future__ import annotations

import json
import logging

from PySide6.QtCore import QStringListModel, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __app_name__, __author__, __licence__, __version__, spansh, theme
from ..automation import autoplot, bindings as bindings_module, keycodes
from ..journal import watcher as watcher_module
from ..journal.state import pretty_ship_type
from ..voice import engine as voice_engine, messages as voice_messages
from . import style
from .pointpicker import PointPicker

log = logging.getLogger(__name__)

AUTOCOMPLETE_DELAY_MS = 280


class MainWindow(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.settings = controller.settings
        # Tabs are built before the stylesheet is applied and some of them colour their
        # own labels, so the palette has to be in place first.
        self._palette = controller.palette

        self.setWindowTitle(f"{__app_name__} {__version__}  -  {__author__}")
        self.resize(940, 680)

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        self.tabs.addTab(self._build_route_tab(), "ROUTE")
        self.tabs.addTab(self._build_ship_tab(), "SHIP")
        self.tabs.addTab(self._build_overlay_tab(), "OVERLAY")
        self.tabs.addTab(self._build_automation_tab(), "AUTOMATION")
        self.tabs.addTab(self._build_voice_tab(), "VOICE")
        self.tabs.addTab(self._build_about_tab(), "ABOUT")

        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("Ready.")
        # Pinned to the right of the status bar, so it is on screen on every tab
        # rather than only on the one nobody opens twice.
        self._byline = QLabel(__author__)
        self._byline.setProperty("role", "byline")
        self.statusBar().addPermanentWidget(self._byline)

        controller.status_message.connect(self._on_status)
        controller.state_changed.connect(self.refresh)

        self._completer_timer = QTimer(self)
        self._completer_timer.setSingleShot(True)
        self._completer_timer.timeout.connect(self._update_completions)

        self.apply_palette(controller.palette)
        self.refresh()

    # ---- theming -------------------------------------------------------------
    def apply_palette(self, palette) -> None:
        self.setStyleSheet(style.qt_stylesheet(palette))
        self._palette = palette
        self.refresh()

    # ================================================================= ROUTE ==
    def _build_route_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # -- where to --
        where = QGroupBox("DESTINATION")
        grid = QGridLayout(where)
        grid.setHorizontalSpacing(12)

        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText("Read from the journal")
        self.use_current_check = QCheckBox("Start from my current system")
        self.use_current_check.setChecked(True)
        self.use_current_check.toggled.connect(self._on_use_current_toggled)

        self.destination_edit = QLineEdit()
        self.destination_edit.setPlaceholderText("e.g. Colonia")
        self._completer_model = QStringListModel()
        completer = QCompleter(self._completer_model, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.destination_edit.setCompleter(completer)
        self.destination_edit.textEdited.connect(
            lambda _: self._completer_timer.start(AUTOCOMPLETE_DELAY_MS)
        )
        self.destination_edit.returnPressed.connect(self._on_plot_clicked)

        grid.addWidget(QLabel("From"), 0, 0)
        grid.addWidget(self.source_edit, 0, 1)
        grid.addWidget(self.use_current_check, 0, 2)
        grid.addWidget(QLabel("To"), 1, 0)
        grid.addWidget(self.destination_edit, 1, 1, 1, 2)
        grid.setColumnStretch(1, 1)
        layout.addWidget(where)

        # -- how --
        options = QGroupBox("PLOT OPTIONS")
        options_layout = QGridLayout(options)

        self.algorithm_combo = QComboBox()
        for name in spansh.ALGORITHMS:
            self.algorithm_combo.addItem(name.capitalize(), name)
        self.algorithm_combo.setCurrentText(self.settings.plot.algorithm.capitalize())
        self.algorithm_combo.setToolTip(
            "Optimistic plots the fewest jumps and assumes everything goes well.\n"
            "Pessimistic leaves more fuel margin. Fastest trades quality for speed.\n"
            "Exact searches hardest and takes the longest to return."
        )

        self.supercharge_check = QCheckBox("Use neutron supercharging")
        self.supercharge_check.setChecked(self.settings.plot.use_supercharge)
        self.supercharge_check.setToolTip(
            "Route through neutron stars for a 4x jump boost. Costs FSD integrity."
        )

        self.compensate_boost_check = QCheckBox("Correct for this drive's boost")
        self.compensate_boost_check.setChecked(self.settings.plot.compensate_boost)
        self.compensate_boost_check.setToolTip(
            "Spansh assumes every neutron boost is 4x. A Mk II Supercharge Optimised\n"
            "drive gets 6x, so without this the route wastes a third of every boosted\n"
            "jump. Wayfarer hands the plotter the extra range to make up for it, and\n"
            "warns if the result contains a jump that needs a boost it will not have."
        )

        self.injections_check = QCheckBox("Use FSD injections")
        self.injections_check.setChecked(self.settings.plot.use_injections)
        self.injections_check.setToolTip("Allow synthesised FSD injections on any jump.")

        self.injections_required_check = QCheckBox("Injections only when required")
        self.injections_required_check.setChecked(
            self.settings.plot.use_injections_when_required
        )

        self.exclude_secondary_check = QCheckBox("Avoid secondary stars")
        self.exclude_secondary_check.setChecked(self.settings.plot.exclude_secondary)
        self.exclude_secondary_check.setToolTip(
            "Skip systems where the scoopable star is not the arrival star."
        )

        self.supercharged_check = QCheckBox("Already supercharged")
        self.supercharged_check.setToolTip(
            "Tick if the FSD is charged from a neutron star right now."
        )

        self.cargo_spin = QSpinBox()
        self.cargo_spin.setRange(0, 2048)
        self.cargo_spin.setSuffix(" t")
        self.cargo_spin.setValue(self.settings.plot.cargo)
        self.cargo_spin.setToolTip("Cargo aboard. Heavier ships jump shorter.")

        options_layout.addWidget(QLabel("Algorithm"), 0, 0)
        options_layout.addWidget(self.algorithm_combo, 0, 1)
        options_layout.addWidget(QLabel("Cargo"), 0, 2)
        options_layout.addWidget(self.cargo_spin, 0, 3)
        options_layout.addWidget(self.supercharge_check, 1, 0, 1, 2)
        options_layout.addWidget(self.exclude_secondary_check, 1, 2, 1, 2)
        options_layout.addWidget(self.injections_check, 2, 0, 1, 2)
        options_layout.addWidget(self.injections_required_check, 2, 2, 1, 2)
        options_layout.addWidget(self.supercharged_check, 3, 0, 1, 2)
        options_layout.addWidget(self.compensate_boost_check, 3, 2, 1, 2)
        options_layout.setColumnStretch(1, 1)
        options_layout.setColumnStretch(3, 1)
        layout.addWidget(options)

        # -- actions --
        actions = QHBoxLayout()
        self.plot_button = QPushButton("Plot route")
        self.plot_button.setProperty("accent", "true")
        self.plot_button.clicked.connect(self._on_plot_clicked)

        self.replot_button = QPushButton("Re-plot from here")
        self.replot_button.setToolTip(
            "Plot again from the system you are in now, keeping the same destination."
        )
        self.replot_button.clicked.connect(self._on_replot_clicked)

        self.copy_button = QPushButton("Copy next system")
        self.copy_button.clicked.connect(self.controller.copy_next_system)

        self.clear_button = QPushButton("Clear route")
        self.clear_button.clicked.connect(self.controller.clear_route)

        actions.addWidget(self.plot_button)
        actions.addWidget(self.replot_button)
        actions.addStretch(1)
        actions.addWidget(self.copy_button)
        actions.addWidget(self.clear_button)
        layout.addLayout(actions)

        # -- the route itself --
        self.route_summary = QLabel("No route plotted.")
        self.route_summary.setProperty("role", "hint")
        layout.addWidget(self.route_summary)

        self.route_table = QTableWidget(0, 6)
        self.route_table.setHorizontalHeaderLabels(
            ["#", "SYSTEM", "JUMP", "REMAINING", "FUEL", "NOTES"]
        )
        self.route_table.verticalHeader().setVisible(False)
        self.route_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.route_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.route_table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column in (0, 2, 3, 4, 5):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.route_table.itemDoubleClicked.connect(self._on_route_row_activated)
        self.route_table.setToolTip("Double-click a system to copy it to the clipboard.")
        layout.addWidget(self.route_table, 1)

        return page

    # ================================================================== SHIP ==
    def _build_ship_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        intro = QLabel(
            "These figures come straight from the game's own Loadout entry, engineering "
            "included. There is nothing to export or paste."
        )
        intro.setProperty("role", "hint")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        box = QGroupBox("DETECTED SHIP")
        self.ship_form = QFormLayout(box)
        self.ship_labels: dict[str, QLabel] = {}
        for key, caption in (
            ("ship", "Ship"),
            ("fsd", "Frame Shift Drive"),
            ("optimal_mass", "Optimal mass"),
            ("max_fuel", "Max fuel per jump"),
            ("constants", "Fuel multiplier / power"),
            ("mass", "Unladen mass"),
            ("tank", "Fuel capacity"),
            ("boost", "Guardian booster"),
            ("range", "Max jump range"),
            ("check", "Cross-check"),
            ("fsd_health", "FSD integrity"),
        ):
            value = QLabel("-")
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.ship_labels[key] = value
            self.ship_form.addRow(caption, value)
        layout.addWidget(box)

        self.ship_warning = QLabel("")
        self.ship_warning.setWordWrap(True)
        self.ship_warning.setProperty("role", "warning")
        layout.addWidget(self.ship_warning)

        layout.addStretch(1)
        return page

    # =============================================================== OVERLAY ==
    def _build_overlay_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        display = QGroupBox("DISPLAY")
        form = QFormLayout(display)

        self.overlay_enabled_check = QCheckBox("Show the overlay")
        self.overlay_enabled_check.setChecked(self.settings.overlay.enabled)
        self.overlay_enabled_check.toggled.connect(self.controller.set_overlay_enabled)

        self.overlay_locked_check = QCheckBox("Locked (clicks pass through to the game)")
        self.overlay_locked_check.setChecked(self.settings.overlay.locked)
        self.overlay_locked_check.toggled.connect(self._on_overlay_changed)
        self.overlay_locked_check.setToolTip(
            "Unlock to drag the overlay somewhere else, then lock it again."
        )

        self.overlay_compact_check = QCheckBox("Compact (hide fuel gauge and upcoming list)")
        self.overlay_compact_check.setChecked(self.settings.overlay.compact)
        self.overlay_compact_check.toggled.connect(self._on_overlay_changed)

        self.overlay_scale_spin = QDoubleSpinBox()
        self.overlay_scale_spin.setRange(0.6, 2.0)
        self.overlay_scale_spin.setSingleStep(0.05)
        self.overlay_scale_spin.setValue(self.settings.overlay.scale)
        self.overlay_scale_spin.valueChanged.connect(self._on_overlay_changed)

        self.overlay_opacity_spin = QDoubleSpinBox()
        self.overlay_opacity_spin.setRange(0.25, 1.0)
        self.overlay_opacity_spin.setSingleStep(0.05)
        self.overlay_opacity_spin.setValue(self.settings.overlay.opacity)
        self.overlay_opacity_spin.valueChanged.connect(self._on_overlay_changed)

        self.overlay_upcoming_spin = QSpinBox()
        self.overlay_upcoming_spin.setRange(0, 10)
        self.overlay_upcoming_spin.setValue(self.settings.overlay.show_upcoming)
        self.overlay_upcoming_spin.valueChanged.connect(self._on_overlay_changed)

        form.addRow(self.overlay_enabled_check)
        form.addRow(self.overlay_locked_check)
        form.addRow(self.overlay_compact_check)
        form.addRow("Scale", self.overlay_scale_spin)
        form.addRow("Opacity", self.overlay_opacity_spin)
        form.addRow("Upcoming systems", self.overlay_upcoming_spin)
        layout.addWidget(display)

        colour_box = QGroupBox("COLOUR")
        colour_form = QFormLayout(colour_box)

        self.theme_follow_check = QCheckBox("Match my in-game HUD colour")
        self.theme_follow_check.setChecked(self.settings.theme.follow_game)
        self.theme_follow_check.toggled.connect(self._on_theme_changed)
        self.theme_follow_check.setToolTip(
            "Reads GraphicsConfigurationOverride.xml and derives the same colour the "
            "game tints its interface with."
        )

        self.theme_preset_combo = QComboBox()
        for name in theme.PRESETS:
            self.theme_preset_combo.addItem(name)
        self.theme_preset_combo.setCurrentText(self.settings.theme.preset)
        self.theme_preset_combo.currentTextChanged.connect(self._on_theme_changed)

        self.theme_custom_edit = QLineEdit(self.settings.theme.custom_hex)
        self.theme_custom_edit.setPlaceholderText("#FF7100")
        self.theme_custom_edit.editingFinished.connect(self._on_theme_changed)

        self.theme_detected_label = QLabel("-")
        self.theme_detected_label.setProperty("role", "hint")

        colour_form.addRow(self.theme_follow_check)
        colour_form.addRow("Detected", self.theme_detected_label)
        colour_form.addRow("Preset", self.theme_preset_combo)
        colour_form.addRow("Custom hex", self.theme_custom_edit)
        layout.addWidget(colour_box)

        note = QLabel(
            "The overlay draws on top of Elite Dangerous in Borderless or Windowed mode. "
            "Exclusive fullscreen hides every other window, including this one."
        )
        note.setProperty("role", "hint")
        note.setWordWrap(True)
        layout.addWidget(note)

        layout.addStretch(1)
        return page

    # ============================================================ AUTOMATION ==
    def _build_automation_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        clip = QGroupBox("CLIPBOARD")
        clip_layout = QVBoxLayout(clip)
        self.auto_copy_check = QCheckBox(
            "Copy the next system as soon as I arrive"
        )
        self.auto_copy_check.setChecked(self.settings.automation.auto_copy)
        self.auto_copy_check.toggled.connect(self._on_automation_changed)
        clip_layout.addWidget(self.auto_copy_check)
        layout.addWidget(clip)

        auto = QGroupBox("AUTO-PLOT  (EXPERIMENTAL)")
        auto_layout = QVBoxLayout(auto)

        warning = QLabel(
            "This replays keystrokes and mouse clicks into the galaxy map: open it, "
            "search for the system, hold the click in the middle of the screen to plot, "
            "then Escape out. Frontier moves that interface between updates, so the "
            "sequence below may need adjusting. It only ever runs while Elite Dangerous "
            "is the active window, and Escape cancels the countdown before it starts."
        )
        warning.setProperty("role", "warning")
        warning.setWordWrap(True)
        auto_layout.addWidget(warning)

        self.auto_plot_check = QCheckBox("Plot the next system automatically on arrival")
        self.auto_plot_check.setChecked(self.settings.automation.auto_plot)
        self.auto_plot_check.toggled.connect(self._on_automation_changed)
        auto_layout.addWidget(self.auto_plot_check)

        timing = QFormLayout()
        self.auto_delay_spin = QDoubleSpinBox()
        self.auto_delay_spin.setRange(0.0, 60.0)
        self.auto_delay_spin.setSingleStep(0.5)
        self.auto_delay_spin.setSuffix(" s")
        self.auto_delay_spin.setValue(self.settings.automation.auto_plot_delay)
        self.auto_delay_spin.valueChanged.connect(self._on_automation_changed)

        self.auto_countdown_spin = QDoubleSpinBox()
        self.auto_countdown_spin.setRange(0.5, 30.0)
        self.auto_countdown_spin.setSingleStep(0.5)
        self.auto_countdown_spin.setSuffix(" s")
        self.auto_countdown_spin.setValue(self.settings.automation.auto_plot_countdown)
        self.auto_countdown_spin.valueChanged.connect(self._on_automation_changed)

        self.require_focus_check = QCheckBox("Only when the game has focus")
        self.require_focus_check.setChecked(self.settings.automation.require_game_focus)
        self.require_focus_check.toggled.connect(self._on_automation_changed)

        self.galaxy_key_edit = QLineEdit(self.settings.automation.galaxy_map_key)
        self.galaxy_key_edit.setMaximumWidth(220)
        self.galaxy_key_edit.setPlaceholderText("Read from the game bindings")
        self.galaxy_key_edit.editingFinished.connect(self._on_automation_changed)
        self.galaxy_key_edit.setToolTip(
            "Override the galaxy map key, written the way the game does: Key_F6, "
            "Key_Tab, Key_Numpad_5 and so on."
        )

        timing.addRow("Wait after arrival", self.auto_delay_spin)
        timing.addRow("Cancellable countdown", self.auto_countdown_spin)
        timing.addRow("Galaxy map key", self.galaxy_key_edit)
        timing.addRow(self.require_focus_check)
        auto_layout.addLayout(timing)

        self.bindings_label = QLabel("-")
        self.bindings_label.setWordWrap(True)
        auto_layout.addWidget(self.bindings_label)

        auto_layout.addWidget(self._build_long_jump_box())

        sequence_buttons = QHBoxLayout()
        self.sequence_which_combo = QComboBox()
        self.sequence_which_combo.addItem("Plot route", False)
        self.sequence_which_combo.addItem("Set target", True)
        self.sequence_which_combo.setToolTip(
            "Which of the two macros to edit: the one that plots a route, or the one "
            "that only targets the system for a jump too long to plot."
        )
        self.sequence_which_combo.currentIndexChanged.connect(self._on_sequence_which)
        sequence_buttons.addWidget(QLabel("Sequence"))
        sequence_buttons.addWidget(self.sequence_which_combo)
        self.edit_sequence_button = QPushButton("Edit sequence")
        self.edit_sequence_button.setCheckable(True)
        self.edit_sequence_button.toggled.connect(self._on_toggle_sequence_editor)
        self.reset_sequence_button = QPushButton("Reset to default")
        self.reset_sequence_button.clicked.connect(self._on_reset_sequence)
        self.test_sequence_button = QPushButton("Test now")
        self.test_sequence_button.setToolTip(
            "Runs the sequence against whatever the next system is. Focus the game "
            "first - you have a few seconds after clicking."
        )
        self.test_sequence_button.clicked.connect(self._on_test_sequence)
        sequence_buttons.addWidget(self.edit_sequence_button)
        sequence_buttons.addWidget(self.reset_sequence_button)
        sequence_buttons.addStretch(1)
        sequence_buttons.addWidget(self.test_sequence_button)
        auto_layout.addLayout(sequence_buttons)

        self.sequence_edit = QPlainTextEdit()
        self.sequence_edit.setFont(style.font(12, mono=True))
        self.sequence_edit.setVisible(False)
        self.sequence_edit.setPlaceholderText("JSON list of steps")
        auto_layout.addWidget(self.sequence_edit)

        self.save_sequence_button = QPushButton("Save sequence")
        self.save_sequence_button.setVisible(False)
        self.save_sequence_button.clicked.connect(self._on_save_sequence)
        auto_layout.addWidget(self.save_sequence_button)

        layout.addWidget(auto)
        layout.addStretch(1)
        return page

    def _build_long_jump_box(self) -> QWidget:
        """Settings for jumps the game's own plotter cannot lay in."""
        automation = self.settings.automation
        box = QGroupBox("LONG JUMPS")
        layout = QVBoxLayout(box)

        hint = QLabel(
            "A jump only a neutron supercharge can make is longer than the game will "
            "plot a single hop for, and asking it to plot one lays in a different "
            "route instead. Past the distance below Wayfarer only sets the system as "
            "the target and leaves the jump to you."
        )
        hint.setProperty("role", "hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        form = QFormLayout()
        self.target_only_spin = QDoubleSpinBox()
        self.target_only_spin.setRange(0.0, 2000.0)
        self.target_only_spin.setSingleStep(25.0)
        self.target_only_spin.setDecimals(0)
        self.target_only_spin.setSuffix(" ly")
        self.target_only_spin.setSpecialValueText("Off - always plot")
        self.target_only_spin.setValue(automation.target_only_above_ly)
        self.target_only_spin.valueChanged.connect(self._on_automation_changed)
        form.addRow("Target instead of plotting above", self.target_only_spin)
        layout.addLayout(form)

        buttons = QHBoxLayout()
        self.pick_target_button = QPushButton("Pick the target button")
        self.pick_target_button.setToolTip(
            "Open the galaxy map with a system selected, then click here and click on "
            "the button that sets it as the target."
        )
        self.pick_target_button.clicked.connect(self._on_pick_target_button)
        self.clear_target_button = QPushButton("Forget it")
        self.clear_target_button.clicked.connect(self._on_clear_target_button)
        buttons.addWidget(self.pick_target_button)
        buttons.addWidget(self.clear_target_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.target_point_label = QLabel("-")
        self.target_point_label.setProperty("role", "hint")
        self.target_point_label.setWordWrap(True)
        layout.addWidget(self.target_point_label)
        self._refresh_target_point_label()
        return box

    # ================================================================= VOICE ==
    def _build_voice_tab(self) -> QWidget:
        voice = self.settings.voice
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        self._voice_loading = True

        # -- the voice itself --
        speech = QGroupBox("SPEECH")
        speech_layout = QVBoxLayout(speech)

        self.voice_enabled_check = QCheckBox("Speak announcements")
        self.voice_enabled_check.setChecked(voice.enabled)
        self.voice_enabled_check.toggled.connect(self._on_voice_changed)
        speech_layout.addWidget(self.voice_enabled_check)

        # Packed into a grid rather than a form: the list of lines underneath is what
        # this tab is really for, and it needs the room.
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        grid.setColumnStretch(5, 1)

        self.voice_combo = QComboBox()
        self.voice_combo.addItem("Automatic - the best English voice installed", "")
        for info in voice_engine.available_voices():
            self.voice_combo.addItem(info.label, info.key)
        index = self.voice_combo.findData(voice.voice)
        self.voice_combo.setCurrentIndex(index if index >= 0 else 0)
        self.voice_combo.currentIndexChanged.connect(self._on_voice_changed)
        self.voice_test_button = QPushButton("Test")
        self.voice_test_button.clicked.connect(self._on_test_voice)
        grid.addWidget(QLabel("Voice"), 0, 0)
        grid.addWidget(self.voice_combo, 0, 1, 1, 4)
        grid.addWidget(self.voice_test_button, 0, 5)

        self.voice_rate_spin = QDoubleSpinBox()
        self.voice_rate_spin.setRange(-1.0, 1.0)
        self.voice_rate_spin.setSingleStep(0.1)
        self.voice_rate_spin.setValue(voice.rate)
        self.voice_rate_spin.setToolTip("-1 is as slow as the voice goes, +1 as fast.")
        self.voice_rate_spin.valueChanged.connect(self._on_voice_changed)

        self.voice_pitch_spin = QDoubleSpinBox()
        self.voice_pitch_spin.setRange(-1.0, 1.0)
        self.voice_pitch_spin.setSingleStep(0.1)
        self.voice_pitch_spin.setValue(voice.pitch)
        self.voice_pitch_spin.valueChanged.connect(self._on_voice_changed)

        self.voice_volume_spin = QDoubleSpinBox()
        self.voice_volume_spin.setRange(0.0, 1.0)
        self.voice_volume_spin.setSingleStep(0.05)
        self.voice_volume_spin.setValue(voice.volume)
        self.voice_volume_spin.valueChanged.connect(self._on_voice_changed)

        grid.addWidget(QLabel("Speed"), 1, 0)
        grid.addWidget(self.voice_rate_spin, 1, 1)
        grid.addWidget(QLabel("Pitch"), 1, 2)
        grid.addWidget(self.voice_pitch_spin, 1, 3)
        grid.addWidget(QLabel("Volume"), 1, 4)
        grid.addWidget(self.voice_volume_spin, 1, 5)

        self.voice_name_edit = QLineEdit(voice.commander_name)
        self.voice_name_edit.setPlaceholderText("The name in the journal")
        self.voice_name_edit.setToolTip(
            "What it should call you. Worth setting if your CMDR name is spelled one "
            "way and pronounced another - the journal shouts it and tacks the platform "
            "number on the end."
        )
        self.voice_name_edit.editingFinished.connect(self._on_voice_changed)

        # The two fuel thresholds decide whether those warnings fire at all, so they
        # sit with the voice rather than buried among the wording.
        self.voice_fuel_low_spin = QDoubleSpinBox()
        self.voice_fuel_low_spin.setRange(0.0, 100.0)
        self.voice_fuel_low_spin.setSuffix(" %")
        self.voice_fuel_low_spin.setValue(voice.fuel_low_percent)
        self.voice_fuel_low_spin.valueChanged.connect(self._on_voice_changed)

        self.voice_fuel_critical_spin = QDoubleSpinBox()
        self.voice_fuel_critical_spin.setRange(0.0, 100.0)
        self.voice_fuel_critical_spin.setSuffix(" %")
        self.voice_fuel_critical_spin.setValue(voice.fuel_critical_percent)
        self.voice_fuel_critical_spin.valueChanged.connect(self._on_voice_changed)

        grid.addWidget(QLabel("Call me"), 2, 0)
        grid.addWidget(self.voice_name_edit, 2, 1)
        grid.addWidget(QLabel("Fuel warning"), 2, 2)
        grid.addWidget(self.voice_fuel_low_spin, 2, 3)
        grid.addWidget(QLabel("Fuel critical"), 2, 4)
        grid.addWidget(self.voice_fuel_critical_spin, 2, 5)
        speech_layout.addLayout(grid)

        self.voice_hint = QLabel("")
        self.voice_hint.setProperty("role", "hint")
        self.voice_hint.setWordWrap(True)
        if not voice_engine.speech_available():
            self.voice_hint.setText(
                "No speech support in this PySide6 install. Install PySide6-Addons to "
                "turn the voice on."
            )
        elif not voice_engine.available_voices():
            self.voice_hint.setText(
                "Windows has no speech voices installed. Add one under Settings, Time "
                "and language, Speech."
            )
        else:
            self.voice_hint.setText(
                "Every voice Windows has installed, best first: the natural ones at the "
                "top, then the plain ones, then the old 'Desktop' voices at the bottom, "
                "and English ahead of the rest in each group. The announcements are "
                "written in English, and a voice for another language reads the numbers "
                "in that language - '447 light years' comes out as "
                "'quattrocentoquarantasette'. More voices come from Settings, Time and "
                "language, Speech."
            )
        speech_layout.addWidget(self.voice_hint)
        layout.addWidget(speech)

        # -- every line, editable and switchable --
        announcements = QGroupBox("ANNOUNCEMENTS")
        ann_layout = QVBoxLayout(announcements)
        ann_hint = QLabel(
            "Untick anything you would rather not hear. The wording is yours to change: "
            "words in braces are filled in from the game, and one that has nothing to "
            "say is simply left out of the sentence."
        )
        ann_hint.setProperty("role", "hint")
        ann_hint.setWordWrap(True)
        ann_layout.addWidget(ann_hint)

        self.voice_rows = {}
        container = QWidget()
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        for group, items in voice_messages.grouped():
            box = QGroupBox(group)
            grid = QGridLayout(box)
            grid.setColumnStretch(1, 1)
            for row, announcement in enumerate(items):
                check = QCheckBox(announcement.label)
                check.setMinimumWidth(240)
                check.toggled.connect(self._on_voice_message_changed)

                edit = QLineEdit()
                edit.setFont(style.font(12))
                placeholders = ", ".join(f"{{{f}}}" for f in announcement.placeholders)
                tip = f"Placeholders: {placeholders}"
                if announcement.hint:
                    tip = f"{announcement.hint}\n\n{tip}"
                edit.setToolTip(tip)
                edit.editingFinished.connect(self._on_voice_message_changed)

                say = QPushButton("Say")
                say.setMaximumWidth(64)
                say.clicked.connect(
                    lambda _checked=False, key=announcement.key: self._on_say_message(key)
                )

                grid.addWidget(check, row, 0)
                grid.addWidget(edit, row, 1)
                grid.addWidget(say, row, 2)
                self.voice_rows[announcement.key] = (announcement, check, edit)
            container_layout.addWidget(box)
        container_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(container)
        # Low enough that the whole tab still fits the default window; the list grows
        # into whatever space there is beyond that.
        scroll.setMinimumHeight(200)
        ann_layout.addWidget(scroll, 1)

        reset_row = QHBoxLayout()
        reset_row.addStretch(1)
        self.voice_reset_button = QPushButton("Reset all wording")
        self.voice_reset_button.clicked.connect(self._on_reset_voice_messages)
        reset_row.addWidget(self.voice_reset_button)
        ann_layout.addLayout(reset_row)

        layout.addWidget(announcements, 1)
        self._load_voice_rows()
        self._voice_loading = False
        return page

    def _load_voice_rows(self) -> None:
        """Fill the announcement rows from settings, defaults included."""
        self._voice_loading = True
        for announcement, check, edit in self.voice_rows.values():
            enabled, text = self.settings.voice.message(announcement)
            check.setChecked(enabled)
            edit.setText(text)
        self._voice_loading = False

    def _on_voice_changed(self, *_args) -> None:
        if self._voice_loading:
            return
        voice = self.settings.voice
        voice.enabled = self.voice_enabled_check.isChecked()
        voice.voice = self.voice_combo.currentData() or ""
        voice.rate = self.voice_rate_spin.value()
        voice.pitch = self.voice_pitch_spin.value()
        voice.volume = self.voice_volume_spin.value()
        voice.commander_name = self.voice_name_edit.text().strip()
        voice.fuel_low_percent = self.voice_fuel_low_spin.value()
        voice.fuel_critical_percent = self.voice_fuel_critical_spin.value()
        self.settings.save()
        self.controller.voice.reload()

    def _on_voice_message_changed(self, *_args) -> None:
        if self._voice_loading:
            return
        for announcement, check, edit in self.voice_rows.values():
            self.settings.voice.set_message(
                announcement, check.isChecked(), edit.text()
            )
        self.settings.save()

    def _on_say_message(self, key: str) -> None:
        """Preview one line, using whatever is currently typed in its box."""
        self._on_voice_message_changed()
        if not self.controller.voice.preview(key):
            self._on_status("Nothing to say - no speech voice is available.")

    def _on_test_voice(self) -> None:
        self._on_voice_changed()
        if not self.controller.voice.preview("session.greeting"):
            self._on_status("No speech voice is available on this machine.")

    def _on_reset_voice_messages(self) -> None:
        self.settings.voice.reset_messages()
        self.settings.save()
        self._load_voice_rows()
        self._on_status("Announcement wording reset to the defaults.")

    # ================================================================= ABOUT ==
    def _build_about_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(10)

        title = QLabel(__app_name__.upper())
        title.setProperty("role", "title")
        layout.addWidget(title)

        subtitle = QLabel(f"Route assistant for Elite Dangerous - version {__version__}")
        subtitle.setProperty("role", "hint")
        layout.addWidget(subtitle)

        layout.addSpacing(18)
        by = QLabel("BUILT BY")
        by.setFont(style.font(9.5, tracking=26))
        by.setProperty("role", "hint")
        layout.addWidget(by)

        credit = QLabel(__author__)
        credit.setProperty("role", "credit")
        credit.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(credit)
        layout.addSpacing(6)

        thanks = QLabel(
            "Routes are plotted by the galaxy plotter at spansh.co.uk. Ship reference "
            "figures follow the community-maintained coriolis-data definitions.\n\n"
            "Wayfarer only reads the journal files the game writes and sends keystrokes "
            "you have configured. It never reads or writes game memory."
        )
        thanks.setProperty("role", "hint")
        thanks.setWordWrap(True)
        layout.addWidget(thanks)

        layout.addSpacing(6)
        licence = QLabel(
            f"Free software under the {__licence__}, and offered with no warranty. "
            "You are free to study it, change it and pass it on, so long as whoever "
            "you pass it to gets these same freedoms. See the LICENSE file."
        )
        licence.setProperty("role", "hint")
        licence.setWordWrap(True)
        layout.addWidget(licence)

        layout.addSpacing(12)
        layout.addWidget(self._build_game_files_box())

        layout.addStretch(1)
        return page

    def _build_game_files_box(self) -> QWidget:
        """Where the game's files were found, and a way out when they were not.

        Wayfarer asks Windows for the Saved Games folder, which is right on virtually
        every machine. When it is not - the folder moved, or the journals were copied
        off another PC - nothing else in the tool can work, and the failure is silent
        from the outside: no ship, no route, no explanation. So the path is shown, it
        says plainly whether anything was found there, and it can be changed.
        """
        from .. import paths as app_paths

        box = QGroupBox("GAME FILES")
        layout = QVBoxLayout(box)

        self.journal_dir_label = QLabel("")
        self.journal_dir_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.journal_dir_label.setWordWrap(True)
        layout.addWidget(self.journal_dir_label)

        self.journal_status_label = QLabel("")
        self.journal_status_label.setWordWrap(True)
        layout.addWidget(self.journal_status_label)

        buttons = QHBoxLayout()
        choose = QPushButton("Choose folder...")
        choose.setToolTip(
            "Pick the folder holding Journal.*.log, Status.json and NavRoute.json."
        )
        choose.clicked.connect(self._on_choose_journal_dir)
        self.detect_journal_button = QPushButton("Detect it again")
        self.detect_journal_button.clicked.connect(self._on_detect_journal_dir)
        buttons.addWidget(choose)
        buttons.addWidget(self.detect_journal_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        settings_label = QLabel(f"Settings: {app_paths.config_file()}")
        settings_label.setProperty("role", "hint")
        settings_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        settings_label.setWordWrap(True)
        layout.addWidget(settings_label)

        self._refresh_journal_box()
        return box

    # ================================================================ EVENTS ==
    def current_options(self) -> spansh.PlotOptions:
        return spansh.PlotOptions(
            algorithm=self.algorithm_combo.currentData() or "optimistic",
            use_supercharge=self.supercharge_check.isChecked(),
            use_injections=self.injections_check.isChecked(),
            use_injections_when_required=self.injections_required_check.isChecked(),
            exclude_secondary=self.exclude_secondary_check.isChecked(),
            is_supercharged=self.supercharged_check.isChecked(),
            cargo=self.cargo_spin.value(),
            compensate_boost=self.compensate_boost_check.isChecked(),
        )

    def _persist_plot_defaults(self) -> None:
        plot = self.settings.plot
        options = self.current_options()
        plot.algorithm = options.algorithm
        plot.use_supercharge = options.use_supercharge
        plot.compensate_boost = options.compensate_boost
        plot.use_injections = options.use_injections
        plot.use_injections_when_required = options.use_injections_when_required
        plot.exclude_secondary = options.exclude_secondary
        plot.cargo = options.cargo
        self.settings.save()

    def _on_use_current_toggled(self, checked: bool) -> None:
        self.source_edit.setEnabled(not checked)
        if checked:
            self.source_edit.setText(self.controller.watcher.state.system)

    def _on_plot_clicked(self) -> None:
        source = (
            self.controller.watcher.state.system
            if self.use_current_check.isChecked()
            else self.source_edit.text().strip()
        )
        destination = self.destination_edit.text().strip()

        if not source:
            self._on_status("No starting system: the game has not reported one yet.")
            return
        if not destination:
            self._on_status("Enter a destination first.")
            return

        self._persist_plot_defaults()
        self._on_status(f"Plotting {source} to {destination}...")
        self.controller.plot(source, destination, self.current_options())

    def _on_replot_clicked(self) -> None:
        state = self.controller.watcher.state
        route = self.controller.routes
        destination = self.destination_edit.text().strip()
        if not destination and route.result:
            destination = route.result.destination
            self.destination_edit.setText(destination)
        if not state.system:
            self._on_status("The game has not reported a current system yet.")
            return
        if not destination:
            self._on_status("Enter a destination first.")
            return
        self._persist_plot_defaults()
        self.controller.plot(state.system, destination, self.current_options())

    def _on_route_row_activated(self, item: QTableWidgetItem) -> None:
        row = item.row()
        jumps = self.controller.routes.jumps
        if 0 <= row < len(jumps):
            from ..automation import clipboard

            if clipboard.copy(jumps[row].name):
                self._on_status(f"Copied '{jumps[row].name}'.")

    def _update_completions(self) -> None:
        text = self.destination_edit.text().strip()
        if len(text) < 2:
            return
        names = spansh.search_systems(text)
        if names:
            self._completer_model.setStringList(names)

    def _on_overlay_changed(self, *_args) -> None:
        overlay = self.settings.overlay
        overlay.locked = self.overlay_locked_check.isChecked()
        overlay.compact = self.overlay_compact_check.isChecked()
        overlay.scale = self.overlay_scale_spin.value()
        overlay.opacity = self.overlay_opacity_spin.value()
        overlay.show_upcoming = self.overlay_upcoming_spin.value()
        self.controller.apply_overlay_settings()

    def _on_theme_changed(self, *_args) -> None:
        theme_settings = self.settings.theme
        theme_settings.follow_game = self.theme_follow_check.isChecked()
        theme_settings.preset = self.theme_preset_combo.currentText()
        custom = self.theme_custom_edit.text().strip()
        if custom:
            theme_settings.custom_hex = custom
        self.settings.save()
        self.controller.reload_theme()

    def _on_automation_changed(self, *_args) -> None:
        automation = self.settings.automation
        automation.auto_copy = self.auto_copy_check.isChecked()
        automation.auto_plot = self.auto_plot_check.isChecked()
        automation.auto_plot_delay = self.auto_delay_spin.value()
        automation.auto_plot_countdown = self.auto_countdown_spin.value()
        automation.require_game_focus = self.require_focus_check.isChecked()
        automation.galaxy_map_key = self.galaxy_key_edit.text().strip()
        automation.target_only_above_ly = self.target_only_spin.value()
        self.settings.save()
        self._refresh_bindings_label()

    # ---- the picked target button --------------------------------------------
    def _on_pick_target_button(self) -> None:
        automation = self.settings.automation
        picker = PointPicker(
            self._palette,
            "CLICK THE BUTTON THAT SETS THE TARGET",
            "The galaxy map is still there underneath. Click the button that targets "
            "the selected system - nothing is sent to the game, only the position is "
            "written down.",
            self,
        )

        def store(x: float, y: float) -> None:
            automation.set_target_x = x
            automation.set_target_y = y
            self.settings.save()
            self._refresh_target_point_label()
            self._on_status("Target button position saved.")

        picker.picked.connect(store)
        picker.cancelled.connect(lambda: self._on_status("Nothing picked."))
        picker.start()

    def _on_clear_target_button(self) -> None:
        automation = self.settings.automation
        automation.set_target_x = -1.0
        automation.set_target_y = -1.0
        self.settings.save()
        self._refresh_target_point_label()
        self._on_status("Target button position forgotten.")

    # ============================================================ GAME FILES ==
    def _on_choose_journal_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Where does Elite Dangerous write its journal?",
            str(self.settings.resolved_journal_dir()),
        )
        if not chosen:
            return
        found = watcher_module.count_journals(chosen)
        if not found:
            # Worth stopping over: a folder with no journals in it will look exactly
            # like a working setup until the commander wonders why nothing updates.
            keep = QMessageBox.question(
                self,
                "No journals there",
                f"{chosen}\n\nholds no Journal.*.log files. Elite Dangerous normally "
                "writes them to a folder called 'Elite Dangerous' inside "
                "'Frontier Developments'.\n\nUse this folder anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if keep != QMessageBox.StandardButton.Yes:
                return
        self.controller.set_journal_dir(chosen)
        self._refresh_journal_box()
        self._on_status(f"Now reading the journal from {chosen}")

    def _on_detect_journal_dir(self) -> None:
        self.controller.set_journal_dir("")
        self._refresh_journal_box()
        self._on_status("Back to the folder Windows reports for saved games.")

    def _refresh_journal_box(self) -> None:
        journal_dir = self.settings.resolved_journal_dir()
        overridden = bool(self.settings.journal_dir)
        self.journal_dir_label.setText(f"Journal: {journal_dir}")
        self.detect_journal_button.setEnabled(overridden)

        found = watcher_module.count_journals(journal_dir)
        if found:
            self.journal_status_label.setProperty("role", "hint")
            plural = "" if found == 1 else "s"
            picked = "chosen by you" if overridden else "detected automatically"
            self.journal_status_label.setText(
                f"{found} journal file{plural} here - {picked}."
            )
        else:
            self.journal_status_label.setProperty("role", "error")
            self.journal_status_label.setText(
                "No journal files here, so Wayfarer cannot see your ship or your "
                "jumps. If the game is installed somewhere unusual, or its saved "
                "games folder has been moved, choose the right folder below."
            )
        # A property the stylesheet selects on only takes effect once the widget is
        # asked to restyle itself.
        self.journal_status_label.style().unpolish(self.journal_status_label)
        self.journal_status_label.style().polish(self.journal_status_label)

    def _refresh_target_point_label(self) -> None:
        point = self.settings.automation.set_target_point
        if point is None:
            self.target_point_label.setText(
                "No target button picked yet - long jumps will not be automated."
            )
            self.target_point_label.setStyleSheet(f"color: {self._palette.caution};")
            self.clear_target_button.setEnabled(False)
            return
        screen = QGuiApplication.primaryScreen()
        area = screen.virtualGeometry() if screen else None
        where = ""
        if area is not None and area.width() and area.height():
            where = (f"  (about {area.x() + point[0] * area.width():.0f}, "
                     f"{area.y() + point[1] * area.height():.0f} on this desktop)")
        self.target_point_label.setText(
            f"Picked at {point[0] * 100:.1f}% across, {point[1] * 100:.1f}% down{where}"
        )
        self.target_point_label.setStyleSheet(f"color: {self._palette.ok};")
        self.clear_target_button.setEnabled(True)

    # ---- the two sequences ---------------------------------------------------
    def _editing_target_sequence(self) -> bool:
        return bool(self.sequence_which_combo.currentData())

    def _show_sequence(self) -> None:
        self.sequence_edit.setPlainText(
            json.dumps(autoplot.load_sequence(self._editing_target_sequence()), indent=2)
        )

    def _on_sequence_which(self, *_args) -> None:
        if self.sequence_edit.isVisible():
            self._show_sequence()

    def _on_toggle_sequence_editor(self, shown: bool) -> None:
        if shown:
            self._show_sequence()
        self.sequence_edit.setVisible(shown)
        self.save_sequence_button.setVisible(shown)

    def _on_save_sequence(self) -> None:
        try:
            parsed = json.loads(self.sequence_edit.toPlainText())
        except ValueError as exc:
            self._on_status(f"Sequence is not valid JSON: {exc}")
            return
        if not isinstance(parsed, list):
            self._on_status("The sequence must be a JSON list of steps.")
            return
        autoplot.save_sequence(parsed, self._editing_target_sequence())
        self._on_status("Sequence saved.")

    def _on_reset_sequence(self) -> None:
        target = self._editing_target_sequence()
        autoplot.save_sequence(autoplot.default_sequence(target), target)
        if self.sequence_edit.isVisible():
            self._show_sequence()
        self._on_status("Sequence reset to the default.")

    def _on_test_sequence(self) -> None:
        progress = self.controller.routes.progress()
        following = progress.next_jump
        target = following.name if following else "Sol"
        # Test whichever sequence is on show, so the one being edited is the one tried,
        # whatever the next jump on the route happens to be.
        distance = (
            self.settings.automation.target_only_above_ly + 1
            if self._editing_target_sequence() else 0.0
        )
        self._on_status(f"Testing the sequence with '{target}' - focus the game now.")
        self.controller.arm_autoplot(target, distance)

    def _on_status(self, message: str) -> None:
        self.statusBar().showMessage(message, 12000)

    # =============================================================== REFRESH ==
    def refresh(self) -> None:
        self._refresh_source()
        self._refresh_ship()
        self._refresh_route()
        self._refresh_bindings_label()
        self._refresh_theme_label()
        self._refresh_target_point_label()
        self._refresh_journal_box()

    def _refresh_source(self) -> None:
        if self.use_current_check.isChecked():
            self.source_edit.setEnabled(False)
            self.source_edit.setText(self.controller.watcher.state.system)

    def _refresh_ship(self) -> None:
        params = self.controller.watcher.state.ship.parameters
        labels = self.ship_labels

        if not params.valid:
            for label in labels.values():
                label.setText("-")
            labels["ship"].setText("No ship detected yet")
            self.ship_warning.setText(
                "Start Elite Dangerous and board a ship. The game writes a Loadout entry "
                "on login and on every outfitting change, and Wayfarer reads it from there."
            )
            return

        name = self.controller.watcher.state.ship.display_name
        labels["ship"].setText(f"{pretty_ship_type(params.ship_type)}  -  {name}")
        labels["fsd"].setText(
            f"{params.fsd_symbol}{'  (SCO)' if params.is_sco else ''}"
            f"  -  x{params.neutron_boost:g} neutron boost"
        )
        labels["optimal_mass"].setText(f"{params.optimal_mass:,.1f} t")
        labels["max_fuel"].setText(f"{params.max_fuel_per_jump:.2f} t")
        labels["constants"].setText(f"{params.fuel_multiplier:g}  /  {params.fuel_power:g}")
        labels["mass"].setText(f"{params.unladen_mass:,.1f} t")
        labels["tank"].setText(
            f"{params.tank_size:,.0f} t total, {params.core_tank_size:,.0f} t core, "
            f"{params.reserve_size:.2f} t reserve"
        )
        labels["boost"].setText(
            f"+{params.range_boost:.2f} ly" if params.range_boost else "none"
        )
        labels["range"].setText(
            f"{params.max_jump_range():.2f} ly laden-empty, "
            f"{params.jump_range():.2f} ly at full tank"
        )

        agrees, delta = params.range_check()
        if agrees:
            labels["check"].setText(
                f"matches the game's own figure ({params.journal_max_range:.2f} ly)"
            )
            labels["check"].setStyleSheet(f"color: {self._palette.ok};")
        else:
            labels["check"].setText(
                f"differs from the game by {delta:+.2f} ly "
                f"(game says {params.journal_max_range:.2f} ly)"
            )
            labels["check"].setStyleSheet(f"color: {self._palette.danger};")

        state = self.controller.watcher.state
        afmu = (
            f"{params.afmu_count} AFMU aboard" if params.afmu_count == 1
            else f"{params.afmu_count} AFMUs aboard" if params.afmu_count
            else "no AFMU aboard"
        )
        wear = state.fsd_wear
        basis = (
            f"measured at {wear.percent:.2f}% each from {wear.boosts} past boosts"
            if wear.measured
            else f"assumed {wear.percent:.2f}% each for a drive this size"
        )
        boosts = (
            f", estimated from {state.boosts_since_reading} neutron "
            f"boost{'s' if state.boosts_since_reading != 1 else ''} since the last "
            f"reading, {basis}"
            if state.fsd_health_estimated else ""
        )
        labels["fsd_health"].setText(f"{state.fsd_health_label} - {afmu}{boosts}")
        advice = state.fsd_advice()
        labels["fsd_health"].setStyleSheet(
            f"color: {self._palette.danger};" if state.fsd_urgent
            else f"color: {self._palette.caution};" if advice
            else f"color: {self._palette.ok};"
        )

        if advice:
            self.ship_warning.setText(advice)
        elif params.estimated:
            self.ship_warning.setText(
                "This drive is not in the built-in reference table, so its optimal mass "
                "was reconstructed from the maximum jump range the game reports. Routes "
                "will still be correct as long as the cross-check above agrees."
            )
        elif not agrees:
            self.ship_warning.setText(
                "The computed range disagrees with the game's. Something in this build is "
                "not modelled and plotted routes may assume jumps the ship cannot make."
            )
        else:
            self.ship_warning.setText("")

    def _refresh_route(self) -> None:
        route = self.controller.routes
        progress = route.progress(6)
        jumps = route.jumps

        busy = self.controller.is_plotting
        self.plot_button.setEnabled(not busy)
        self.replot_button.setEnabled(not busy and bool(jumps))
        self.copy_button.setEnabled(bool(progress.next_jump))
        self.clear_button.setEnabled(bool(jumps))

        if not jumps:
            self.route_summary.setText("No route plotted.")
            self.route_table.setRowCount(0)
            return

        result = route.result
        summary = (
            f"{result.source} to {result.destination}  -  {len(jumps) - 1} jumps, "
            f"{result.total_distance:,.0f} ly  -  {progress.jumps_remaining} left"
        )
        if result.truncated:
            summary += "   [incomplete: spansh stopped short of the destination]"
        if progress.off_route:
            summary += f"   [off route at {progress.off_route_system}]"
        self.route_summary.setText(summary)

        if self.route_table.rowCount() != len(jumps):
            self._populate_route_table(jumps)
        self._highlight_current_row(progress.current_index)

    def _populate_route_table(self, jumps) -> None:
        self.route_table.setRowCount(len(jumps))
        for row, jump in enumerate(jumps):
            notes = []
            if jump.has_neutron:
                notes.append("neutron")
            if jump.must_refuel:
                notes.append("scoop")
            elif not jump.is_scoopable:
                notes.append("no scoop")
            if jump.must_inject:
                notes.append(f"inject x{jump.must_inject}")

            values = [
                str(row),
                jump.name,
                f"{jump.distance:.2f}" if jump.distance else "-",
                f"{jump.distance_to_destination:,.0f}",
                f"{jump.fuel_in_tank:.1f}",
                ", ".join(notes),
            ]
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                if column in (0, 2, 3, 4):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.route_table.setItem(row, column, item)

    def _highlight_current_row(self, index: int) -> None:
        done = QColor(self._palette.faint)
        pending = QColor(self._palette.dim)
        current = QColor(self._palette.bright)

        for row in range(self.route_table.rowCount()):
            if row < index:
                tone = done
            elif row == index:
                tone = current
            else:
                tone = pending
            for column in range(self.route_table.columnCount()):
                item = self.route_table.item(row, column)
                if item is not None:
                    item.setForeground(tone)

        if 0 <= index < self.route_table.rowCount():
            self.route_table.scrollToItem(
                self.route_table.item(index, 1),
                QAbstractItemView.ScrollHint.PositionAtCenter,
            )

    def _refresh_bindings_label(self) -> None:
        manual = self.settings.automation.galaxy_map_key
        readiness = autoplot.check_readiness(manual_key=manual)

        if readiness.ready:
            if manual:
                text = f"Galaxy map: using the key you set ({keycodes.describe(manual)})."
            else:
                loaded = bindings_module.load()
                binding = loaded.get("GalaxyMapOpen")
                source = loaded.source.name if loaded.source else "your bindings"
                text = f"Galaxy map: {binding.label} (from {source})."
            self.bindings_label.setProperty("role", "hint")
        else:
            text = readiness.reason
            if readiness.detail:
                text += "  " + readiness.detail
            self.bindings_label.setProperty("role", "error")

        self.bindings_label.setText(text)
        self.bindings_label.style().unpolish(self.bindings_label)
        self.bindings_label.style().polish(self.bindings_label)

    def _refresh_theme_label(self) -> None:
        detected = theme.read_game_hud_colour()
        if detected:
            self.theme_detected_label.setText(f"{detected} from your GUI colour matrix")
        else:
            self.theme_detected_label.setText(
                "no custom HUD matrix found - using the preset below"
            )
        self.theme_preset_combo.setEnabled(not self.theme_follow_check.isChecked() or not detected)

    # ---- window --------------------------------------------------------------
    def closeEvent(self, event) -> None:
        """Closing the window quits Wayfarer, overlay included.

        Hiding to the tray instead left the overlay sitting over the game with no
        obvious way to get rid of it. Use the tray menu to keep Wayfarer running
        without the window; the X means what it says.
        """
        event.accept()
        self.controller.qt_app.quit()
