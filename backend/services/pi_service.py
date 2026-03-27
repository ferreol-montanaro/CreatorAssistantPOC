"""
PiProcess — async wrapper around `pi --mode rpc`.

Pi reads JSON commands on stdin and emits JSONL events on stdout.
Key insight: stdin must stay open while the agent is processing.

Usage:
    proc = await PiProcess.start(workspace, provider, model, system_prompt_file)
    async for event in proc.iter_events():
        if event["type"] == "message_update":
            delta = event.get("assistantMessageEvent", {})
            if delta.get("type") == "text_delta":
                token = delta["delta"]
        elif event["type"] == "agent_end":
            break
    await proc.stop()
"""
import asyncio
import json
import logging
import os
import uuid
from typing import AsyncIterator

log = logging.getLogger(__name__)


class PiProcess:
    def __init__(self):
        self._proc: asyncio.subprocess.Process | None = None
        self._event_queue: asyncio.Queue[dict | None] = asyncio.Queue()
        self._read_task: asyncio.Task | None = None
        self._stopped = False

    # ── Factory ───────────────────────────────────────────────────────────────

    @classmethod
    async def start(
        cls,
        workspace: str,
        provider: str,
        model: str,
        system_prompt_file: str | None = None,
    ) -> "PiProcess":
        """Spawn `pi --mode rpc` in *workspace* with the given provider/model."""
        self = cls()

        cmd = ["pi", "--mode", "rpc", "--no-session",
               "--provider", provider, "--model", model]
        if system_prompt_file and os.path.exists(system_prompt_file):
            cmd += ["--system", system_prompt_file]

        log.info("Starting Pi: %s  cwd=%s", " ".join(cmd), workspace)

        self._proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=workspace,
        )

        self._read_task = asyncio.create_task(self._read_loop())
        return self

    # ── Public API ────────────────────────────────────────────────────────────

    async def send_prompt(self, message: str) -> None:
        """Send a prompt to the running Pi process (non-blocking)."""
        if self._stopped or self._proc is None:
            raise RuntimeError("PiProcess is not running")
        req_id = str(uuid.uuid4())
        payload = json.dumps({"type": "prompt", "message": message, "id": req_id})
        self._proc.stdin.write((payload + "\n").encode())
        await self._proc.stdin.drain()

    async def steer(self, message: str) -> None:
        """Inject a steering message into the active agent turn."""
        if self._stopped or self._proc is None:
            return
        payload = json.dumps({"type": "steer", "message": message})
        self._proc.stdin.write((payload + "\n").encode())
        await self._proc.stdin.drain()

    async def abort(self) -> None:
        """Ask the agent to abort the current turn."""
        if self._stopped or self._proc is None:
            return
        payload = json.dumps({"type": "abort"})
        self._proc.stdin.write((payload + "\n").encode())
        await self._proc.stdin.drain()

    async def iter_events(self) -> AsyncIterator[dict]:
        """Yield events from the agent until agent_end or process stops."""
        while True:
            event = await self._event_queue.get()
            if event is None:  # sentinel: process ended
                return
            yield event
            if event.get("type") == "agent_end":
                return

    async def stop(self) -> None:
        """Gracefully terminate the Pi process."""
        if self._stopped:
            return
        self._stopped = True
        try:
            if self._proc and self._proc.stdin:
                self._proc.stdin.close()
            if self._proc:
                try:
                    await asyncio.wait_for(self._proc.wait(), timeout=5.0)
                except asyncio.TimeoutError:
                    self._proc.kill()
        except Exception as e:
            log.warning("Error stopping PiProcess: %s", e)
        if self._read_task:
            self._read_task.cancel()
            try:
                await self._read_task
            except asyncio.CancelledError:
                pass

    # ── Internal ──────────────────────────────────────────────────────────────

    async def _read_loop(self) -> None:
        """Background task: read JSONL from Pi stdout and push to queue."""
        try:
            while True:
                line = await self._proc.stdout.readline()
                if not line:
                    break
                line = line.decode().strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                    await self._event_queue.put(event)
                except json.JSONDecodeError:
                    log.warning("Pi non-JSON stdout: %s", line)
        except Exception as e:
            log.error("Pi read_loop error: %s", e)
        finally:
            await self._event_queue.put(None)  # sentinel

    @property
    def is_running(self) -> bool:
        return not self._stopped and self._proc is not None and self._proc.returncode is None
