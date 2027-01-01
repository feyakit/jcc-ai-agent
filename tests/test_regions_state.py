import numpy as np

from jcc_agent.regions import Region, load_regions
from jcc_agent.state import GameState


def test_region_crop_and_center():
    frame = np.zeros((1000, 2000, 3), dtype=np.uint8)
    r = Region(0.1, 0.2, 0.3, 0.6)
    assert r.crop(frame).shape == (400, 400, 3)
    assert r.center_px(frame) == (400, 400)


def test_default_regions_present():
    regions = load_regions(None)
    for key in ("gold", "level", "round", "shop_0", "shop_4"):
        assert key in regions


def test_stage_parsing():
    assert GameState(round_text="4-1").stage == 4
    assert GameState(round_text="").stage is None
