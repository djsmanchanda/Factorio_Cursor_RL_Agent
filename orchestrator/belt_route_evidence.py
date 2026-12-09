# Path: orchestrator/belt_route_evidence.py | Purpose: Retain and replay the exact inputs of a bounded belt search.
import base64
import hashlib
import json
import zlib
from dataclasses import asdict

from planners.belt_bridge import plan_belt_route
from planners.transport_occupancy import Occupant, OccupantIdentity, RouteOccupancy


SEARCH_LIMIT_FACT = "belt_route_search_limit"
_MAX_TILE_MEMBERSHIPS = 80_000
_MAX_RAW_BYTES = 8 * 1024 * 1024
_MAX_COMPRESSED_BYTES = 96 * 1024


def search_limit_fact(surface, source, destination, attempt, parameters, occupancy, detail):
    """Keep the complete ordered planner input or an explicit over-limit marker."""
    fact = {
        "version": 1, "surface": surface, "source": source, "destination": destination,
        "attempt": attempt, "parameters": parameters, "detail": detail,
        "occupant_count": len(occupancy.occupants), "capture": "over_limit",
    }
    if sum(len(o.tiles) for o in occupancy.occupants) > _MAX_TILE_MEMBERSHIPS:
        return fact
    rows = [
        {
            "category": o.category, "tiles": sorted(o.tiles), "name": o.name,
            "direction": o.direction, "underground_type": o.underground_type,
            "identity": asdict(o.identity) if o.identity is not None else None,
            "allowed_entities": sorted(o.allowed_entities),
        }
        for o in occupancy.occupants
    ]
    raw = json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()
    if len(raw) > _MAX_RAW_BYTES:
        return fact
    compressed = zlib.compress(raw)
    if len(compressed) > _MAX_COMPRESSED_BYTES:
        return fact
    return {**fact, "capture": "exact", "occupancy_sha256": hashlib.sha256(raw).hexdigest(),
            "occupancy_zlib_base64": base64.b64encode(compressed).decode("ascii")}


def decode_occupancy(fact):
    """Rebuild the typed snapshot, preserving footprint multiplicity and order."""
    if (fact.get("kind"), fact.get("version"), fact.get("capture")) != (SEARCH_LIMIT_FACT, 1, "exact"):
        raise ValueError("Exact belt route evidence is unavailable")
    encoded = fact["occupancy_zlib_base64"]
    if len(encoded) > 4 * ((_MAX_COMPRESSED_BYTES + 2) // 3):
        raise ValueError("Belt route evidence exceeds its compressed byte limit")
    compressed = base64.b64decode(encoded, validate=True)
    if len(compressed) > _MAX_COMPRESSED_BYTES:
        raise ValueError("Belt route evidence exceeds its compressed byte limit")
    inflater = zlib.decompressobj()
    raw = inflater.decompress(compressed, _MAX_RAW_BYTES + 1)
    if len(raw) > _MAX_RAW_BYTES or not inflater.eof or inflater.unused_data:
        raise ValueError("Invalid belt route occupancy payload")
    if hashlib.sha256(raw).hexdigest() != fact["occupancy_sha256"]:
        raise ValueError("Belt route occupancy digest mismatch")
    rows = json.loads(raw)
    if len(rows) != fact["occupant_count"]:
        raise ValueError("Belt route occupant count mismatch")
    return RouteOccupancy(tuple(
        Occupant(
            category=row["category"], tiles=frozenset(map(tuple, row["tiles"])), name=row["name"],
            direction=row["direction"], underground_type=row["underground_type"],
            identity=OccupantIdentity(**row["identity"]) if row["identity"] is not None else None,
            allowed_entities=frozenset(row["allowed_entities"]),
        )
        for row in rows
    ))


def replay_search_limit(fact):
    """Rerun the captured search offline with the source revision's planner."""
    parameters = {**fact["parameters"], "fresh_route_bounds": tuple(fact["parameters"]["fresh_route_bounds"])}
    return plan_belt_route(tuple(fact["source"]), tuple(fact["destination"]),
                           occupancy=decode_occupancy(fact), **parameters)
