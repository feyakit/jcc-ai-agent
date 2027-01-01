import json

import numpy as np

from jcc_agent.config import load_comp
from jcc_agent.regions import Region, load_regions, save_regions
from jcc_agent.state import GameState


def test_region_crop_and_center():
    frame = np.zeros((1000, 2000, 3), dtype=np.uint8)
    r = Region(0.1, 0.2, 0.3, 0.6)
    assert r.crop(frame).shape == (400, 400, 3)
    assert r.center_px(frame) == (400, 400)

    # Out-of-bounds region is clamped cleanly instead of slicing negatively.
    oob = Region(-0.1, 0.9, 1.2, 1.5)
    assert oob.crop(frame).shape == (100, 2000, 3)


def test_default_regions_and_partial_merge(tmp_path):
    regions = load_regions(None)
    for key in ("gold", "level", "round", "hp", "shop_0", "shop_4"):
        assert key in regions

    custom_path = tmp_path / "nested" / "regions.json"
    save_regions({"gold": Region(0.5, 0.8, 0.6, 0.9)}, custom_path)
    merged = load_regions(custom_path)
    assert merged["gold"] == Region(0.5, 0.8, 0.6, 0.9)
    assert "btn_refresh" in merged  # defaults preserved


def test_stage_and_round_parsing():
    st = GameState(round_text="4-1")
    assert st.stage == 4 and st.sub_round == 1 and st.normalized_round == "4-1"
    st_noisy = GameState(round_text=" 回合 5 _ 3 ")
    assert st_noisy.stage == 5 and st_noisy.sub_round == 3 and st_noisy.normalized_round == "5-3"
    assert GameState(round_text="").stage is None
    assert GameState(bench=["a", None, "b"] + [None] * 6).free_bench_slots == 7


def test_load_comp_ignores_unknown_fields(tmp_path):
    p = tmp_path / "comp.json"
    p.write_text(json.dumps({
        "name": "test",
        "extra_note": "ignored",
        "units": [{"name": "A", "cost": 3, "unknown_key": 123}],
    }), encoding="utf-8")
    cfg = load_comp(p)
    assert cfg.name == "test" and cfg.units[0].name == "A"
    assert cfg.level_target_for_stage(6) == (9, 0)

