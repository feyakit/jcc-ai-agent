import json

from jcc_agent import ai, data


def _fake_html(rows):
    payload = json.dumps(rows, ensure_ascii=False).replace('"', '\\"')
    return f'self.__next_f.push([1,"{{\\"initialRows\\":{payload}}}"])'


def test_parse_initial_rows():
    rows = [{"name": "琴女17", "avgPlacement": 3.58}]
    assert data.parse_initial_rows(_fake_html(rows)) == rows


def test_comp_to_config_and_augment_pick():
    d = {
        "comps": [{"name": "测试阵容", "avgPlacement": 4.0,
                   "heroes": [{"heroId": "1", "heroName": "霞", "price": 4,
                               "isCarry": True, "isCore": True,
                               "heroStarNum": None}],
                   "equips": [{"heroId": "1", "equipId": "9"}]}],
        "equips": [{"equipId": 9, "name": "无尽之刃"}],
        "hexes": [{"name": "好海克斯", "avgPlacement": 3.9, "roundStats": []},
                  {"name": "差海克斯", "avgPlacement": 5.1, "roundStats": []}],
    }
    cfg = data.comp_to_config(d["comps"][0], d)
    assert cfg.units[0].name == "霞"
    assert cfg.units[0].core and cfg.units[0].items == ["无尽之刃"]
    assert data.pick_augment_by_data(["差海克斯", "好海克斯"], d) == 1


def test_ai_unconfigured(monkeypatch):
    monkeypatch.delenv("JCC_AI_API_KEY", raising=False)
    assert not ai.configured()
    try:
        ai.chat("hi")
        raise AssertionError("should raise")
    except ai.AIUnavailable:
        pass
