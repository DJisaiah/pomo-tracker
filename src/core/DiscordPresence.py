from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import NotRequired, TypedDict

DEFAULT_APPLICATION_ID = "1448550878255513710"
STAGES = {
    "idle": "Ready",
    "study": "Study",
    "break": "Break",
    "paused": "Timer paused",
    "completed": "Session completed",
}


@dataclass
class DiscordSettings:
    enabled: bool = True
    application_id: str = ""
    large_image: str | None = None
    large_text: str = ""
    small_image: str = ""
    small_text: str = ""
    clock: str = "default"
    show_completion: bool = True
    templates: dict[str, dict[str, str]] = field(default_factory=dict)

    @property
    def client_id(self) -> str:
        return self.application_id or DEFAULT_APPLICATION_ID


@dataclass
class PresenceSnapshot:
    stage: str = "idle"
    subject: str = ""
    subject_type: str = ""
    productive: bool = True
    stopwatch: bool = False
    elapsed: int = 0
    remaining: int = 0

    def default_lines(self) -> tuple[str, str]:
        if self.stage == "study":
            details = self.subject_type
            if self.stopwatch:
                details = f"Stopwatch Mode: {details}"
            return details, self.subject
        if self.stage == "break":
            if self.stopwatch:
                minutes, seconds = divmod(self.elapsed, 60)
                return "How long I can take a break for?", f"{minutes:02}:{seconds:02}"
            return f"Taking a break from {self.subject}", "Do people read this?"
        if self.stage == "paused":
            state = (
                f"was {self.subject_type} {self.subject}"
                if self.productive
                else "taking a break...from a break?"
            )
            return "Timer paused", state
        if self.stage == "completed":
            details = "Timer finished!" if self.productive else "Break Timer finished!"
            return details, f"another sesh of {self.subject} in the bag"
        return "Opening books", "A great study sesh is on the way"


def is_image_url(value: str) -> bool:
    return value.startswith(("https://", "http://"))


class Activity(TypedDict):
    details: str | None
    state: str | None
    large_image: str | None
    large_text: str | None
    small_image: str | None
    small_text: str | None
    start: NotRequired[int]
    end: NotRequired[int]


def build_activity(
    settings: DiscordSettings, snapshot: PresenceSnapshot, now: int
) -> Activity | None:
    if not settings.enabled or (
        snapshot.stage == "completed" and not settings.show_completion
    ):
        return None

    variables = {
        "materia": snapshot.subject,
        "sessao": snapshot.subject_type,
    }

    def render(text: str) -> str | None:
        return (
            re.sub(
                r"\{(materia|sessao)\}", lambda match: variables[match[1]], text
            ).strip()[:128]
            or None
        )

    details, state = snapshot.default_lines()
    template = settings.templates.get(snapshot.stage, {})
    large_image = settings.large_image
    if large_image is None and settings.client_id == DEFAULT_APPLICATION_ID:
        large_image = "icon"

    activity: Activity = {
        "details": render(template.get("details", details)),
        "state": render(template.get("state", state)),
        "large_image": large_image or None,
        "large_text": render(settings.large_text) if large_image else None,
        "small_image": settings.small_image or None,
        "small_text": render(settings.small_text) if settings.small_image else None,
    }
    if snapshot.stage in ("study", "break"):
        if settings.clock == "elapsed":
            activity["start"] = now - snapshot.elapsed
        elif settings.clock == "countdown" and not snapshot.stopwatch:
            activity["end"] = now + snapshot.remaining
        elif settings.clock == "default" and (
            not snapshot.stopwatch or snapshot.productive
        ):
            # Preserve the original stopwatch behavior under the default option.
            seconds = snapshot.elapsed if snapshot.stopwatch else snapshot.remaining
            activity["end"] = now + seconds
    return activity
