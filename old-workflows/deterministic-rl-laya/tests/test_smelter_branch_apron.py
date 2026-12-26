# Path: tests/test_smelter_branch_apron.py | Purpose: Keep fresh smelters on a plate-trunk outlet off that trunk's next branch.
import pytest

from orchestrator import foundation_plate_trunks as trunks, science_feedstocks as feed

pytestmark = [pytest.mark.deterministic, pytest.mark.live_regression]

# Live W7 trunk 151 (terminal 902377): iron outlet heading south; the steel furnace landed east.
OUTLET = (189.5, 21.5, 'south')
NEXT_BRANCH = {(191, 20), (191, 21), (192, 20), (193, 20), (192, 21), (192, 22)}  # next splitter, continuation and outlet approach
ACTIVE_FEED = {(189, 21)}  # The parent's outlet is already installed.
SOUTH_BLOCKED = {(189, 26): 'transport-belt'}


def parent(*, foundation=True):
    return dict(foundation=foundation, item='iron-plate', consumer='engine-unit/steel-plate',
                endpoint=list(OUTLET), plan=feed._plan([]))


def choose(monkeypatch, parents, reserved):
    monkeypatch.setattr(feed, '_placeable', lambda *_: True)
    monkeypatch.setattr(feed, '_has_source_power_site', lambda *_: True)
    reserved = dict(reserved)
    for tile, name in feed._foundation_branch_reservations(object(), parents).items():
        reserved.setdefault(tile, name)
    return feed._choose_manifest(None, 'steel-plate', 'engine-unit', (0, 0), parents, reserved)


def test_fresh_smelter_skips_next_branch_apron_but_keeps_active_feed(monkeypatch):
    monkeypatch.setattr(trunks, 'reserved_branch_tiles', lambda *_: set())
    assert choose(monkeypatch, {'iron-plate': parent()}, SOUTH_BLOCKED)['centre'] == [192.5, 22.5]

    monkeypatch.setattr(trunks, 'reserved_branch_tiles', lambda *_: NEXT_BRANCH | ACTIVE_FEED)
    claims = feed._foundation_branch_reservations(object(), {'iron-plate': parent()})
    assert claims.keys() == NEXT_BRANCH | ACTIVE_FEED
    m = choose(monkeypatch, {'iron-plate': parent()}, SOUTH_BLOCKED)
    assert m['centre'] == [186.5, 22.5]
    tiles = set().union(*map(feed.entity_footprint_tiles, feed._site_placements(m)))
    assert not tiles & NEXT_BRANCH
    assert (189, 22) in tiles  # the intake still extends the active outlet


def test_no_alternative_cell_waits_instead_of_taking_the_branch(monkeypatch):
    monkeypatch.setattr(trunks, 'reserved_branch_tiles', lambda *_: NEXT_BRANCH | ACTIVE_FEED)
    with pytest.raises(feed.StuckError) as fail:
        choose(monkeypatch, {'iron-plate': parent()}, {**SOUTH_BLOCKED, (186, 22): 'transport-belt'})
    assert fail.value.code == 'science_source_site_wait'


def test_other_branch_claim_in_front_of_active_outlet_is_preserved(monkeypatch):
    monkeypatch.setattr(trunks, 'reserved_branch_tiles', lambda *_: {(189, 22)})
    with pytest.raises(feed.StuckError) as fail:
        choose(monkeypatch, {'iron-plate': parent()}, {})
    assert fail.value.code == 'science_source_site_wait'


def test_ordinary_parent_ignores_trunk_reservations(monkeypatch):
    monkeypatch.setattr(trunks, 'reserved_branch_tiles', lambda *_: pytest.fail('read trunk claims'))
    assert feed._foundation_branch_reservations(object(), {'iron-plate': parent(foundation=False)}) == {}
    assert choose(monkeypatch, {'iron-plate': parent(foundation=False)}, SOUTH_BLOCKED)['centre'] == [192.5, 22.5]
