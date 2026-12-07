# Path: tools/victory_engine_probe.py | Purpose: Capture real-engine victory survey replies on scratch worlds as replay fixtures.
"""Drive throw-away headless Factorio worlds through the native victory paths and record survey replies.

Every world is created fresh under ``--work-dir`` with only the engine's shipped mods; nothing reads or
writes a real base, cohort world or installed mod set. Each step's reply is the exact output of
``victory_progress.survey_lua`` (the observer's read), so the fixture replays what a live run would see.

Scenarios: ``space-age`` (silo research, platform, rocket launch, platform at solar-system-edge, then the
saved world reloaded as preexisting progress), ``space-age-no-victory`` (``set_no_victory`` before the
edge) and ``base`` (Space Age disabled: the first rocket launch is the silo-script victory).
"""
from __future__ import annotations

import argparse
import json
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orchestrator import live_base  # noqa: E402
from orchestrator.victory_progress import survey_lua  # noqa: E402
from tools.rcon_client import RconClient  # noqa: E402

SHIPPED = ("base", "elevated-rails", "quality", "recycler", "space-age")
SILO_AT = (60, 60)

# Build a powered rocket silo with every part inserted (rocket assembly and launch stay native).
BUILD_SILO = (
    "local s=game.surfaces.nauvis;s.request_to_generate_chunks({60,60},2);s.force_generate_chunk_requests();"
    "for _,e in pairs(s.find_entities_filtered{area={{40,40},{80,80}},type={'tree','simple-entity','resource','fish','cliff'}}) "
    "do e.destroy() end;local t={};for x=40,80 do for y=40,80 do t[#t+1]={name='refined-concrete',position={x,y}} end end;"
    "s.set_tiles(t);local silo=s.create_entity{name='rocket-silo',position={60,60},force='player'};"
    "s.create_entity{name='electric-energy-interface',position={50,50},force='player'};"
    "s.create_entity{name='substation',position={52,52},force='player'};"
    "s.create_entity{name='substation',position={56,58},force='player'};"
    "silo.rocket_parts=silo.prototype.rocket_parts_required;rcon.print(silo.valid)"
)
SILO_STATUS = ("local silo=game.surfaces.nauvis.find_entities_filtered{name='rocket-silo'}[1];"
               "local n={};for k,v in pairs(defines.rocket_silo_status) do n[v]=k end;"
               "rcon.print(n[silo.rocket_silo_status]..' '..game.forces.player.rockets_launched)")
NEW_PLATFORM = ("local p=game.forces.player.create_space_platform{name='victory-probe',planet='nauvis',"
                "starter_pack='space-platform-starter-pack'};p.apply_starter_pack();rcon.print(p.index)")
TO_EDGE = ("local p;for _,x in pairs(game.forces.player.platforms) do p=x end;"
           "p.space_location='solar-system-edge';p.paused=false;rcon.print(p.state)")


class World:
    """One scratch headless server; ``close`` stops it."""

    def __init__(self, runtime: Path, root: Path, mods: tuple[str, ...], game_port: int, rcon_port: int) -> None:
        self.runtime, self.root, self.rcon_port = runtime, root, rcon_port
        (root / "mods").mkdir(parents=True, exist_ok=True)
        (root / "config.ini").write_text(f"[path]\nread-data={runtime / 'data'}\nwrite-data={root}\n")
        (root / "mods" / "mod-list.json").write_text(json.dumps(
            {"mods": [{"name": name, "enabled": name in mods} for name in SHIPPED]}))
        settings = json.loads((runtime / "data" / "server-settings.example.json").read_text())
        settings.update(name="victory-probe", description="scratch", visibility={"public": False, "lan": False},
                        require_user_verification=False, auto_pause=False, autosave_interval=0)
        (root / "server-settings.json").write_text(json.dumps(settings))
        self.password = secrets.token_hex(12)
        self.game_port = game_port
        self.process: subprocess.Popen | None = None
        self.client: RconClient | None = None

    def _factorio(self, *args: str) -> list[str]:
        return [str(self.runtime / "bin" / "x64" / "factorio"), "--config", str(self.root / "config.ini"),
                "--mod-directory", str(self.root / "mods"), *args]

    def create(self, save: Path) -> None:
        subprocess.run(self._factorio("--create", str(save)), cwd=self.root, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)

    def start(self, save: Path) -> None:
        log = (self.root / "server.log").open("a")
        self.process = subprocess.Popen(self._factorio(
            "--start-server", str(save), "--server-settings", str(self.root / "server-settings.json"),
            "--port", str(self.game_port), "--bind", "127.0.0.1",
            "--rcon-bind", f"127.0.0.1:{self.rcon_port}", "--rcon-password", self.password),
            cwd=self.root, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 120
        while True:
            try:
                self.client = RconClient("127.0.0.1", self.rcon_port, self.password)
                break
            except OSError:
                if self.process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(f"server did not open RCON; see {self.root / 'server.log'}")
                time.sleep(0.5)
        self.lua("rcon.print(1)")  # The first console command only arms the achievement warning.

    def lua(self, chunk: str) -> str:
        return live_base.run_silent_command(self.client, chunk).strip()

    def survey(self) -> dict:
        return json.loads(self.lua(survey_lua("player")))

    def launch(self) -> None:
        assert self.lua(BUILD_SILO) == "true"
        deadline = time.monotonic() + 120
        while not self.lua(SILO_STATUS).startswith("rocket_ready"):
            if time.monotonic() > deadline:
                raise RuntimeError("rocket never became ready")
            time.sleep(1)
        self.lua("game.surfaces.nauvis.find_entities_filtered{name='rocket-silo'}[1].launch_rocket()")
        while not self.lua(SILO_STATUS).endswith(" 1"):
            if time.monotonic() > deadline:
                raise RuntimeError("launch never counted")
            time.sleep(1)

    def close(self) -> None:
        if self.client is not None:
            self.client.close()
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=60)

    def version(self) -> str | None:
        match = re.search(r"Factorio (\S+ \(build \d+[^)]*\))", (self.root / "server.log").read_text())
        return match.group(1) if match else None


def _space_age(world: World, save: Path) -> list[dict]:
    steps = [{"step": "fresh_world", "reply": world.survey()}]
    world.lua("game.forces.player.technologies['rocket-silo'].researched=true")
    steps.append({"step": "rocket_silo_researched", "reply": world.survey()})
    world.lua(NEW_PLATFORM)
    steps.append({"step": "platform_created", "reply": world.survey()})
    world.launch()
    steps.append({"step": "rocket_launched", "reply": world.survey()})
    world.lua(TO_EDGE)
    steps.append({"step": "platform_at_solar_system_edge", "reply": world.survey()})
    world.lua(f"game.server_save({json.dumps(save.stem)})")
    deadline, size = time.monotonic() + 60, -1
    while not save.is_file() or save.stat().st_size != size:  # The save is written asynchronously.
        size = save.stat().st_size if save.is_file() else -1
        if time.monotonic() > deadline:
            raise RuntimeError(f"server save never settled: {save}")
        time.sleep(1)
    return steps


def run(runtime: Path, work: Path, game_port: int, rcon_port: int) -> dict:
    if work.exists() and any(work.iterdir()):
        raise SystemExit(f"--work-dir must be empty: {work}")
    scenarios, version = {}, None
    plans = (("space-age", SHIPPED), ("space-age-no-victory", SHIPPED), ("base", ("base",)))
    for name, mods in plans:
        world = World(runtime, work / name, mods, game_port, rcon_port)
        save = world.root / "saves" / f"{name}.zip"
        world.create(save)
        try:
            world.start(save)
            if name == "space-age":
                scenarios[name] = _space_age(world, world.root / "saves" / "victory-progress.zip")
            elif name == "space-age-no-victory":
                steps = [{"step": "fresh_world", "reply": world.survey()}]
                world.lua("remote.call('space_finish_script','set_no_victory',true)")
                world.lua(NEW_PLATFORM)
                world.lua(TO_EDGE)
                steps.append({"step": "platform_at_solar_system_edge_no_victory", "reply": world.survey()})
                scenarios[name] = steps
            else:
                steps = [{"step": "fresh_world", "reply": world.survey()}]
                world.lua("game.forces.player.technologies['rocket-silo'].researched=true")
                world.launch()
                steps.append({"step": "rocket_launched", "reply": world.survey()})
                scenarios[name] = steps
        finally:
            world.close()
            version = version or world.version()
    # Preexisting progress: the saved Space Age world, reloaded as a new run's first observation.
    world = World(runtime, work / "space-age", SHIPPED, game_port, rcon_port)
    try:
        world.start(world.root / "saves" / "victory-progress.zip")
        scenarios["space-age-reloaded"] = [{"step": "reloaded_victory_save", "reply": world.survey()}]
    finally:
        world.close()
    return {"engine": version, "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "procedure": "tools/victory_engine_probe.py on fresh scratch worlds with shipped mods only",
            "scenarios": scenarios}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runtime-root", type=Path,
                        default=Path.home() / ".local/share/factorio-rl/runtime/factorio-2.1.26")
    parser.add_argument("--work-dir", type=Path, required=True, help="empty scratch directory for the worlds")
    parser.add_argument("--game-port", type=int, required=True)
    parser.add_argument("--rcon-port", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.runtime_root.expanduser().resolve(), args.work_dir.resolve(), args.game_port, args.rcon_port)
    args.output.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    print(json.dumps({name: [step["step"] for step in steps] for name, steps in result["scenarios"].items()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
