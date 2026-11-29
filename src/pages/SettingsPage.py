from __future__ import annotations

import re
import sqlite3
import time
from typing import TYPE_CHECKING, cast

import flet as ft

from core.DiscordPresence import (
    STAGES,
    DiscordSettings,
    PresenceSnapshot,
    build_activity,
    is_image_url,
)
from core.enums import StyleTokens

if TYPE_CHECKING:
    from core.PomoUtils import PomoUtils


class SettingsPage(ft.Column):
    def __init__(self, utilities: PomoUtils):
        super().__init__(expand=True, spacing=8)
        self._db = utilities.get_db()
        self._rpc = utilities.get_RPC()
        self.controls = [self._heading("Discord Rich Presence")]
        if self._rpc is None:
            self.controls.append(ft.Text("Available with the Discord desktop app."))
            return

        self._enabled = ft.Switch(
            label="Enable Rich Presence",
            active_color=ft.Colors.BLACK,
            active_track_color=StyleTokens.POMO_GREEN.value,
            on_change=self._changed,
        )
        self._application_id = ft.TextField(
            label="Discord Application ID (optional)",
            hint_text="Use Pomo-Tracker's application by default",
            on_change=self._changed,
        )
        self._large_image = self._field("Large image asset key or URL")
        self._large_image.hint_text = "Blank uses the application's default image"
        self._large_text = self._field("Large image hover text")
        self._small_image = self._field("Small image asset key or URL")
        self._small_text = self._field("Small image hover text")
        self._clock = ft.Dropdown(
            label="Clock",
            options=[
                ft.DropdownOption("default", "Pomo-Tracker default"),
                ft.DropdownOption("elapsed", "Elapsed time"),
                ft.DropdownOption("countdown", "Countdown"),
                ft.DropdownOption("hidden", "Hidden"),
            ],
            on_select=self._changed,
        )
        self._completion = ft.Switch(
            label="Show the completion card",
            active_color=ft.Colors.BLACK,
            active_track_color=StyleTokens.POMO_GREEN.value,
            on_change=self._changed,
        )
        self._stage = ft.Dropdown(
            label="Edit and preview stage",
            value="study",
            options=[ft.DropdownOption(key, label) for key, label in STAGES.items()],
            on_select=self._select_stage,
        )
        self._editors: dict[str, ft.Column] = {}
        for stage in STAGES:
            self._editors[stage] = ft.Column(
                controls=[
                    ft.Checkbox(
                        label="Use custom lines for this stage", on_change=self._changed
                    ),
                    self._field("First line (details)"),
                    self._field("Second line (state)"),
                ]
            )

        self._preview = ft.Container(
            bgcolor=StyleTokens.CONTAINER_GREY.value, border_radius=10, padding=14
        )
        self._status = ft.Text(color=ft.Colors.GREY_400)
        self._feedback = ft.Text()
        form: list[ft.Control] = [
            *self.controls,
            self._enabled,
            self._application_id,
            ft.Text(
                "Discord uses the name registered in the Developer Portal and "
                "controls labels such as “Playing” in your Discord language."
            ),
            ft.TextButton(
                "Discord Developer Portal",
                url="https://discord.com/developers/applications",
            ),
            self._heading("Images"),
            ft.Text(
                "In your Discord application, open Rich Presence → Art Assets. "
                "Upload your image and enter its asset key here, or enter a "
                "public HTTP(S) image URL. Portal keys are shown as placeholders "
                "in the preview. The default icon belongs to Pomo-Tracker."
            ),
            self._large_image,
            self._large_text,
            self._small_image,
            self._small_text,
            self._heading("Timer and card text"),
            self._clock,
            ft.Text("Countdown applies to timed sessions. Paused clocks are hidden."),
            self._completion,
            ft.Text("Turn this off to clear the activity when the timer ends."),
            self._stage,
            ft.Text(
                "Try “Studying {materia}” or “Session: {sessao}”. {materia} is "
                "the selected subject and {sessao} is its activity type. "
                "Unavailable values are left blank. Empty custom lines are hidden."
            ),
            *self._editors.values(),
            self._heading("Card preview"),
            self._preview,
        ]
        self.controls = [
            ft.Column(
                form,
                expand=True,
                spacing=12,
                scroll=ft.ScrollMode.AUTO,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            ft.Container(
                bgcolor=StyleTokens.CONTAINER_GREY.value,
                border_radius=10,
                padding=10,
                content=ft.Column(
                    [
                        self._status,
                        self._feedback,
                        ft.Row(
                            [
                                ft.Button(
                                    "Save",
                                    bgcolor=StyleTokens.POMO_GREEN.value,
                                    color=ft.Colors.BLACK,
                                    on_click=self._save,
                                ),
                                ft.TextButton(
                                    "Restore defaults", on_click=self._restore
                                ),
                            ]
                        ),
                    ],
                    spacing=4,
                ),
            ),
        ]
        self._load(self._rpc.settings)
        self._status.value = self._rpc.status

    def did_mount(self) -> None:
        if self._rpc is not None:
            self._rpc.on_status = self._set_status
            self._set_status(self._rpc.status)

    def will_unmount(self) -> None:
        if self._rpc is not None:
            self._rpc.on_status = None

    def _set_status(self, status: str) -> None:
        if self._status.value != status:
            self._status.value = status
            self._status.update()

    def _heading(self, value: str) -> ft.Text:
        return ft.Text(value, font_family="Space Grotesk", size=20)

    def _field(self, label: str) -> ft.TextField:
        return ft.TextField(label=label, on_change=self._changed)

    def _load(self, settings: DiscordSettings) -> None:
        self._enabled.value = settings.enabled
        self._application_id.value = settings.application_id
        self._large_image.value = settings.large_image or ""
        self._large_text.value = settings.large_text
        self._small_image.value = settings.small_image
        self._small_text.value = settings.small_text
        self._clock.value = settings.clock
        self._completion.value = settings.show_completion
        for stage, editor in self._editors.items():
            custom, details, state = self._editor_fields(editor)
            template = settings.templates.get(stage, {})
            custom.value = bool(template)
            details.value = template.get("details", "")
            state.value = template.get("state", "")
        self._render_preview()

    def _read(self) -> DiscordSettings:
        templates: dict[str, dict[str, str]] = {}
        for stage, editor in self._editors.items():
            custom, details, state = self._editor_fields(editor)
            if custom.value:
                templates[stage] = {
                    "details": details.value or "",
                    "state": state.value or "",
                }
        return DiscordSettings(
            enabled=bool(self._enabled.value),
            application_id=(self._application_id.value or "").strip(),
            large_image=(self._large_image.value or "").strip() or None,
            large_text=self._large_text.value or "",
            small_image=(self._small_image.value or "").strip(),
            small_text=self._small_text.value or "",
            clock=self._clock.value or "default",
            show_completion=bool(self._completion.value),
            templates=templates,
        )

    def _render_preview(self) -> None:
        stage = self._stage.value or "study"
        for key, editor in self._editors.items():
            editor.visible = key == stage
            custom, details, state = self._editor_fields(editor)
            details.disabled = state.disabled = not custom.value

        settings = self._read()
        now = int(time.time())
        activity = build_activity(
            settings,
            PresenceSnapshot(
                stage=stage,
                subject="Mathematics",
                subject_type="Studying",
                productive=stage != "break",
                elapsed=300,
                remaining=900,
            ),
            now,
        )
        if activity is None:
            self._preview.content = ft.Text("No Discord activity for this stage.")
            return

        lines: list[ft.Control] = [
            ft.Text("Playing", size=12, color=ft.Colors.GREY_400),
            ft.Text(
                "Registered application name"
                if settings.application_id
                else "Pomo-Tracker",
                weight=ft.FontWeight.BOLD,
            ),
        ]
        for line in (activity["details"], activity["state"]):
            if line:
                lines.append(ft.Text(line))
        for timestamp, label in (
            (activity.get("start"), "elapsed"),
            (activity.get("end"), "remaining"),
        ):
            if timestamp is not None:
                minutes, seconds = divmod(abs(timestamp - now), 60)
                lines.append(ft.Text(f"{minutes:02}:{seconds:02} {label}"))

        images: list[ft.Control] = []
        hover_texts: list[ft.Control] = []
        for size, width, image, hover in (
            ("Large", 58, activity["large_image"], activity["large_text"]),
            ("Small", 28, activity["small_image"], activity["small_text"]),
        ):
            if image:
                source = image if is_image_url(image) else None
                if image == "icon" and not settings.application_id:
                    source = "icon.png"
                content = (
                    ft.Image(src=source, width=width, height=width)
                    if source
                    else ft.Icon(ft.Icons.IMAGE_OUTLINED, size=width)
                )
                images.append(
                    ft.Container(content=content, tooltip=str(hover or image))
                )
                if hover:
                    hover_texts.append(ft.Text(f"{size} image hover: {hover}"))

        self._preview.content = ft.Column(
            [
                ft.Row([*images, ft.Column(lines, expand=True)]),
                *hover_texts,
                ft.TextButton(
                    "Try Pomo-Tracker", url="https://github.com/DJisaiah/pomo-tracker/"
                ),
            ]
        )

    @staticmethod
    def _editor_fields(
        editor: ft.Column,
    ) -> tuple[ft.Checkbox, ft.TextField, ft.TextField]:
        return cast(
            tuple[ft.Checkbox, ft.TextField, ft.TextField], tuple(editor.controls)
        )

    def _changed(self) -> None:
        self._feedback.value = "Unsaved changes"
        self._render_preview()
        self.update()

    def _select_stage(self) -> None:
        self._render_preview()
        self.update()

    def _restore(self, _: ft.Event[ft.TextButton]) -> None:
        self._load(DiscordSettings())
        self._feedback.value = "Defaults restored in the form. Save to apply them."
        self.update()

    async def _save(self, _: ft.Event[ft.Button]) -> None:
        settings = self._read()
        if settings.application_id and not re.fullmatch(
            r"[0-9]{17,20}", settings.application_id
        ):
            self._feedback.value = "Enter a 17–20 digit Application ID."
            self.update()
            return
        try:
            self._db.save_discord_settings(settings)
        except sqlite3.Error:
            self._feedback.value = "Could not save settings. Try again."
        else:
            if self._rpc is not None:
                await self._rpc.configure(settings)
            self._feedback.value = "Settings saved."
        self.update()
