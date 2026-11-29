from __future__ import annotations

import asyncio
import time
from contextlib import suppress
from typing import Callable

from pypresence.exceptions import DiscordNotFound, InvalidID, InvalidPipe
from pypresence.presence import AioPresence

from core.DiscordPresence import DiscordSettings, PresenceSnapshot, build_activity

PROJECT_BUTTON = {
    "label": "Try Pomo-Tracker",
    "url": "https://github.com/DJisaiah/pomo-tracker/",
}


class DiscordRPCManager:
    def __init__(self, settings: DiscordSettings):
        self.settings = settings
        self.status = "Waiting for Discord…"
        self.on_status: Callable[[str], None] | None = None
        self.snapshot: Callable[[], PresenceSnapshot] = PresenceSnapshot
        self._rpc: AioPresence | None = None
        self._wake = asyncio.Event()
        self._stopped = False
        self._closed = asyncio.Event()
        self._has_activity = False

    async def configure(self, settings: DiscordSettings) -> None:
        self.settings = settings
        self._wake.set()

    async def timer_changed(self) -> None:
        self._wake.set()

    async def shutdown(self) -> None:
        self._stopped = True
        self._wake.set()
        await self._closed.wait()

    async def _disconnect(self) -> None:
        rpc, self._rpc = self._rpc, None
        self._has_activity = False
        if rpc is not None:
            if rpc.sock_writer is not None:
                with suppress(Exception):
                    await asyncio.wait_for(rpc.clear(), 2)
                with suppress(Exception):
                    rpc.sock_writer.close()

    async def _sync(self) -> None:
        settings = self.settings
        if self._rpc is not None and (
            not settings.enabled or self._rpc.client_id != settings.client_id
        ):
            await self._disconnect()

        if not settings.enabled:
            self.status = "Rich Presence is disabled."
            return

        activity = build_activity(settings, self.snapshot(), int(time.time()))
        if activity is None:
            if self._rpc is not None and self._has_activity:
                await asyncio.wait_for(self._rpc.clear(), 3)
                self._has_activity = False
            self.status = "Session ended. No activity is being shared."
            return

        if self._rpc is None:
            self._rpc = AioPresence(settings.client_id)
            await asyncio.wait_for(self._rpc.connect(), 3)

        if settings is not self.settings or self._stopped:
            return
        await asyncio.wait_for(
            self._rpc.update(**activity, buttons=[PROJECT_BUTTON]), 3
        )
        self._has_activity = True
        self.status = "Connected. Activity sent to Discord."

    async def start_RPC(self) -> None:
        try:
            while not self._stopped:
                self._wake.clear()
                previous_status = self.status
                try:
                    await self._sync()
                except (DiscordNotFound, InvalidPipe):
                    self.status = "Discord desktop is closed or unavailable."
                    await self._disconnect()
                except InvalidID:
                    self.status = "Discord rejected the Application ID."
                    await self._disconnect()
                except Exception:
                    self.status = "Discord connection failed. The app will retry."
                    await self._disconnect()
                if self.on_status is not None and self.status != previous_status:
                    self.on_status(self.status)
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), 5)
        finally:
            await self._disconnect()
            self._closed.set()
