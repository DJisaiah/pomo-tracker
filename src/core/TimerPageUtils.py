from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from components.composite.SubjectPicker import SubjectPicker
from components.composite.TimerControls import TimerControls
from components.composite.TimerModePanel import TimerModePanel
from core.DiscordPresence import PresenceSnapshot
from core.SubjectUtils import SubjectUtils
from core.Timer import Timer

if TYPE_CHECKING:
    from core.DBManager import DBManager
    from core.PomoUtils import PomoUtils
    from core.SubjectUtils import SubjectActions


class TimerPageUtils:
    def __init__(self, utilities: PomoUtils):
        """utility class for timer page controls and timer page itself

        allows controls access to db, pomoutils, and other inter-control methods

        Args:
            utilities: the shared instance of PomoUtils
        """
        self._utilities: PomoUtils = utilities
        self._db: DBManager = self._utilities.get_db()
        self._pomodoro: int
        self._break: int
        # session lengths come back in seconds
        self._pomodoro, self._break = (x // 60 for x in self._db.get_session_lengths())

        self._timer: Timer = Timer(self._pomodoro, self._break)
        self._subject_utils: SubjectUtils = self._utilities.get_subject_utils()
        self._completion: PresenceSnapshot | None = None
        rpc = utilities.get_RPC()
        if rpc is not None:
            rpc.snapshot = self._presence_snapshot
        self._subject_actions: SubjectActions = self._subject_utils.get_actions()
        self._timer_actions_alerts = TimerActionsAlerts(
            self._upper_timer_limit,
            self._lower_timer_limit,
            self._require_subject,
            self._timer_finished,
            self._reset_timer,
        )
        self._subject_picker: SubjectPicker = SubjectPicker(
            self._subject_actions, utilities
        )
        self._timer_controls: TimerControls = TimerControls(
            utilities, self._timer, self._timer_actions_alerts
        )
        self._timer_mode_panel: TimerModePanel = TimerModePanel(
            self._timer, self._timer_controls.update_page_time
        )

    def _presence_snapshot(self) -> PresenceSnapshot:
        if self._timer.is_running():
            self._completion = None
            if self._timer.is_paused():
                stage = "paused"
            else:
                stage = "study" if self._timer.in_productive_mode() else "break"
            return self._capture_presence(stage)
        return self._completion or self._capture_presence("idle")

    def _capture_presence(self, stage: str) -> PresenceSnapshot:
        subject = self._subject_utils.get_current_subject()
        return PresenceSnapshot(
            stage=stage,
            subject=subject,
            subject_type=self._subject_utils.get_current_subject_type()
            if subject
            else "",
            productive=self._timer.in_productive_mode(),
            stopwatch=self._timer.in_stopwatch_mode(),
            elapsed=max(0, self._timer.get_time_elapsed_in_seconds()),
            remaining=max(0, self._timer.get_current_time_in_seconds()),
        )

    def get_subject_picker(self) -> SubjectPicker:
        return self._subject_picker

    def get_timer_mode_panel(self) -> TimerModePanel:
        return self._timer_mode_panel

    def get_timer_controls(self) -> TimerControls:
        return self._timer_controls

    # check subjects and make sure all info is there
    def _check_subjects(self) -> None:
        self._subject_actions.check_subjects()

    def _require_subject(self) -> bool:
        if (
            self._subject_utils.get_current_subject() == ""
            and self._timer.in_productive_mode()
        ):
            self._utilities.alert_user(
                "No Subject Selected",
                "Please select or create a subject before starting a timer.",
            )
            return True
        return False

    def _timer_finished(self) -> None:
        self._completion = self._capture_presence("completed")
        current_subject: str = self._subject_utils.get_current_subject()
        if self._timer.in_stopwatch_mode() and self._timer.in_productive_mode():
            self._db.add_session(
                self._timer.get_time_elapsed_in_seconds(),
                current_subject,
                self._timer.get_start_time(),
            )
        elif self._timer.in_productive_mode():
            self._db.add_session(
                self._timer.get_time_elapsed_in_seconds(),
                current_subject,
                self._timer.get_start_time(),
            )
        self._utilities.play_finished()
        self._utilities.simple_alert("Timer Finished!")
        self._reset_timer()
        rpc = self._utilities.get_RPC()
        if rpc is not None:
            self._utilities.run_task(rpc.timer_changed)

    def _upper_timer_limit(self) -> None:
        if self._timer.in_productive_mode():
            self._utilities.alert_user("Pomo Length Cannot Reach 8hrs", "Take breaks.")
        elif self._timer.in_stopwatch_mode():
            self._utilities.alert_user(
                "Good try!", "you cannot increase timers in stopwatch mode"
            )
        else:
            self._utilities.alert_user(
                "Rest.", "With a break this long just close the app"
            )

    def _lower_timer_limit(self) -> None:
        if self._timer.in_stopwatch_mode():
            self._utilities.alert_user(
                "Good try!", "you cannot increase timers in stopwatch mode"
            )
        else:
            self._utilities.alert_user(
                "Minimum Timer Length", "timers must be greater than 0"
            )

    def _reset_timer(self) -> None:
        self._timer_mode_panel.reset_mode()
        self._timer_controls.reset_buttons()
        self._timer_controls.update_page_time()


@dataclass
class TimerActionsAlerts:
    upper_timer_limit: Callable[[], None]
    lower_timer_limit: Callable[[], None]
    require_subject: Callable[[], bool]
    finish: Callable[[], None]
    reset: Callable[[], None]
