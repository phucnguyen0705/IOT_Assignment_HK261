from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Callable

log = logging.getLogger(__name__)

TIMEOUT_S = 300
MIN_RESTART_S = 3

class TasmotaOta:
    def __init__(self, state_path: str, publish: Callable[[str, str], None],
                 telemetry: Callable[[str, dict], None], attributes: Callable[[str, dict], None]):
        self._path = state_path
        self._publish = publish
        self._telemetry = telemetry
        self._attributes = attributes
        self._lock = threading.Lock()
        self._pending: dict[str, dict] = {}
        self._installed: dict[str, str] = self._load()

    def _load(self) -> dict[str, str]:
        try:
            with open(self._path, encoding="utf-8") as f:
                data = json.load(f)
            return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self._path)), exist_ok=True)
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump(self._installed, f)
        except OSError:
            log.exception("Không ghi được %s", self._path)

    def installed(self, node: str) -> str | None:
        with self._lock:
            return self._installed.get(node)

    def start(self, node: str, name: str, url, version, title=None) -> tuple[bool, str]:
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            return False, "url must start with http:// or https://"
        version = str(version) if version not in (None, "") else "unknown"
        with self._lock:
            cur = self._pending.get(node)
            if cur and cur["version"] == version:
                return False, "update already in progress"
            if self._installed.get(node) == version:
                return False, f"version {version} already installed"
            self._pending[node] = {"name": name, "url": url, "version": version, "title": title,
                                   "started": time.time(), "phase": "DOWNLOADING"}
        self._publish(f"cmnd/{node}/Status", "2")
        self._publish(f"cmnd/{node}/OtaUrl", url)
        self._publish(f"cmnd/{node}/Upgrade", "1")
        self._report(name, "DOWNLOADING")
        log.info("OTA %s: %s -> %s", name, version, url)
        return True, "started"

    def on_attributes(self, node: str, name: str, attrs: dict) -> None:
        if not any(k in attrs for k in ("fw_title", "fw_version", "fw_url")):
            return
        version, url = attrs.get("fw_version"), attrs.get("fw_url")
        if version in (None, ""):
            return
        if self.installed(node) == str(version):
            return
        if not url:
            self._report(name, "FAILED", "CoreIOT OTA package must use 'URL' (Gateway serves /firmware/<file>)")
            return
        self.start(node, name, url, version, attrs.get("fw_title"))

    def on_result(self, node: str, payload: dict) -> None:
        text = str(payload.get("Upgrade", ""))
        low = text.lower()
        with self._lock:
            p = self._pending.get(node)
            if p is None:
                return
            if "fail" in low or "error" in low or "abort" in low:
                self._pending.pop(node, None)
                failed = True
            elif "success" in low:
                p["phase"] = "UPDATING"
                failed = False
            else:
                return
        if failed:
            self._report(p["name"], "FAILED", text)
        else:
            self._report(p["name"], "UPDATING")

    def on_online(self, node: str) -> None:
        with self._lock:
            p = self._pending.get(node)
            if p is None or time.time() - p["started"] < MIN_RESTART_S:
                return
            p["phase"] = "VERIFYING"
        self._report(p["name"], "VERIFYING")
        self._publish(f"cmnd/{node}/Status", "2")

    def on_status2(self, node: str, payload: dict) -> None:
        fwr = payload.get("StatusFWR")
        if not isinstance(fwr, dict):
            return
        build = f'{fwr.get("Version", "")} {fwr.get("BuildDateTime", "")}'.strip()
        with self._lock:
            p = self._pending.get(node)
            if p is None:
                return
            if p["phase"] != "VERIFYING":
                p.setdefault("before", build)
                return
            self._pending.pop(node, None)
            same = bool(p.get("before")) and p["before"] == build
            if not same:
                self._installed[node] = p["version"]
                self._save()
        if same:
            self._report(p["name"], "FAILED", f"firmware unchanged after restart ({build})")
            return
        self._report(p["name"], "UPDATED")
        attrs = {"current_fw_version": p["version"]}
        if p.get("title"):
            attrs["current_fw_title"] = p["title"]
        self._attributes(p["name"], attrs)
        log.info("OTA %s: đã cập nhật lên %s", p["name"], p["version"])

    def check_timeouts(self) -> None:
        now = time.time()
        with self._lock:
            late = [(n, p) for n, p in self._pending.items() if now - p["started"] > TIMEOUT_S]
            for n, _ in late:
                self._pending.pop(n, None)
        for _, p in late:
            self._report(p["name"], "FAILED", f"no result after {TIMEOUT_S} s")

    def _report(self, name: str, state: str, error: str | None = None) -> None:
        values = {"fw_state": state}
        if error:
            values["fw_error"] = error[:200]
        self._telemetry(name, values)
