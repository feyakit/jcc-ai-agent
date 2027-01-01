import json

from jcc_agent import ai, data


def _fake_html(rows):
    payload = json.dumps(rows, ensure_ascii=False).replace('"', '\\"')
    return f'self.__next_f.push([1,"{{\\"initialRows\\":{payload}}}"])'


def test_parse_initial_rows():
    rows = [{"name": "琴女17", "avgPlacement": 3.58}]
    assert data.parse_initial_rows(_fake_html(rows)) == rows

    # Trailing HTML with emojis and invalid JS escapes must not crash parsing.
    noisy = _fake_html(rows) + '<script>const s = "🚀 \\xZZ 后面中文";</script>'
    assert data.parse_initial_rows(noisy) == rows

    # Direct unescaped JSON payload (e.g. __NEXT_DATA__) also works.
    direct = '{"props":{"initialRows":' + json.dumps(rows, ensure_ascii=False) + '}}'
    assert data.parse_initial_rows(direct) == rows


def test_comp_to_config_and_augment_pick():
    d = {
        "comps": [{"name": "测试阵容", "avgPlacement": 4.0,
                   "heroes": [
                       {"heroId": "1", "heroName": "霞", "price": 4,
                        "isCarry": True, "isCore": True, "heroStarNum": None},
                       {"heroId": "2", "heroName": "蒙多医生", "price": 5,
                        "isCarry": False, "isCore": False, "heroStarNum": 2},
                       {"heroId": "2", "heroName": "蒙多医生", "price": 5,
                        "isCarry": False, "isCore": False, "heroStarNum": 2},
                   ],
                   "equips": [
                       {"heroId": "1", "equipId": "9"},
                       {"heroId": "2", "equipId": "10"},
                       {"heroId": "2", "equipId": "11"},
                   ]}],
        "equips": [
            {"equipId": 9, "name": "无尽之刃"},
            {"equipId": 10, "name": "狂徒铠甲"},
            {"equipId": 11, "name": "石像鬼石板甲"},
        ],
        "hexes": [{"name": "好海克斯", "avgPlacement": 3.9, "roundStats": []},
                  {"name": "差海克斯", "avgPlacement": 5.1, "roundStats": []}],
    }
    cfg = data.comp_to_config(d["comps"][0], d)
    assert len(cfg.units) == 2  # deduplicated
    assert cfg.units[0].name == "霞" and cfg.units[0].role == "carry"
    assert cfg.units[0].core and cfg.units[0].items == ["无尽之刃"]
    assert cfg.units[1].name == "蒙多医生" and cfg.units[1].role == "tank"
    assert cfg.units[1].core  # main tank with 2+ tank items promoted to core
    assert data.pick_augment_by_data(["差海克斯", " 好海克斯 "], d) == 1
    assert data.pick_augment_by_data([], d) == -1


def test_reroll_comp_level_plan_inference():
    d = {
        "comps": [{"name": "赌狗阵容", "heroes": [
            {"heroId": "1", "heroName": "低费主C", "price": 2, "isCarry": True, "isCore": True}
        ], "equips": []}],
        "equips": [],
        "hexes": [],
    }
    cfg = data.comp_to_config(d["comps"][0], d)
    assert cfg.level_plan["3"] == [6, 50]


def test_ai_unconfigured_and_replay_summary(monkeypatch, tmp_path):
    monkeypatch.delenv("JCC_AI_API_KEY", raising=False)
    assert not ai.configured()
    info = ai.config_summary()
    assert info["configured"] is False and "model" in info
    try:
        ai.chat("hi")
        raise AssertionError("should raise")
    except ai.AIUnavailable:
        pass

    replay = tmp_path / "replay.jsonl"
    records = [
        {"ts": 1.0, "state": {"gold": 32, "level": 6, "hp": 80, "round_text": "3-2"},
         "actions": [{"kind": "buy", "slot": 0, "reason": "买主C"}]},
        {"ts": 2.0, "state": {"gold": 28, "level": 6, "hp": 72, "round_text": "3-3"},
         "actions": [{"kind": "hold", "slot": None, "reason": "存钱"}]},
    ]
    replay.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
                      encoding="utf-8")
    summary = ai.summarize_replay(replay)
    assert "总记录帧数: 2" in summary
    assert "3-2 -> 3-3" in summary
    assert "buy" in summary

