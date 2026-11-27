"""User account and opt-in desktop activity dashboard."""

from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from PySide6.QtCore import QDate, QSettings, Qt, QThreadPool, QTime, QTimer, QTimeZone
from PySide6.QtGui import QCloseEvent, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QStyle,
    QSystemTrayIcon,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from companion.activity.tracker import (
    ActivitySnapshot,
    ActivityTracker,
    ActivityUnavailable,
    WindowsLastInputReader,
)
from companion.character.overlay import CharacterOverlay
from companion.character.profile import CharacterImageError, inspect_image
from companion.config import load_config
from companion.dashboard.theme import stylesheet
from companion.database.cloud import CloudService, Snapshot
from companion.scheduler.models import Priority, Recurrence, ReminderDraft, SchedulingMode
from companion.sync.worker import CloudJob
from companion.system.lifecycle import WindowsLifecycleMonitor
from companion.system.private_store import PrivateStore
from companion.system.startup import disable_startup, enable_startup, startup_enabled


def label(text: str, role: str = "", wrap: bool = True) -> QLabel:
    result = QLabel(text)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setWordWrap(wrap)
    result.setObjectName(role)
    return result


def card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(24, 22, 24, 22)
    layout.setSpacing(12)
    return frame, layout


class Dashboard(QMainWindow):
    def __init__(self, service: CloudService | None = None):
        super().__init__()
        config = load_config()
        self.service = service or CloudService(config, PrivateStore(config.url))
        self.snapshot: Snapshot | None = None
        self.busy = False
        self.stale = False
        self.pending_refresh = False
        self.dark = False
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.jobs: set[CloudJob] = set()
        self.lifecycle_monitor: WindowsLifecycleMonitor | None = None
        self._closing = False
        self._suspended: set[str] = set()
        self.tray = None
        self._restore_pending = False
        self._editing_reminder_id: str | None = None
        self._editing_reminder: dict[str, Any] | None = None
        self._delivered_occurrences: set[str] = set()
        self._active_reminder_next: dict[str, int] = {}
        self._shown_reminder: dict[str, Any] | None = None
        self._pending_reminder_actions: list[tuple[str, str]] = []
        self.character_overlay = CharacterOverlay()
        self.character_overlay.action_requested.connect(self._handle_overlay_action)
        self.setWindowTitle("Friend · Your productivity companion")
        self.resize(1180, 820)
        self.setMinimumSize(900, 650)
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.setCentralWidget(root)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(225)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(22, 32, 22, 24)
        side.setSpacing(12)
        side.addWidget(label("f.  friend", "title"))
        side.addWidget(label("A little support.\nA better everyday.", "muted"))
        side.addSpacing(40)
        self.pages = QStackedWidget()
        self.nav: list[QPushButton] = []
        for index, title in enumerate(
            (
                "Overview",
                "Account",
                "How Friend works",
                "My reminders",
                "Add reminder",
                "Character studio",
                "Activity",
            )
        ):
            button = QPushButton(title)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, i=index: self.navigate(i))
            side.addWidget(button)
            self.nav.append(button)
        side.addStretch()
        side.addWidget(label("YOUR DAILY COMPANION", "muted"))
        side.addWidget(label("You control when tracking runs."))
        self.theme_button = QPushButton("Switch to dark theme")
        self.theme_button.clicked.connect(self.toggle_theme)
        side.addWidget(self.theme_button)
        root_layout.addWidget(sidebar)
        root_layout.addWidget(self.pages, 1)

        self._overview()
        self._account()
        self._guide()
        self._reminders()
        self._add_reminder()
        self._character_studio()
        self._activity_page()
        self.activity_tracker: ActivityTracker | None = None
        self.activity_timer = QTimer(self)
        self.activity_timer.timeout.connect(self._activity_tick)
        self.navigate(0)
        self._apply_theme()
        self._update_controls()
        self.statusBar().showMessage(
            "Sign in once, then enable activity tracking when you are ready."
        )
        self.retry = QTimer(self)
        self.retry.setInterval(30_000)
        self.retry.timeout.connect(self._retry)
        self.retry.start()
        self.reminder_timer = QTimer(self)
        self.reminder_timer.setInterval(15_000)
        self.reminder_timer.timeout.connect(self._check_reminders)
        self.reminder_timer.start()

    def _page(self, eyebrow: str, title: str, subtitle: str) -> QVBoxLayout:
        widget = QWidget()
        widget.setObjectName("page")
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(36, 30, 36, 30)
        layout.setSpacing(20)
        layout.addWidget(label(eyebrow, "muted"))
        layout.addWidget(label(title, "title"))
        layout.addWidget(label(subtitle, "muted"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(widget)
        self.pages.addWidget(scroll)
        return layout

    def _overview(self) -> None:
        page = self._page(
            "YOUR PERSONAL SPACE",
            "Make room for a better day.",
            "Small routines, thoughtful reminders, and a companion by your side.",
        )
        hero, content = card()
        self.connection_badge = label("Setup needed", "badge")
        self.connection_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        content.addWidget(self.connection_badge, alignment=Qt.AlignmentFlag.AlignLeft)
        content.addWidget(label("Welcome to Friend", "subtitle"))
        content.addWidget(
            label(
                "Create your account, register this laptop, and choose whether to track activity. "
                "Your records are stored privately in your account.",
                "muted",
            )
        )
        connect = QPushButton("Set up my workspace  →")
        connect.setObjectName("primary")
        connect.clicked.connect(lambda: self.navigate(1))
        content.addWidget(connect, alignment=Qt.AlignmentFlag.AlignLeft)
        page.addWidget(hero)

        metrics = QGridLayout()
        self.overview_metrics = []
        for i, (title, note) in enumerate(
            (
                ("Scheduled today", "Loaded occurrences, UTC"),
                ("Completed", "Loaded occurrences, UTC"),
                ("Active hours", "Uploaded total today, UTC"),
            )
        ):
            box, body = card()
            body.addWidget(label(title, "muted"))
            metric = label("—", "metric")
            self.overview_metrics.append(metric)
            body.addWidget(metric)
            body.addWidget(label(note, "muted"))
            metrics.addWidget(box, 0, i)
        page.addLayout(metrics)
        categories, body = card()
        body.addWidget(label("A place for every part of your life", "subtitle"))
        self.category_text = label(
            "Sign in to initialize your categories: Personal, Office, Study, Health, Fitness, "
            "Projects, Finance, and Other.",
            "muted",
        )
        body.addWidget(self.category_text)
        self.last_sync = label("No cloud data loaded yet.", "muted")
        body.addWidget(self.last_sync)
        page.addWidget(categories)
        page.addStretch()

    def _account(self) -> None:
        page = self._page("YOUR WORKSPACE", "Cloud & account", "Your data belongs to your account.")
        account, body = card()
        body.addWidget(label("Create an account or sign in", "subtitle"))
        self.display_name = QLineEdit()
        self.display_name.setPlaceholderText("Your name (for a new account)")
        self.display_name.setMaxLength(100)
        body.addWidget(self.display_name)
        self.email = QLineEdit()
        self.email.setPlaceholderText("you@example.com")
        self.email.setAccessibleName("Email address")
        self.email.setMaxLength(254)
        self.password = QLineEdit()
        self.password.setPlaceholderText("Password")
        self.password.setAccessibleName("Password")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setMaxLength(1024)
        self.password.returnPressed.connect(self.sign_in)
        body.addWidget(label("Email address", "muted"))
        body.addWidget(self.email)
        body.addWidget(label("Password", "muted"))
        body.addWidget(self.password)
        self.password_view = QCheckBox("Show password")
        self.password_view.setAccessibleName("Show password")
        self.password_view.toggled.connect(self._toggle_password_visibility)
        body.addWidget(self.password_view)
        row = QHBoxLayout()
        self.sign_in_button = QPushButton("Sign in")
        self.sign_in_button.setObjectName("primary")
        self.sign_up_button = QPushButton("Create account")
        self.sign_in_button.clicked.connect(self.sign_in)
        self.sign_up_button.clicked.connect(self.sign_up)
        row.addWidget(self.sign_in_button)
        row.addWidget(self.sign_up_button)
        body.addLayout(row)
        row = QHBoxLayout()
        self.resend_confirmation_button = QPushButton("Resend confirmation email")
        self.resend_confirmation_button.clicked.connect(self.resend_confirmation)
        row.addWidget(self.resend_confirmation_button)
        row.addStretch()
        body.addLayout(row)
        self.account_message = label(
            "Your password is never saved. Windows encrypts your remembered sign-in. "
            "Your name, email and signup date are visible to the service administrator.",
            "muted",
        )
        self.account_message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(self.account_message)
        row = QHBoxLayout()
        self.refresh_button = QPushButton("Refresh cloud data")
        self.sign_out_button = QPushButton("Sign out on this device")
        self.refresh_button.clicked.connect(self.refresh)
        self.sign_out_button.clicked.connect(self.sign_out)
        row.addWidget(self.refresh_button)
        row.addWidget(self.sign_out_button)
        body.addLayout(row)
        page.addWidget(account)
        self.startup_toggle = QCheckBox("Start Friend when I sign in to Windows")
        try:
            self.startup_toggle.setChecked(startup_enabled())
        except OSError:
            pass
        self.startup_toggle.toggled.connect(self._toggle_startup)
        page.addWidget(self.startup_toggle)
        categories, category_body = card()
        category_body.addWidget(label("Manage categories", "subtitle"))
        category_body.addWidget(
            label(
                "Every reminder belongs to one active category. Archiving and renaming are "
                "kept in the "
                "cloud schema so task history remains intact.",
                "muted",
            )
        )
        category_row = QHBoxLayout()
        self.category_name = QLineEdit()
        self.category_name.setPlaceholderText("New category name")
        self.create_category_button = QPushButton("Create category")
        self.create_category_button.clicked.connect(self.create_category)
        category_row.addWidget(self.category_name)
        category_row.addWidget(self.create_category_button)
        category_body.addLayout(category_row)
        self.category_message = label("Sign in before changing categories.", "muted")
        category_body.addWidget(self.category_message)
        page.addWidget(categories)

        config, body = card()
        body.addWidget(label("Service connection", "subtitle"))
        self.config_message = label("", "muted")
        body.addWidget(self.config_message)
        body.addWidget(
            label(
                "Your installation connects to the Friend service configured by its administrator. "
                "You only need your own account below.",
                "muted",
            )
        )
        self.reload_button = QPushButton("Reload configuration")
        self.reload_button.clicked.connect(self.reload_config)
        body.addWidget(self.reload_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.check_service_button = QPushButton("Check service connection")
        self.check_service_button.clicked.connect(self.check_service)
        body.addWidget(self.check_service_button, alignment=Qt.AlignmentFlag.AlignLeft)
        page.addWidget(config)

        page.addStretch()

    def _guide(self) -> None:
        page = self._page(
            "GETTING STARTED", "How Friend works", "One account, one registered laptop."
        )
        for title, detail in (
            (
                "1. Create your account",
                "Enter your name, email and password. Confirm your email, then sign in. "
                "The administrator can see your registration details.",
            ),
            (
                "2. Choose whether to track",
                "Enable tracking on the Activity page. Friend stores only timestamps and "
                "active/idle durations. Pause whenever you want.",
            ),
            (
                "3. Continue your day",
                "Closing this window keeps Friend in the tray. Lock or sleep pauses tracking. "
                "Quit from the tray to stop the application.",
            ),
            (
                "4. Your data syncs automatically",
                "Activity is saved in encrypted temporary files and uploaded to your account. "
                "Failed uploads retry. Only you and trusted service administrators can access it.",
            ),
            (
                "5. Moving to a new laptop",
                "Ask the administrator to release your previous installation. "
                "Sign out on the old laptop first.",
            ),
        ):
            frame, body = card()
            body.addWidget(label(title, "subtitle"))
            body.addWidget(label(detail, "muted"))
            page.addWidget(frame)
        page.addStretch()

    def _reminders(self) -> None:
        page = self._page(
            "YOUR ROUTINES", "My reminders", "Each task keeps its own schedule and history."
        )
        toolbar = QHBoxLayout()
        add = QPushButton("Add reminder  →")
        add.setObjectName("primary")
        add.clicked.connect(self.start_new_reminder)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        toolbar.addWidget(add)
        toolbar.addWidget(refresh)
        toolbar.addStretch()
        page.addLayout(toolbar)
        self.reminder_list = QVBoxLayout()
        page.addLayout(self.reminder_list)
        self.reminder_empty = label(
            "No reminders yet. Add a fixed-time reminder or an active-use interval to get started.",
            "muted",
        )
        page.addWidget(self.reminder_empty)
        page.addStretch()

    def _add_reminder(self) -> None:
        page = self._page(
            "A SMALL PROMISE",
            "Add a reminder",
            "Save a reminder rule. Friend delivers it while the app is running, including from "
            "the tray.",
        )
        form, body = card()
        self.reminder_title = QLineEdit()
        self.reminder_title.setPlaceholderText("Drink water")
        self.reminder_message = QLineEdit()
        self.reminder_message.setPlaceholderText("Hey! It is time to drink some water.")
        self.reminder_category = QComboBox()
        self.reminder_priority = QComboBox()
        self.reminder_priority.addItem("Basic", Priority.BASIC.value)
        self.reminder_priority.addItem("Important", Priority.IMPORTANT.value)
        self.reminder_mode = QComboBox()
        self.reminder_mode.addItem("Fixed time", SchedulingMode.FIXED_TIME.value)
        self.reminder_mode.addItem("Active laptop usage", SchedulingMode.ACTIVE_USE.value)
        self.reminder_time = QTimeEdit()
        self.reminder_time.setDisplayFormat("h:mm AP")
        self.reminder_date = QDateEdit()
        self.reminder_date.setCalendarPopup(True)
        self.reminder_date.setDate(QDate.currentDate())
        self.reminder_interval = QSpinBox()
        self.reminder_interval.setRange(1, 1440)
        self.reminder_interval.setValue(30)
        self.reminder_interval.setSuffix(" minutes")
        self.reminder_recurrence = QComboBox()
        self.reminder_recurrence.addItem("Once", Recurrence.ONCE.value)
        self.reminder_recurrence.addItem("Every day", Recurrence.DAILY.value)
        self.reminder_recurrence.addItem("Every week", Recurrence.WEEKLY.value)
        self.reminder_snooze = QSpinBox()
        self.reminder_snooze.setRange(1, 1440)
        self.reminder_snooze.setValue(10)
        self.reminder_snooze.setSuffix(" minutes")
        self.reminder_enabled = QCheckBox("Enabled")
        self.reminder_enabled.setChecked(True)
        for caption, widget in (
            ("Task name", self.reminder_title),
            ("Message", self.reminder_message),
            ("Category", self.reminder_category),
            ("Priority", self.reminder_priority),
            ("Scheduling mode", self.reminder_mode),
        ):
            body.addWidget(label(caption, "muted"))
            body.addWidget(widget)
        self.fixed_fields = QWidget()
        fixed_layout = QGridLayout(self.fixed_fields)
        fixed_layout.setContentsMargins(0, 0, 0, 0)
        fixed_layout.addWidget(label("Time", "muted"), 0, 0)
        fixed_layout.addWidget(self.reminder_time, 1, 0)
        fixed_layout.addWidget(label("Start date", "muted"), 0, 1)
        fixed_layout.addWidget(self.reminder_date, 1, 1)
        fixed_layout.addWidget(label("Repeat", "muted"), 0, 2)
        fixed_layout.addWidget(self.reminder_recurrence, 1, 2)
        body.addWidget(self.fixed_fields)
        self.active_fields = QWidget()
        active_layout = QHBoxLayout(self.active_fields)
        active_layout.setContentsMargins(0, 0, 0, 0)
        active_layout.addWidget(label("Every", "muted"))
        active_layout.addWidget(self.reminder_interval)
        active_layout.addStretch()
        body.addWidget(self.active_fields)
        self.active_note = label(
            "Active-use reminders count only while tracking is enabled and the laptop is active.",
            "muted",
        )
        body.addWidget(self.active_note)
        body.addWidget(label("Snooze duration", "muted"))
        body.addWidget(self.reminder_snooze)
        body.addWidget(self.reminder_enabled)
        self.save_reminder_button = QPushButton("Save reminder")
        self.save_reminder_button.setObjectName("primary")
        self.save_reminder_button.clicked.connect(self.save_reminder)
        body.addWidget(self.save_reminder_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.reminder_message_status = label("Sign in before saving a reminder.", "muted")
        body.addWidget(self.reminder_message_status)
        self.reminder_mode.currentIndexChanged.connect(self._update_reminder_mode)
        page.addWidget(form)
        page.addStretch()
        self._update_reminder_mode()

    def _update_reminder_mode(self) -> None:
        fixed = self.reminder_mode.currentData() == SchedulingMode.FIXED_TIME.value
        self.fixed_fields.setVisible(fixed)
        self.active_fields.setVisible(not fixed)
        self.active_note.setVisible(not fixed)

    def _character_studio(self) -> None:
        page = self._page(
            "YOUR COMPANION",
            "Character studio",
            "Meet Nobita. Try a reminder and watch him walk, blink, smile, and react.",
        )
        animation, animation_body = card()
        animation_body.addWidget(label("A companion with a little personality", "subtitle"))
        animation_body.addWidget(
            label(
                "Nobita walks in with a message, blinks and waves while waiting, then reacts "
                "to you. Acknowledge gets a smile and happy hop; Snooze gets a disappointed "
                "expression before he turns and walks away.",
                "muted",
            )
        )
        animation_body.addWidget(
            label(
                "Nobita is included in Friend and works offline. His animation uses separate "
                "poses and expressions. Your own saved image can still replace him; a single "
                "photo gets body motion but keeps its original face. Preview lets you try "
                "an image before saving.",
                "muted",
            )
        )
        self.use_default_character = QCheckBox("Use animated Nobita for reminders")
        self.use_default_character.setChecked(True)
        self.use_default_character.toggled.connect(self._character_choice_changed)
        animation_body.addWidget(self.use_default_character)
        self.preview_character_button = QPushButton("Preview animated reminder")
        self.preview_character_button.setObjectName("primary")
        self.preview_character_button.clicked.connect(self.preview_character_reminder)
        animation_body.addWidget(
            self.preview_character_button, alignment=Qt.AlignmentFlag.AlignLeft
        )
        page.addWidget(animation)
        profile, body = card()
        body.addWidget(label("Optional uploaded character", "subtitle"))
        body.addWidget(label("Saved images are backed up privately to your account.", "muted"))
        self.character_name = QLineEdit()
        self.character_name.setPlaceholderText("Milo")
        body.addWidget(label("Name", "muted"))
        body.addWidget(self.character_name)
        row = QHBoxLayout()
        self.character_path = QLineEdit()
        self.character_path.setReadOnly(True)
        self.character_path.setPlaceholderText("No image selected")
        choose = QPushButton("Choose image")
        choose.clicked.connect(self.choose_character)
        row.addWidget(self.character_path)
        row.addWidget(choose)
        body.addWidget(label("Image", "muted"))
        body.addLayout(row)
        self.character_preview = QLabel("PNG, JPG, and WebP · max 8 MB")
        self.character_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.character_preview.setMinimumHeight(220)
        body.addWidget(self.character_preview)
        self.save_character_button = QPushButton("Save character")
        self.save_character_button.setObjectName("primary")
        self.save_character_button.clicked.connect(self.save_character)
        body.addWidget(self.save_character_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.character_message = label("Sign in before saving a character.", "muted")
        body.addWidget(self.character_message)
        page.addWidget(profile)
        page.addStretch()

    def preview_character_reminder(self) -> None:
        if self.character_overlay.isVisible() or self._shown_reminder:
            self.character_message.setText("Finish the current popup before previewing another.")
            return
        self.character_overlay.show_reminder(
            self.character_path.text() or self._character_image_path(),
            "Time for a little stretch",
            "Hey! Let's take a quick break. Try Acknowledge for a happy dance, "
            "or Snooze for a sleepy goodbye.",
        )
        self.character_message.setText("Preview only. Your reminders will not be changed.")

    def _activity_page(self) -> None:
        page = self._page(
            "PRIVATE BY DESIGN",
            "Activity tracking",
            "Measure time spent actively using this laptop without recording what you do.",
        )
        consent, body = card()
        body.addWidget(label("Your choice", "subtitle"))
        self.activity_enabled = QCheckBox("Enable activity tracking on this device")
        self.activity_enabled.setChecked(False)
        self.activity_enabled.toggled.connect(self._toggle_activity)
        body.addWidget(self.activity_enabled)
        body.addWidget(
            label(
                "When enabled, Friend reads one Windows idle counter at a low frequency. It stores "
                "only session start/end times and active/idle durations. No keystrokes, mouse "
                "coordinates, window names, process names, screenshots, clipboard, files, audio, "
                "or camera data are read.",
                "muted",
            )
        )
        self.activity_threshold = QSpinBox()
        self.activity_threshold.setRange(30, 3600)
        self.activity_threshold.setValue(300)
        self.activity_threshold.setSuffix(" seconds before idle")
        body.addWidget(label("Idle threshold", "muted"))
        body.addWidget(self.activity_threshold)
        self.activity_status = label("Tracking is off.", "muted")
        body.addWidget(self.activity_status)
        page.addWidget(consent)
        metrics = QGridLayout()
        self.activity_active = self._activity_metric(metrics, 0, "Active since start/resume")
        self.activity_idle = self._activity_metric(metrics, 1, "Idle since start/resume")
        self.activity_sessions_label = self._activity_metric(
            metrics, 2, "Intervals since start/resume"
        )
        page.addLayout(metrics)
        details, detail_body = card()
        detail_body.addWidget(label("What is accessed", "subtitle"))
        detail_body.addWidget(
            label(
                "Friend calculates elapsed seconds from the Windows GetLastInputInfo timestamp for "
                "the last keyboard or mouse input. Friend does not receive keys or coordinates, "
                "application, or text. The local monotonic timer measures the interval between "
                "samples; large gaps "
                "are treated as "
                "sleep/hibernation and are excluded.",
                "muted",
            )
        )
        page.addWidget(details)
        self.queue_status = label("No activity waiting to upload.", "muted")
        page.addWidget(self.queue_status)
        self.activity_history = label("Sign in to load your daily totals (UTC).", "muted")
        page.addWidget(self.activity_history)
        page.addStretch()

    def _activity_metric(self, layout: QGridLayout, column: int, title: str) -> QLabel:
        frame, body = card()
        body.addWidget(label(title, "muted"))
        value = label("0", "metric")
        body.addWidget(value)
        layout.addWidget(frame, 0, column)
        return value

    @staticmethod
    def _format_duration(seconds: int) -> str:
        minutes = max(0, seconds) // 60
        return f"{minutes // 60}h {minutes % 60:02d}m"

    def _toggle_activity(self, enabled: bool) -> None:
        if not self.snapshot:
            self._set_activity_checkbox(False)
            self.activity_status.setText("Sign in and register this device first.")
            return
        QSettings("FriendCompanion", "Friend").setValue(self._consent_key(), enabled)
        if not enabled:
            self._stop_activity_tracking("Tracking is off. No activity signal is being read.")
            return
        self._start_activity_tracking()

    def start_activity_if_enabled(self) -> None:
        """Restore a previous explicit activity choice on automatic startup."""
        if not self.snapshot:
            return
        enabled = QSettings("FriendCompanion", "Friend").value(
            self._consent_key(), False, type=bool
        )
        if enabled and self.activity_tracker is None and not self._suspended:
            self._set_activity_checkbox(True)
            self._start_activity_tracking()

    def _consent_key(self) -> str:
        return f"tracking/{self.service.config.url}/{self.snapshot.profile['id']}"

    def _start_activity_tracking(self) -> None:
        if self.activity_tracker or not self.snapshot or self._suspended:
            return
        try:
            reader = WindowsLastInputReader()
            self.activity_tracker = ActivityTracker(
                reader,
                idle_threshold_seconds=self.activity_threshold.value(),
            )
            snapshot = self.activity_tracker.start(on_session=self._activity_session)
            self._activity_snapshot(snapshot)
            self.activity_timer.start(self.activity_tracker.poll_seconds * 1000)
            self.activity_threshold.setEnabled(False)
            self.activity_status.setText("Tracking locally. Only durations are retained.")
        except ActivityUnavailable as exc:
            self._set_activity_checkbox(False)
            self.activity_status.setText(str(exc))

    def _stop_activity_tracking(self, message: str, *, uncheck: bool = False) -> None:
        if self.activity_tracker:
            self.activity_tracker.stop()
            self.activity_tracker = None
        self.activity_timer.stop()
        self.activity_threshold.setEnabled(True)
        if uncheck:
            self._set_activity_checkbox(False)
        self.activity_status.setText(message)

    def _set_activity_checkbox(self, checked: bool) -> None:
        self.activity_enabled.blockSignals(True)
        self.activity_enabled.setChecked(checked)
        self.activity_enabled.blockSignals(False)

    def start_system_lifecycle(self) -> None:
        """Start Windows lock, power, and shutdown notifications after the window exists."""
        if self.lifecycle_monitor:
            return
        self.lifecycle_monitor = WindowsLifecycleMonitor(self._handle_system_event)
        self.lifecycle_monitor.start(int(self.winId()))

    def _handle_system_event(self, event: str) -> None:
        if event in {"lock", "sleep", "session_end_query"}:
            self._suspended.add(event)
            self._stop_activity_tracking(
                "Tracking paused until this Windows session is active again."
            )
        elif event in {"unlock", "resume", "shutdown_cancelled"}:
            self._suspended.discard(
                {
                    "unlock": "lock",
                    "resume": "sleep",
                    "shutdown_cancelled": "session_end_query",
                }[event]
            )
            if self.activity_enabled.isChecked() and not self._suspended:
                self._start_activity_tracking()
        elif event == "shutdown":
            self._closing = True
            self._stop_activity_tracking("Windows is shutting down. Activity session closed.")

    def _activity_tick(self) -> None:
        if self.activity_tracker:
            try:
                self._activity_snapshot(self.activity_tracker.tick())
            except (ActivityUnavailable, OSError, ValueError):
                self.activity_timer.stop()
                self.activity_status.setText(
                    "Tracking paused: Windows activity or private storage is unavailable."
                )

    def _activity_snapshot(self, snapshot: ActivitySnapshot) -> None:
        self.activity_active.setText(self._format_duration(snapshot.active_seconds_today))
        self.activity_idle.setText(self._format_duration(snapshot.idle_seconds_today))
        self.activity_sessions_label.setText(str(snapshot.session_count_today))
        self.activity_status.setText(
            f"Currently {'active' if snapshot.active else 'idle'} · "
            f"last input {snapshot.idle_seconds}s ago"
        )
        self._check_active_reminders(snapshot)

    def _character_image_path(self) -> str:
        if self.use_default_character.isChecked():
            return ""
        for character in self.snapshot.characters if self.snapshot else []:
            path = Path(str(character.get("local_image_path", "")))
            if path.is_file():
                return str(path)
        return ""

    def _character_choice_key(self) -> str:
        owner = self.snapshot.profile.get("id", "") if self.snapshot else ""
        scope = sha256(f"{self.service.config.url}/{owner}".encode()).hexdigest()[:24]
        return f"characters/{scope}/use_nobita"

    def _character_choice_changed(self, checked: bool) -> None:
        if checked:
            self.character_path.clear()
            self.character_preview.clear()
        if self.snapshot:
            QSettings("FriendCompanion", "Friend").setValue(self._character_choice_key(), checked)
        self.character_message.setText(
            "Nobita will appear in your next reminder." if checked
            else "Your latest available saved image will appear in reminders."
        )

    def _restore_character_choice(self) -> None:
        checked = QSettings("FriendCompanion", "Friend").value(
            self._character_choice_key(), True, type=bool
        )
        self.use_default_character.blockSignals(True)
        self.use_default_character.setChecked(checked)
        self.use_default_character.blockSignals(False)

    def _show_reminder(self, reminder: dict[str, Any]) -> None:
        if self.character_overlay.isVisible():
            return
        image_path = self._character_image_path()
        if (
            not image_path and not self.use_default_character.isChecked()
            and self.snapshot and self.snapshot.characters
        ):
            self.statusBar().showMessage(
                "Using Nobita because the saved character image is unavailable."
            )
        self._shown_reminder = reminder
        self.character_overlay.show_reminder(
            image_path,
            str(reminder.get("title", "Reminder")),
            str(reminder.get("message", "")),
            important=reminder.get("priority") == Priority.IMPORTANT.value,
        )

    def _check_active_reminders(self, activity: ActivitySnapshot) -> None:
        if not self.snapshot or not activity.active:
            return
        active_rows = [
            row
            for row in self.snapshot.reminders
            if row.get("enabled", True)
            and row.get("scheduling_mode") == SchedulingMode.ACTIVE_USE.value
            and row.get("id")
        ]
        active_ids = {str(row["id"]) for row in active_rows}
        self._active_reminder_next = {
            reminder_id: next_due
            for reminder_id, next_due in self._active_reminder_next.items()
            if reminder_id in active_ids
        }
        if self.character_overlay.isVisible() or self._shown_reminder:
            return
        for row in active_rows:
            reminder_id = str(row["id"])
            interval = max(1, int(row.get("interval_minutes") or 30)) * 60
            next_due = self._active_reminder_next.setdefault(reminder_id, interval)
            if activity.active_seconds_today < next_due:
                continue
            self._active_reminder_next[reminder_id] = activity.active_seconds_today + interval
            self._show_reminder(
                {
                    **row,
                    "id": f"local-active:{reminder_id}:{activity.active_seconds_today}",
                    "template_id": reminder_id,
                    "active_seconds_today": activity.active_seconds_today,
                }
            )
            break

    def _check_reminders(self) -> None:
        if not self.snapshot or self.character_overlay.isVisible() or self._shown_reminder:
            return
        now = datetime.now(UTC)
        for occurrence in self.snapshot.occurrences:
            occurrence_id = str(occurrence.get("id", ""))
            if not occurrence_id or occurrence_id in self._delivered_occurrences:
                continue
            template = occurrence.get("reminder_templates") or {}
            if isinstance(template, list):
                template = template[0] if template else {}
            if (
                not template.get("enabled", True)
                or template.get("scheduling_mode", SchedulingMode.FIXED_TIME.value)
                != SchedulingMode.FIXED_TIME.value
                or occurrence.get("status") not in {"pending", "snoozed"}
            ):
                continue
            due_at = str(occurrence.get("due_at", ""))
            try:
                due = datetime.fromisoformat(due_at.replace("Z", "+00:00"))
                due = due.replace(tzinfo=UTC) if due.tzinfo is None else due.astimezone(UTC)
            except ValueError:
                continue
            if due > now:
                continue
            self._delivered_occurrences.add(occurrence_id)
            self._show_reminder(
                {
                    **occurrence,
                    "title": template.get("title", "Reminder"),
                    "message": template.get("message", ""),
                    "priority": template.get("priority", Priority.BASIC.value),
                }
            )
            break

    def _handle_overlay_action(self, action: str) -> None:
        if action not in {"acknowledge", "snooze"} or not self._shown_reminder:
            return
        reminder = self._shown_reminder
        self._shown_reminder = None
        occurrence_id = str(reminder.get("id", ""))
        if occurrence_id.startswith("local-active:"):
            if action == "snooze":
                template_id = str(reminder.get("template_id", ""))
                snooze = max(1, int(reminder.get("snooze_minutes") or 10)) * 60
                current = int(reminder.get("active_seconds_today") or 0)
                self._active_reminder_next[template_id] = current + snooze
            return
        if occurrence_id:
            status = {"acknowledge": "acknowledged", "snooze": "snoozed"}[action]
            self._pending_reminder_actions.append((occurrence_id, status))
            self._flush_reminder_actions()

    def _flush_reminder_actions(self) -> None:
        if self.busy or not self.snapshot or not self._pending_reminder_actions:
            return
        occurrence_id, status = self._pending_reminder_actions.pop(0)
        self._submit(
            "occurrence_action",
            lambda: self.service.set_occurrence_status(occurrence_id, status),
        )

    def _activity_session(self, session: Any) -> None:
        if not self.snapshot or not self.service.outbox:
            return
        self.service.outbox.put(self.snapshot.profile["id"], session)
        self._update_queue_status()

    def _flush_activity_session(self) -> None:
        if self.snapshot and not self.busy and not self._closing and self.service.outbox:
            if self.service.outbox.count(self.snapshot.profile["id"]):
                self._submit("activity_sync", self.service.sync_activity)

    def _update_queue_status(self) -> None:
        if self.snapshot and self.service.outbox:
            count = self.service.outbox.count(self.snapshot.profile["id"])
            self.queue_status.setText(f"{count} activity records waiting to upload.")

    def choose_character(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose character image", "", "Images (*.png *.jpg *.jpeg *.webp)"
        )
        if not path:
            return
        try:
            image = inspect_image(path)
        except CharacterImageError as exc:
            self.character_message.setText(str(exc))
            return
        self.character_path.setText(str(image.path))
        pixmap = QPixmap(str(image.path))
        self.character_preview.setPixmap(
            pixmap.scaled(
                220,
                220,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        self.character_message.setText(f"Validated {image.format} · {image.width} × {image.height}")

    def save_character(self) -> None:
        if self.busy or not self.snapshot:
            self.character_message.setText("Sign in before saving a character.")
            return
        try:
            image = inspect_image(self.character_path.text())
        except CharacterImageError as exc:
            self.character_message.setText(str(exc))
            return
        name = self.character_name.text().strip() or image.path.stem
        self._submit(
            "create_character",
            lambda: self.service.create_character(name, str(image.path), image.width, image.height),
        )
        self.character_message.setText("Backing up character to your account…")

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _render_reminders(self) -> None:
        if not hasattr(self, "reminder_list"):
            return
        self._clear_layout(self.reminder_list)
        rows = self.snapshot.reminders if self.snapshot else []
        self.reminder_empty.setVisible(not rows)
        for row in rows:
            frame, body = card()
            category = row.get("categories") or {}
            title = row.get("title", "Untitled reminder")
            mode = "Active use" if row.get("scheduling_mode") == "active_use" else "Fixed time"
            body.addWidget(label(f"{title}  ·  {mode}", "subtitle"))
            body.addWidget(
                label(
                    f"{row.get('priority', 'basic').title()}  ·  "
                    f"{category.get('name', 'Uncategorized')}  ·  "
                    f"{'Enabled' if row.get('enabled', True) else 'Disabled'}",
                    "muted",
                )
            )
            body.addWidget(label(row.get("message", ""), "muted"))
            edit = QPushButton("Edit reminder")
            edit.clicked.connect(lambda checked=False, reminder=row: self.edit_reminder(reminder))
            body.addWidget(edit, alignment=Qt.AlignmentFlag.AlignLeft)
            self.reminder_list.addWidget(frame)

    def start_new_reminder(self) -> None:
        self._editing_reminder_id = None
        self._editing_reminder = None
        self.reminder_title.clear()
        self.reminder_message.clear()
        self.reminder_priority.setCurrentIndex(0)
        self.reminder_mode.setCurrentIndex(0)
        self.reminder_time.setTime(QTime(9, 0))
        self.reminder_date.setDate(QDate.currentDate())
        self.reminder_interval.setValue(30)
        self.reminder_recurrence.setCurrentIndex(0)
        self.reminder_snooze.setValue(10)
        self.reminder_enabled.setChecked(True)
        self.save_reminder_button.setText("Save reminder")
        self.reminder_message_status.setText("Sign in before saving a reminder.")
        self.navigate(4)

    def edit_reminder(self, row: dict[str, Any]) -> None:
        self._editing_reminder_id = row.get("id")
        self._editing_reminder = row
        self.reminder_title.setText(str(row.get("title", "")))
        self.reminder_message.setText(str(row.get("message", "")))
        category = row.get("category_id")
        category_index = self.reminder_category.findData(category)
        if category_index >= 0:
            self.reminder_category.setCurrentIndex(category_index)
        self.reminder_priority.setCurrentIndex(
            max(0, self.reminder_priority.findData(row.get("priority", Priority.BASIC.value)))
        )
        mode = row.get("scheduling_mode", SchedulingMode.FIXED_TIME.value)
        mode_index = self.reminder_mode.findData(mode)
        self.reminder_mode.setCurrentIndex(max(0, mode_index))
        self.reminder_interval.setValue(int(row.get("interval_minutes") or 30))
        scheduled_time = str(row.get("scheduled_time") or "")[:8]
        parsed_time = QTime.fromString(scheduled_time, "HH:mm:ss")
        if parsed_time.isValid():
            self.reminder_time.setTime(parsed_time)
        start_date = QDate.fromString(str(row.get("start_date") or ""), "yyyy-MM-dd")
        if start_date.isValid():
            self.reminder_date.setDate(start_date)
        recurrence_index = self.reminder_recurrence.findData(
            row.get("recurrence", Recurrence.ONCE.value)
        )
        self.reminder_recurrence.setCurrentIndex(max(0, recurrence_index))
        self.reminder_snooze.setValue(int(row.get("snooze_minutes") or 10))
        self.reminder_enabled.setChecked(bool(row.get("enabled", True)))
        self.save_reminder_button.setText("Update reminder")
        self.reminder_message_status.setText("Editing this reminder.")
        self.navigate(4)

    def _refresh_category_choices(self) -> None:
        if not hasattr(self, "reminder_category"):
            return
        current = self.reminder_category.currentData()
        self.reminder_category.clear()
        for row in self.snapshot.categories if self.snapshot else []:
            if row.get("id"):
                self.reminder_category.addItem(row["name"], row["id"])
        if current:
            index = self.reminder_category.findData(current)
            if index >= 0:
                self.reminder_category.setCurrentIndex(index)

    def save_reminder(self) -> None:
        if self.busy or not self.snapshot:
            self.reminder_message_status.setText("Sign in before saving a reminder.")
            return
        try:
            mode = SchedulingMode(self.reminder_mode.currentData())
            recurrence = Recurrence(self.reminder_recurrence.currentData())
            start = (
                self.reminder_date.date().toPython() if mode is SchedulingMode.FIXED_TIME else None
            )
            draft = ReminderDraft(
                title=self.reminder_title.text(),
                message=self.reminder_message.text(),
                category_id=self.reminder_category.currentData() or "",
                priority=Priority(self.reminder_priority.currentData()),
                mode=mode,
                interval_minutes=self.reminder_interval.value()
                if mode is SchedulingMode.ACTIVE_USE
                else None,
                scheduled_time=self.reminder_time.time().toPython()
                if mode is SchedulingMode.FIXED_TIME
                else None,
                recurrence=recurrence,
                weekdays=(start.weekday(),) if start and recurrence is Recurrence.WEEKLY else (),
                start_date=start,
                description=str((self._editing_reminder or {}).get("description", "")),
                tags=tuple((self._editing_reminder or {}).get("tags", ()) or ()),
                snooze_minutes=self.reminder_snooze.value(),
                enabled=self.reminder_enabled.isChecked(),
            )
            draft.validate()
        except ValueError as exc:
            self.reminder_message_status.setText(str(exc))
            return
        zone = bytes(QTimeZone.systemTimeZoneId()).decode()
        if self._editing_reminder_id:
            reminder_id = self._editing_reminder_id
            self._submit(
                "update_reminder",
                lambda: self.service.update_reminder(reminder_id, draft, zone),
            )
            self.reminder_message_status.setText("Updating reminder…")
        else:
            self._submit("create_reminder", lambda: self.service.create_reminder(draft, zone))
            self.reminder_message_status.setText("Saving reminder…")

    def navigate(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        for i, button in enumerate(self.nav):
            button.setChecked(i == index)

    def toggle_theme(self) -> None:
        self.dark = not self.dark
        self._apply_theme()

    def _apply_theme(self) -> None:
        self.setStyleSheet(stylesheet(self.dark))
        self.theme_button.setText(f"Switch to {'light' if self.dark else 'dark'} theme")

    def _update_controls(self) -> None:
        connected = self.snapshot is not None
        config = getattr(self.service, "config", None)
        configured = config is not None and config.issue is None
        self.config_message.setText(
            (config.issue if config else "")
            or "Friend is connected to its service. Create an account or sign in below."
        )
        for button in (self.sign_in_button, self.sign_up_button):
            button.setEnabled(configured and not self.busy and not connected)
        self.email.setEnabled(not self.busy and not connected)
        self.password.setEnabled(not self.busy and not connected)
        self.password_view.setEnabled(not self.busy and not connected)
        self.display_name.setEnabled(not self.busy and not connected)
        self.resend_confirmation_button.setEnabled(configured and not self.busy and not connected)
        self.resend_confirmation_button.setVisible(not connected)
        self.activity_enabled.setEnabled(connected)
        self.refresh_button.setEnabled(connected and not self.busy)
        self.sign_out_button.setEnabled(connected and not self.busy)
        self.reload_button.setEnabled(not self.busy and not connected)
        self.check_service_button.setEnabled(configured and not self.busy)
        if hasattr(self, "save_reminder_button"):
            self.save_reminder_button.setEnabled(connected and not self.busy)
        if hasattr(self, "create_category_button"):
            self.create_category_button.setEnabled(connected and not self.busy)
        if hasattr(self, "save_character_button"):
            self.save_character_button.setEnabled(connected and not self.busy)

    def reload_config(self) -> None:
        config = load_config()
        self.service.disconnect()
        self.service = CloudService(config, PrivateStore(config.url))
        self._update_controls()
        self.account_message.setText("Configuration reloaded.")

    def _submit(self, operation: str, call: Callable[[], Any]) -> None:
        if self.busy:
            return
        self.busy = True
        self._update_controls()
        self.account_message.setText("Connecting securely…")

        def guarded_call():
            if operation not in {
                "sign_in",
                "sign_up",
                "restore",
                "refresh",
                "activity_sync",
                "resend_confirmation",
                "check_service",
            }:
                self.service.ensure_session()
            return call()

        job = CloudJob(operation, guarded_call)
        self.jobs.add(job)
        job.signals.succeeded.connect(self._success)
        job.signals.failed.connect(self._failure)
        job.signals.finished.connect(self._finished)
        self.pool.start(job)

    def sign_in(self) -> None:
        if self.busy or self.snapshot or self.service.config.issue:
            return
        email, password = self.email.text(), self.password.text()
        self.password.clear()
        self._submit("sign_in", lambda: self.service.sign_in(email, password))

    def _toggle_password_visibility(self, visible: bool) -> None:
        self.password.setEchoMode(
            QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password
        )

    def sign_up(self) -> None:
        if self.busy or self.snapshot or self.service.config.issue:
            return
        email, password = self.email.text(), self.password.text()
        self.password.clear()
        name = self.display_name.text()
        self._submit("sign_up", lambda: self.service.sign_up(email, password, name))

    def resend_confirmation(self) -> None:
        if self.busy or self.snapshot:
            return
        self._submit(
            "resend_confirmation",
            lambda: self.service.resend_confirmation(self.email.text()),
        )

    def check_service(self) -> None:
        if self.busy:
            return
        self._submit("check_service", self.service.check_service)

    def refresh(self) -> None:
        self._submit("refresh", self.service.refresh)

    def create_category(self) -> None:
        if self.busy or not self.snapshot:
            self.category_message.setText("Sign in before changing categories.")
            return
        name = self.category_name.text().strip()
        if not name:
            self.category_message.setText("Enter a category name first.")
            return
        self._submit("create_category", lambda: self.service.create_category(name))
        self.category_message.setText("Saving category…")

    def _retry(self) -> None:
        if self.busy or self._closing:
            return
        if self._restore_pending and not self.snapshot:
            self.restore_account()
        elif self.snapshot and self.stale:
            self.refresh()
        else:
            self._flush_activity_session()
            if self.snapshot and not self.busy and any(
                row.get("storage_object_path") and (
                    row.get("image_error") or not Path(row.get("local_image_path") or "").is_file()
                )
                for row in self.snapshot.characters
            ):
                self.refresh()

    def _success(self, operation: str, result: Any) -> None:
        if isinstance(result, Snapshot):
            previous_due = (
                {
                    str(row.get("id", "")): row.get("due_at")
                    for row in self.snapshot.occurrences
                }
                if self.snapshot
                else {}
            )
            self.snapshot = result
            self._restore_character_choice()
            for occurrence in result.occurrences:
                if occurrence.get("status") == "snoozed" and previous_due.get(
                    str(occurrence.get("id", ""))
                ) != occurrence.get("due_at"):
                    self._delivered_occurrences.discard(str(occurrence.get("id", "")))
            self._restore_pending = False
            self.stale = False
            self.password_view.setChecked(False)
            self.connection_badge.setText("Cloud connected")
            self.category_text.setText(
                "  ·  ".join(row["name"] for row in result.categories) or "No active categories."
            )
            stamp = result.fetched_at.astimezone().strftime("%d %b %Y, %I:%M %p %Z")
            self.last_sync.setText(f"Last loaded {stamp} · {len(result.categories)} categories")
            self.account_message.setText(f"Signed in as {result.email}. Cloud data loaded.")
            self._refresh_category_choices()
            self._render_reminders()
            if any(row.get("image_error") for row in result.characters):
                self.character_message.setText(
                    "A character image could not be downloaded. Friend will retry automatically."
                )
            elif any(not row.get("storage_object_path") for row in result.characters):
                self.character_message.setText(
                    "An older character is stored only at its original file location. "
                    "Choose its image and Save character once to back it up to your account."
                )
            elif result.characters:
                self.character_message.setText(
                    "Your saved characters are backed up to your account."
                )
            today = datetime.now(UTC).date().isoformat()
            today_rows = [
                row
                for row in result.occurrences
                if str(row.get("scheduled_for", "")).startswith(today)
            ]
            self.overview_metrics[0].setText(str(len(today_rows)))
            self.overview_metrics[1].setText(
                str(sum(row.get("status") == "completed" for row in today_rows))
            )
            totals = next(
                (row for row in result.activity_summaries if row["local_date"] == today), {}
            )
            self.overview_metrics[2].setText(self._format_duration(totals.get("active_seconds", 0)))
            self.activity_history.setText(
                "Daily totals (UTC)\n"
                + "\n".join(
                    f"{row['local_date']}: {self._format_duration(row['active_seconds'])} active, "
                    f"{self._format_duration(row['idle_seconds'])} idle"
                    for row in result.activity_summaries
                )
            )
            self.start_activity_if_enabled()
            self._update_queue_status()
        elif operation == "create_category":
            self.category_name.clear()
            self.pending_refresh = True
            self.category_message.setText("Category created. Refreshing your workspace…")
        elif operation == "create_reminder":
            if self.snapshot is not None:
                self.snapshot.reminders.insert(0, result)
                self._render_reminders()
            self.start_new_reminder()
            self.reminder_message_status.setText(
                "Reminder saved. It will appear here and deliver while Friend is running."
            )
            self.navigate(3)
        elif operation == "update_reminder":
            if self.snapshot is not None and self._editing_reminder_id:
                self._active_reminder_next.pop(self._editing_reminder_id, None)
                for index, row in enumerate(self.snapshot.reminders):
                    if row.get("id") == self._editing_reminder_id:
                        updated = dict(row)
                        updated.update(result)
                        self.snapshot.reminders[index] = updated
                        break
                self._render_reminders()
            self._editing_reminder_id = None
            self._editing_reminder = None
            self.reminder_message_status.setText("Reminder updated.")
            self.navigate(3)
        elif operation == "create_character":
            if self.snapshot is not None:
                self.snapshot.characters.insert(0, result)
            self.use_default_character.setChecked(False)
            self.character_message.setText(
                "Character backed up to your account. "
                "Your image will automatically appear in the next reminder."
            )
        elif operation == "occurrence_action":
            self.pending_refresh = True
            self.statusBar().showMessage("Reminder response saved.")
        elif operation == "activity_sync":
            self._update_queue_status()
            self.account_message.setText(f"Uploaded {result} activity records.")
            self.pending_refresh = True
        elif operation == "restore" and result is None:
            self._restore_pending = False
            self.account_message.setText("Welcome. Create an account or sign in to begin.")
        else:
            self.account_message.setText(str(result))

    def _failure(self, operation: str, message: str) -> None:
        self.account_message.setText(message)
        if operation == "create_character":
            self.character_message.setText(message)
        if operation == "occurrence_action":
            self.statusBar().showMessage(f"Reminder response could not be saved: {message}")
        if self.snapshot:
            self.stale = True
            self.connection_badge.setText("Cloud unavailable · showing last loaded data")
        else:
            self.connection_badge.setText("Not connected")

    def _finished(self) -> None:
        self.busy = False
        self.jobs.clear()
        self._update_controls()
        if self._closing:
            QTimer.singleShot(0, self.close)
        elif self._pending_reminder_actions:
            self._flush_reminder_actions()
        elif self.pending_refresh:
            self.pending_refresh = False
            QTimer.singleShot(0, self.refresh)

    def sign_out(self) -> None:
        if self.busy:
            return
        self._stop_activity_tracking("Signed out. Tracking is paused.", uncheck=True)
        self.character_overlay.hide()
        self._shown_reminder = None
        self._pending_reminder_actions.clear()
        self._delivered_occurrences.clear()
        self._active_reminder_next.clear()
        self.service.forget_session()
        self._restore_pending = False
        self.snapshot = None
        self.stale = False
        self.email.clear()
        self.password.clear()
        self.password_view.setChecked(False)
        self.display_name.clear()
        self.category_name.clear()
        self.reminder_title.clear()
        self.reminder_message.clear()
        self.character_name.clear()
        self.character_path.clear()
        self.character_preview.clear()
        self.use_default_character.blockSignals(True)
        self.use_default_character.setChecked(True)
        self.use_default_character.blockSignals(False)
        self.connection_badge.setText("Signed out")
        self.category_text.setText("Sign in to load your private categories.")
        self.last_sync.setText("No cloud data loaded.")
        self.account_message.setText("Signed out on this device. Cloud data is unchanged.")
        self._update_controls()
        self._render_reminders()
        self._refresh_category_choices()
        self.activity_history.setText("Sign in to load your daily totals (UTC).")
        self.activity_active.setText("0")
        self.activity_idle.setText("0")
        self.activity_sessions_label.setText("0")
        self.queue_status.setText("Signed out. Pending records remain assigned to their account.")
        for metric in self.overview_metrics:
            metric.setText("—")

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.tray and not self._closing:
            self.hide()
            event.ignore()
            self.tray.showMessage("Friend is still running", "Use the tray menu to open or quit.")
            return
        self._closing = True
        self._stop_activity_tracking("Activity saved. Friend is closing.")
        if self.busy:
            self.account_message.setText(
                "Please wait for the current cloud request before closing."
            )
            self.statusBar().showMessage("Finishing cloud request — try closing again shortly.")
            event.ignore()
            return
        if self.activity_tracker:
            self._stop_activity_tracking("Activity session closed while Friend is closing.")
        if self.lifecycle_monitor:
            self.lifecycle_monitor.stop()
        self.retry.stop()
        self.reminder_timer.stop()
        self.character_overlay.close()
        self.service.disconnect()
        if self.tray:
            self.tray.hide()
        event.accept()

    def restore_account(self) -> None:
        if not self.busy and not self.service.config.issue:
            self._restore_pending = True
            self._submit("restore", self.service.restore_session)

    def _toggle_startup(self, enabled: bool) -> None:
        try:
            (enable_startup if enabled else disable_startup)()
        except OSError:
            self.startup_toggle.blockSignals(True)
            self.startup_toggle.setChecked(not enabled)
            self.startup_toggle.blockSignals(False)
            self.account_message.setText("Windows did not allow changing startup settings.")

    def enable_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.style().standardIcon(QStyle.SP_ComputerIcon), self)
        menu = QMenu(self)
        menu.addAction("Open Friend", self.showNormal)
        menu.addAction("Pause tracking", lambda: self.activity_enabled.setChecked(False))
        menu.addAction("Resume tracking", lambda: self.activity_enabled.setChecked(True))
        menu.addAction("Quit Friend", self.quit_friend)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("Friend - activity tracking is under your control")
        self.tray.activated.connect(
            lambda reason: self.showNormal() if reason == QSystemTrayIcon.DoubleClick else None
        )
        self.tray.show()

    def quit_friend(self) -> None:
        self._closing = True
        self.close()
