# Path: tests/support/oil_cell.py | Purpose: Stub the world around the real oil-cell transaction planner.

from orchestrator import stage_chemical


def stub_oil_cell_world(monkeypatch, routed) -> None:
    """Drive ensure_oil_cell with routing captured instead of executed."""
    monkeypatch.setattr(stage_chemical, "_existing_outputs", lambda *_a: None)
    monkeypatch.setattr(
        stage_chemical.live_base, "nearest_resource",
        lambda *_a: ((-268.5, -98.5), 1_000_000),
    )
    monkeypatch.setattr(
        stage_chemical, "_find_oil_cell_site", lambda *_a: (-258.0, -108.0),
    )
    monkeypatch.setattr(
        stage_chemical, "ensure_coal_mine", lambda *_a, **_k: (-340.0, 20.0),
    )
    monkeypatch.setattr(stage_chemical, "_service_reserved_coal_mine", lambda *_a: None)
    monkeypatch.setattr(
        stage_chemical, "_find_plastic_site", lambda *_a: (-305.0, -45.0),
    )
    monkeypatch.setattr(
        stage_chemical.chemical_survey, "nearest_offshore_pump_site",
        lambda *_a: {
            "position": (-97.5, 15.5), "output": (-98, 14),
            "resource": "water", "direction": "south",
        },
    )
    monkeypatch.setattr(
        stage_chemical, "_crude_patch_tiles",
        lambda *_a: [(-260.0, -95.0), (-250.0, -85.0)],
    )
    monkeypatch.setattr(stage_chemical.live_base, "occupied_tiles", lambda *_a, **_k: set())
    monkeypatch.setattr(stage_chemical.live_base, "water_tiles", lambda *_a, **_k: set())
    def _capture(source, targets, fluid, **kwargs):
        routed.append({
            "source": source, "targets": list(targets), "fluid": fluid,
            "foreign": list(kwargs.get("foreign", ())),
        })
        return {"phases": [{"name": "fluid", "actions": []}]}, [], False
    monkeypatch.setattr(stage_chemical, "_route_oil_fluid_link", _capture)
    monkeypatch.setattr(
        stage_chemical, "preflight_ingredient_transport",
        lambda *_a, **_k: ([], "transport-belt"),
    )
    monkeypatch.setattr(
        stage_chemical, "_submit_oil_cell_packets", lambda *_a, **_k: None,
    )
    monkeypatch.setattr(stage_chemical, "_connect_oil_cell_power", lambda *_a: None)
    monkeypatch.setattr(stage_chemical, "_diagnose_machines", lambda *_a, **_k: [])
    monkeypatch.setattr(
        stage_chemical, "ensure_logistic_coverage", lambda *_a, **_k: False,
    )
