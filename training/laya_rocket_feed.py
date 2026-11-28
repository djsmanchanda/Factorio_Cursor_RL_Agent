# Path: training/laya_rocket_feed.py | Purpose: Expose surveyed physical rocket-feed operations to the Laya chooser.
from orchestrator.material_reservations import plan_material_bill


def add_rocket_feed_options(menu, observation):
    """Offer ready sites and keep the surveyed blockers visible to the decision layer."""
    rows = []
    need_id = "space:rocket-part"
    options = []
    for row in observation["silos"]:
        rows.append({k: v for k, v in row.items() if k not in {"plan", "selection", "feeds"}})
        if row["code"] != "rocket_feed_available":
            continue
        silo = row["unit"]
        option_id = f"op.rocket_feed.{silo}"
        options.append(option_id)
        menu["options"].append({
            "option_id": option_id, "family": "rocket_feed", "product": "rocket-part",
            "need_id": need_id, "summary": f"build the surveyed direct inserter feeds for silo {silo}'s first rocket part",
            "params": {"silo_unit": silo, "selection": row["selection"]},
            "bill": plan_material_bill(row["plan"]),
            "features": {"goal_need": True, "bill_known": True, "physical_feed": True},
            "operation_preview": {"feeds": row["feeds"], "missing": row["missing"]},
        })
    if options:
        menu["needs"].append({"need_id": need_id, "condition": "available", "options": options})
    return {**observation, "silos": rows}


def add_platform_launch_options(menu, observation):
    """Only offer a native launch with its complete rocket and isolated starter cargo."""
    need_id = "space:starter-platform"
    options = []
    for row in observation["silos"]:
        if row["code"] != "platform_launch_available":
            continue
        silo = row["unit"]
        option_id = f"op.platform_starter_launch.{silo}"
        options.append(option_id)
        menu["options"].append({
            "option_id": option_id, "family": "platform_starter_launch",
            "product": "space-platform-starter-pack", "need_id": need_id,
            "summary": f"launch the loaded starter pack in silo {silo} to found the first platform",
            "params": {"silo_unit": silo},
            "features": {"goal_need": True, "rocket_ready": True, "starter_pack_loaded": True},
        })
    if options:
        menu["needs"].append({"need_id": need_id, "condition": "available", "options": options})
