# Path: orchestrator/game_bridge.py
# Purpose: Transport between Python and a running Factorio server: RCON commands out, script-output files in.

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from orchestrator import live_base
from orchestrator.session_config import scaled_poll_seconds
from tools.rcon_client import RconClient
from tools.runtime_namespace import DETERMINISTIC_RUNTIME, resolve as resolve_runtime

if TYPE_CHECKING:
    from orchestrator.bootstrap_district import BootstrapDistrictLedger

SNAPSHOT_SUBDIR = Path("factorio_mod") / "snapshots"
GHOST_OBSERVATION_SUBDIR = Path("factorio_mod") / "ghost_observations"
EXECUTION_REPORT_SUBDIR = Path("factorio_mod") / "execution_reports"
CONSTRUCTION_REPORT_SUBDIR = Path("factorio_mod") / "construction_reports"
SCAFFOLD_REPORT_SUBDIR = Path("factorio_mod") / "scaffold_reports"
ORE_SEED_REPORT_SUBDIR = Path("factorio_mod") / "ore_seed_reports"
WATER_SEED_REPORT_SUBDIR = Path("factorio_mod") / "water_seed_reports"
LAYOUT_REPORT_SUBDIR = Path("factorio_mod") / "layout_reports"
LIVE_EXECUTION_REPORT_SUBDIR = Path("factorio_mod") / "live_execution_reports"
RESEARCH_REPORT_SUBDIR = Path("factorio_mod") / "research_reports"
SCIENCE_REPORT_SUBDIR = Path("factorio_mod") / "science_reports"
LOGISTIC_INVENTORY_REPORT_SUBDIR = Path("factorio_mod") / "logistic_inventory_reports"
TOPOLOGY_REPORT_SUBDIR = Path("factorio_mod") / "topology_reports"
RECIPE_CATALOG_SUBDIR = Path("factorio_mod") / "recipe_catalogs"

# The mod writes one tick-stamped JSON per command and never removes any, while
# every collection globs and stats the whole subdirectory -- once up front and
# again on each poll. Unbounded history therefore makes each command slower than
# the last, forever, across every run sharing one script-output. Only the file a
# command just produced is ever read back, so older reports are pure history:
# keep a generous window for post-mortems and drop the rest. When a report's
# content repeats the newest file on disk (ignoring the tick stamp), the older
# copy is dropped: unchanged state keeps one file, and the caller still reads
# the fresh one with its current tick.
REPORT_RETENTION = 200


class BridgeError(RuntimeError):
    pass


class InlineProtocolUnsupported(BridgeError):
    """Raised when the loaded Factorio mod does not emit __RCON_JSON__: responses."""


_INLINE_JSON_PREFIX = "__RCON_JSON__:"


class GameBridge:
    """One live game connection: sends console commands via RCON and
    ingests the JSON files the mod writes into script-output."""

    def __init__(
        self,
        script_output: Path,
        host: str = "127.0.0.1",
        port: int = 27015,
        password: str = "",
        poll_interval: float = 0.5,
        command_timeout: float = 300.0,
        retain_reports: int = REPORT_RETENTION,
        episode_id: str | None = None,
        runtime: str = DETERMINISTIC_RUNTIME,
    ):
        self.script_output = Path(script_output)
        if episode_id is not None and (not isinstance(episode_id, str) or not episode_id):
            raise ValueError("episode_id must be a non-empty string when supplied")
        self.episode_id = episode_id
        # The runtime selects the mod namespace: command prefix and script-output
        # root. The default preserves the original deterministic wire contract.
        self._namespace = resolve_runtime(runtime)
        self.bootstrap_districts: BootstrapDistrictLedger | None = None
        if not self.script_output.is_dir():
            raise BridgeError(f"script-output directory not found: {self.script_output}")
        if retain_reports < 1:
            raise ValueError("retain_reports must keep at least the file just collected")
        # Long socket timeout: a megabase /snapshot can block the server for a minute+.
        self._rcon = RconClient(host, port, password, timeout=command_timeout)
        self._poll_interval = poll_interval
        self._retain_reports = retain_reports
        self._inline_supported: bool | None = None
        self._research_bundle_supported: bool | None = None

    def close(self) -> None:
        self._rcon.close()

    def command(self, text: str) -> str:
        return self._rcon.command(text)

    def game_tick(self) -> int:
        reply = live_base.run_silent_command(self, "rcon.print(game.tick)").strip()
        try:
            return int(reply)
        except ValueError as error:
            raise BridgeError(f"game tick read failed: {reply!r}") from error

    def game_speed(self) -> float:
        reply = live_base.run_silent_command(self, "rcon.print(game.speed)").strip()
        try:
            return float(reply)
        except ValueError as error:
            raise BridgeError(f"game speed read failed: {reply!r}") from error

    def set_game_speed(self, speed: float) -> float:
        """Set game.speed, read it back, and fail unless the server kept it."""
        requested = float(speed)
        live_base.run_silent_command(self, f"game.speed={requested!r}")
        observed = self.game_speed()
        if abs(observed - requested) > 1e-9:
            raise BridgeError(
                f"game speed not applied: requested={requested:g} observed={observed:g}"
            )
        return observed

    def _namespace_or_none(self):
        """Return the resolved namespace, or None for `__new__` test doubles."""
        return getattr(self, "_namespace", None)

    @property
    def remote_interface(self) -> str:
        """The selected runtime's auxiliary telemetry and control interface."""
        namespace = self._namespace_or_none() or resolve_runtime(DETERMINISTIC_RUNTIME)
        return namespace.remote_interface

    def _mod_command(self, name: str, suffix: str = "") -> str:
        """Console command for a mod-registered base name, runtime-prefixed."""
        namespace = self._namespace_or_none()
        if namespace is None or not namespace.command_prefix:
            return f"/{name}{suffix}"
        return f"/{namespace.command_prefix}{name}{suffix}"

    def _report_subdir(self, subdir: Path) -> Path:
        """Map a shared `factorio_mod/...` report path to this runtime's root."""
        namespace = self._namespace_or_none()
        if namespace is None:
            return subdir
        return namespace.remap_output_subdir(subdir)

    def _existing_files(self, subdir: Path) -> dict[str, tuple[int, int]]:
        directory = self.script_output / subdir
        if not directory.is_dir():
            return {}
        snapshot: dict[str, tuple[int, int]] = {}
        for item in directory.glob("*.json"):
            try:
                stat = item.stat()
            except OSError:
                continue
            snapshot[item.name] = (stat.st_mtime_ns, stat.st_size)
        return snapshot

    def _wait_for_new_file(
        self, subdir: Path, known: dict[str, tuple[int, int]], timeout: float,
        *, expected_name: str | None = None,
    ) -> Path:
        directory = self.script_output / subdir
        deadline = time.monotonic() + timeout
        poll_cap = min(self._poll_interval, scaled_poll_seconds(self._poll_interval))
        sleep_seconds = min(0.01, poll_cap)
        while time.monotonic() < deadline:
            if directory.is_dir():
                fresh: list[tuple[int, str, Path]] = []
                candidates = (
                    [directory / expected_name]
                    if expected_name is not None else directory.glob("*.json")
                )
                for item in candidates:
                    try:
                        stat = item.stat()
                    except OSError:
                        continue
                    signature = (stat.st_mtime_ns, stat.st_size)
                    if known.get(item.name) != signature:
                        fresh.append((stat.st_mtime_ns, item.name, item))
                if fresh:
                    candidate = max(fresh)[2]
                    # The game may still be flushing; accept only parseable JSON.
                    try:
                        with candidate.open("r", encoding="utf-8") as handle:
                            json.load(handle)
                        return candidate
                    except (json.JSONDecodeError, OSError):
                        pass
            time.sleep(min(sleep_seconds, max(0.0, deadline - time.monotonic())))
            sleep_seconds = min(poll_cap, sleep_seconds * 2.0)
        raise BridgeError(
            f"Timed out after {timeout:.0f}s waiting for a new or updated file in {directory}. "
            "Is the mod loaded and the server unpaused (auto_pause off with zero players)?"
        )

    def _prune_reports(self, subdir: Path, keep: Path) -> int:
        """Trim one report subdirectory to the newest ``retain_reports`` files.

        ``keep`` -- the report this command just collected -- is retained
        unconditionally, so a caller can always read what it was handed even if
        the retention window is smaller than the burst that produced it.
        Ordering is (mtime, name) so a filesystem with coarse timestamp
        resolution still evicts deterministically. Deletion failures are
        ignored: losing a pruning race must never fail a live build.
        """
        directory = self.script_output / subdir
        if not directory.is_dir():
            return 0
        candidates: list[tuple[int, str, Path]] = []
        for item in directory.glob("*.json"):
            try:
                candidates.append((item.stat().st_mtime_ns, item.name, item))
            except OSError:
                continue
        if len(candidates) <= self._retain_reports:
            return 0
        candidates.sort(reverse=True)
        removed = 0
        for _mtime, _name, item in candidates[self._retain_reports:]:
            if item == keep:
                continue
            try:
                item.unlink()
                removed += 1
            except OSError:
                continue
        return removed

    @staticmethod
    def _content_signature(payload: object) -> str:
        """Canonical form of a report payload, ignoring the tick stamp."""
        if isinstance(payload, dict):
            payload = {key: value for key, value in payload.items() if key != "tick"}
        return json.dumps(payload, sort_keys=True)

    def _dedupe_unchanged_report(self, subdir: Path, collected: Path) -> Path:
        """Drop the older copy when ``collected`` repeats the newest report on disk.

        Pollers (e.g. a dashboard refreshing research every few seconds)
        re-issue the same command long after the game state stopped changing,
        and the mod answers every call with a fresh tick-stamped file. A
        repeat is history, so only one copy stays on disk -- but the caller
        always receives the report its own command produced. Its tick is
        evidence of freshness: handing back the older duplicate made every
        research observation after the first look stale (cohort C96d). A
        genuine transition -- research started, completed, next target queued
        -- always differs, so both are kept. Anything unparseable is kept:
        a failed comparison must never delete a report.
        """
        try:
            with collected.open("r", encoding="utf-8") as handle:
                fresh = self._content_signature(json.load(handle))
        except (json.JSONDecodeError, OSError, ValueError):
            return collected
        directory = self.script_output / subdir
        try:
            others = [item for item in directory.glob("*.json") if item != collected]
        except OSError:
            return collected
        if not others:
            return collected
        try:
            previous = max(
                others, key=lambda item: (item.stat().st_mtime_ns, item.name)
            )
            with previous.open("r", encoding="utf-8") as handle:
                old = self._content_signature(json.load(handle))
        except (OSError, json.JSONDecodeError, ValueError):
            return collected
        if old != fresh:
            return collected
        try:
            previous.unlink()
        except OSError:
            pass
        return collected

    def _run_inline(self, command_text: str) -> dict:
        response = self.command(command_text)
        stripped = response.strip()
        json_text: str | None = None
        if stripped.startswith(_INLINE_JSON_PREFIX):
            json_text = stripped[len(_INLINE_JSON_PREFIX):]
        else:
            for line in response.splitlines():
                candidate = line.strip()
                if candidate.startswith(_INLINE_JSON_PREFIX):
                    json_text = candidate[len(_INLINE_JSON_PREFIX):]
                    break
        if json_text is None:
            lowered = stripped.lower()
            if "error" in lowered and "unknown command" not in lowered:
                raise BridgeError(f"Command {command_text!r} failed: {stripped}")
            raise InlineProtocolUnsupported(
                f"Command {command_text!r} did not emit {_INLINE_JSON_PREFIX} response: {stripped[:200]!r}"
            )
        try:
            parsed = json.loads(json_text)
        except json.JSONDecodeError as error:
            raise BridgeError(f"Command {command_text!r} emitted invalid inline JSON: {error}") from error
        if not isinstance(parsed, dict):
            raise BridgeError(f"Command {command_text!r} inline JSON must be an object")
        return parsed

    def _collect_report(
        self, subdir: Path, known: dict[str, tuple[int, int]], timeout: float, *,
        expected_name: str | None = None,
    ) -> Path:
        collected = self._wait_for_new_file(
            subdir, known, timeout, expected_name=expected_name,
        )
        if expected_name is None:
            collected = self._dedupe_unchanged_report(subdir, collected)
        self._prune_reports(subdir, collected)
        return collected

    def _run_and_collect(
        self, command_text: str, subdir: Path, timeout: float, *,
        expected_name: str | None = None,
    ) -> Path:
        known = self._existing_files(subdir)
        response = self.command(command_text)
        if response.strip():
            lowered = response.lower()
            if "error" in lowered or "blocked" in lowered:
                raise BridgeError(f"Command {command_text!r} failed: {response.strip()}")
        return self._collect_report(subdir, known, timeout, expected_name=expected_name)

    def request_snapshot(self, timeout: float = 300.0, surface: Optional[str] = None) -> Path:
        suffix = f" {surface}" if surface else ""
        command = self._mod_command("snapshot", suffix)
        return self._run_and_collect(command, self._report_subdir(SNAPSHOT_SUBDIR), timeout)

    def export_ghost_observation(self, timeout: float = 120.0) -> Path:
        return self._run_and_collect(
            self._mod_command("export_ghost_observation"),
            self._report_subdir(GHOST_OBSERVATION_SUBDIR), timeout,
        )

    def execute_ghost_plan(self, authorization: dict, ghost_plan: dict, timeout: float = 120.0) -> Path:
        payload = json.dumps({"authorization": authorization, "ghost_plan": ghost_plan}, separators=(",", ":"))
        return self._run_and_collect(
            self._mod_command("execute_ghost_plan", f" {payload}"),
            self._report_subdir(EXECUTION_REPORT_SUBDIR), timeout,
        )

    def execute_construction(self, authorization: dict, execution_report: dict, timeout: float = 120.0) -> Path:
        payload = json.dumps(
            {"authorization": authorization, "execution_report": execution_report}, separators=(",", ":")
        )
        return self._run_and_collect(
            self._mod_command("execute_construction", f" {payload}"),
            self._report_subdir(CONSTRUCTION_REPORT_SUBDIR), timeout,
        )

    def inspect_sandbox_topology(self, timeout: float = 60.0) -> Path:
        return self._run_and_collect(
            self._mod_command("inspect_sandbox_topology"),
            self._report_subdir(TOPOLOGY_REPORT_SUBDIR), timeout,
        )

    def reconcile_sandbox_topology(
        self, mode: str, *, confirm: bool = False, timeout: float = 120.0
    ) -> Path:
        if mode not in {"reset", "reconcile"}:
            raise ValueError("topology mode must be reset or reconcile")
        payload = json.dumps({"mode": mode, "confirm": confirm}, separators=(",", ":"))
        return self._run_and_collect(
            self._mod_command("reconcile_sandbox_topology", f" {payload}"),
            self._report_subdir(TOPOLOGY_REPORT_SUBDIR), timeout,
        )
    def export_recipe_catalog(
        self, timeout: float = 120.0, *, force: str | None = None,
    ) -> Path:
        """Export enabled recipes for the legacy planner or one existing force."""
        suffix = ""
        if force is not None:
            if not force:
                raise ValueError("force must be non-empty when supplied")
            suffix = " " + force
        command = self._mod_command("export_recipe_catalog", suffix)
        return self._run_and_collect(command, self._report_subdir(RECIPE_CATALOG_SUBDIR), timeout)

    def execute_upgrade_plan(
        self, authorization: dict, upgrade_plan: dict, *,
        surface: str, force: str, timeout: float = 120.0,
    ) -> Path:
        """Order upgrades on one explicit existing surface and force."""
        if not isinstance(surface, str) or not surface:
            raise ValueError("surface must be a non-empty string")
        if not isinstance(force, str) or not force:
            raise ValueError("force must be a non-empty string")
        payload = json.dumps({
            "authorization": authorization,
            "upgrade_plan": upgrade_plan,
            "surface": surface,
            "force": force,
        }, separators=(",", ":"))
        return self._run_and_collect(
            self._mod_command("execute_upgrade_plan", f" {payload}"),
            self._report_subdir(EXECUTION_REPORT_SUBDIR), timeout,
        )

    def execute_deconstruction(
        self, authorization: dict, deconstruction_plan: dict, *,
        surface: str, force: str, timeout: float = 120.0,
    ) -> Path:
        payload = json.dumps({
            "authorization": authorization, "deconstruction_plan": deconstruction_plan,
            "surface": surface, "force": force,
        }, separators=(",", ":"))
        return self._run_and_collect(
            self._mod_command("execute_deconstruction_plan", f" {payload}"),
            self._report_subdir(EXECUTION_REPORT_SUBDIR), timeout,
        )

    def ensure_scaffolding(self, payload: dict, timeout: float = 120.0) -> Path:
        body = json.dumps(payload, separators=(",", ":"))
        return self._run_and_collect(
            self._mod_command("ensure_sandbox_scaffolding", f" {body}"),
            self._report_subdir(SCAFFOLD_REPORT_SUBDIR), timeout,
        )

    def seed_ore_patches(self, payload: dict, timeout: float = 120.0) -> Path:
        body = json.dumps(payload, separators=(",", ":"))
        return self._run_and_collect(
            self._mod_command("seed_ore_patches", f" {body}"),
            self._report_subdir(ORE_SEED_REPORT_SUBDIR), timeout,
        )

    def seed_water_lakes(self, payload: dict, timeout: float = 120.0) -> Path:
        body = json.dumps(payload, separators=(",", ":"))
        return self._run_and_collect(
            self._mod_command("seed_water_lakes", f" {body}"),
            self._report_subdir(WATER_SEED_REPORT_SUBDIR), timeout,
        )

    def build_layout(self, authorization: dict, build_plan: dict, timeout: float = 120.0) -> Path:
        return self._build_layout_file(authorization, build_plan, timeout)

    def _build_layout_file(self, authorization: dict, build_plan: dict, timeout: float) -> Path:
        body = json.dumps({"authorization": authorization, "build_plan": build_plan}, separators=(",", ":"))
        return self._run_and_collect(
            self._mod_command("build_layout_plan", f" {body}"),
            self._report_subdir(LAYOUT_REPORT_SUBDIR), timeout,
        )

    def build_layout_inline(
        self, authorization: dict, build_plan: dict, timeout: float = 120.0,
    ) -> dict | Path:
        if getattr(self, "_inline_supported", None) is False:
            # The public layout methods are each journaled at the dispatch boundary.
            return self._build_layout_file(authorization, build_plan, timeout)
        subdir = self._report_subdir(LAYOUT_REPORT_SUBDIR)
        known = self._existing_files(subdir)
        body_inline = json.dumps(
            {"authorization": authorization, "build_plan": build_plan, "inline": True},
            separators=(",", ":"),
        )
        try:
            result = self._run_inline(self._mod_command("build_layout_plan", f" {body_inline}"))
            self._inline_supported = True
            return result
        except InlineProtocolUnsupported:
            self._inline_supported = False
            return self._collect_report(subdir, known, timeout)

    def verify_electronics_execution(self, timeout: float = 120.0) -> Path:
        return self._run_and_collect(
            self._mod_command("verify_electronics_execution"),
            self._report_subdir(LIVE_EXECUTION_REPORT_SUBDIR), timeout,
        )

    def save_game(self) -> str:
        """Persist mutations without stopping a server owned by another process."""
        response = self.command("/server-save")
        if "error" in response.lower():
            raise BridgeError(f"Server save failed: {response.strip()}")
        return response

    def set_research(
        self, technology: str, timeout: float = 60.0, *, force: str | None = None,
    ) -> Path:
        """Queue one technology on ``force``.

        Omitting ``force`` preserves the legacy planner-force command. Real
        base callers must supply their existing force explicitly.
        """
        payload = {"technology": technology}
        if force is not None:
            payload["force"] = force
        body = json.dumps(payload, separators=(",", ":"))
        return self._run_and_collect(
            self._mod_command("set_research", f" {body}"),
            self._report_subdir(RESEARCH_REPORT_SUBDIR), timeout,
        )

    def research_status(
        self, timeout: float = 60.0, *, force: str | None = None,
        technology: str | None = None,
    ) -> Path:
        """Export research state, optionally including one technology's state."""
        payload = {key: value for key, value in {
            "force": force, "technology": technology,
        }.items() if value is not None}
        suffix = ""
        expected_name = None
        if payload:
            request_id = uuid.uuid4().hex
            payload["request_id"] = request_id
            expected_name = f"research_status_{request_id}.json"
            suffix = " " + json.dumps(payload, separators=(",", ":"))
        return self._run_and_collect(
            self._mod_command("research_status", suffix),
            self._report_subdir(RESEARCH_REPORT_SUBDIR), timeout,
            expected_name=expected_name,
        )

    def research_options(
        self, timeout: float = 60.0, *, force: str | None = None,
    ) -> Path:
        """List currently open research targets for an existing force."""
        payload = {"force": force} if force is not None else {}
        suffix = " " + json.dumps(payload, separators=(",", ":")) if payload else ""
        return self._run_and_collect(
            self._mod_command("research_options", suffix),
            self._report_subdir(RESEARCH_REPORT_SUBDIR), timeout,
        )

    def science_status(self, surface: str, force: str, timeout: float = 60.0) -> Path:
        """Collect read-only research and lab telemetry for one existing target."""
        if not isinstance(surface, str) or not surface:
            raise ValueError("surface must be a non-empty string")
        if not isinstance(force, str) or not force:
            raise ValueError("force must be a non-empty string")
        body = json.dumps({"surface": surface, "force": force}, separators=(",", ":"))
        return self._run_and_collect(
            self._mod_command("science_status", f" {body}"),
            self._report_subdir(SCIENCE_REPORT_SUBDIR), timeout,
        )

    def logistic_inventory(self, surface: str, force: str, timeout: float = 60.0) -> Path:
        """Collect the read-only contents of every live logistic network."""
        if not isinstance(surface, str) or not surface:
            raise ValueError("surface must be a non-empty string")
        if not isinstance(force, str) or not force:
            raise ValueError("force must be a non-empty string")
        body = json.dumps({"surface": surface, "force": force}, separators=(",", ":"))
        return self._run_and_collect(
            self._mod_command("logistic_inventory", f" {body}"),
            self._report_subdir(LOGISTIC_INVENTORY_REPORT_SUBDIR), timeout,
        )

    def research_bundle_inline(
        self, surface: str, force: str, technology: str, timeout: float = 60.0,
    ) -> dict | None:
        """Collect research, science, filtered options, and capacity in one RCON call."""
        if not isinstance(surface, str) or not surface:
            raise ValueError("surface must be a non-empty string")
        if not isinstance(force, str) or not force:
            raise ValueError("force must be a non-empty string")
        if not isinstance(technology, str) or not technology:
            raise ValueError("technology must be a non-empty string")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if getattr(self, "_research_bundle_supported", None) is False:
            return None
        payload = {
            "surface": surface,
            "force": force,
            "technology": technology,
            "request_id": uuid.uuid4().hex,
            "inline": True,
        }
        body = json.dumps(payload, separators=(",", ":"))
        command = self._mod_command("research_bundle", f" {body}")
        try:
            result = self._run_inline(command)
        except InlineProtocolUnsupported:
            self._research_bundle_supported = False
            return None
        except BridgeError as error:
            if "unknown command" in str(error).lower():
                self._research_bundle_supported = False
                return None
            raise
        self._research_bundle_supported = True
        if getattr(self, "_inline_supported", None) is None:
            self._inline_supported = True
        if result.get("ok") is False:
            raise BridgeError(str(result.get("error") or "research_bundle failed"))
        required = ("research", "science", "options", "capacity")
        if any(not isinstance(result.get(key), dict) for key in required):
            raise BridgeError("research_bundle returned an incomplete payload")
        return {key: result[key] for key in required}

    @staticmethod
    def load_json(path: Path | str | dict) -> dict:
        return load_json(path)


def load_json(path: Path | str | dict) -> dict:
    if isinstance(path, dict):
        return path
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)
