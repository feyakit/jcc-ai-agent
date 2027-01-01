from jcc_agent.positioning import (
    evaluate,
    exhaustive_small,
    heuristic_positions,
    search_positions,
)
from jcc_agent.simulator import SimUnit, hex_dist, simulate


def test_stronger_team_wins():
    ours = [SimUnit("a", 0, 0, 3, hp=2000, dps=300)]
    enemy = [SimUnit("b", 1, 7, 3, hp=500, dps=50)]
    assert simulate(ours + enemy)["winner"] == 0


def test_odd_r_hex_distance():
    # Even row (0, 3) is adjacent to (1, 2) and (1, 3), but distance 2 from (1, 4).
    center = SimUnit("c", 0, 0, 3)
    assert hex_dist(center, SimUnit("n1", 1, 1, 2)) == 1
    assert hex_dist(center, SimUnit("n2", 1, 1, 3)) == 1
    assert hex_dist(center, SimUnit("far", 1, 1, 4)) == 2
    # Odd row (1, 3) is adjacent to (2, 3) and (2, 4), but distance 2 from (2, 2).
    odd = SimUnit("o", 0, 1, 3)
    assert hex_dist(odd, SimUnit("n3", 1, 2, 3)) == 1
    assert hex_dist(odd, SimUnit("n4", 1, 2, 4)) == 1
    assert hex_dist(odd, SimUnit("far2", 1, 2, 2)) == 2


def test_symmetric_timeout_is_draw():
    ours = [SimUnit("a", 0, 0, 3, hp=5000, dps=1)]
    enemy = [SimUnit("b", 1, 1, 3, hp=5000, dps=1)]
    res = simulate(ours + enemy, max_ticks=50)
    assert res["winner"] is None


def test_heuristic_unique_cells_and_large_roster():
    pos = heuristic_positions(["tank", "carry", "support", "flex", "carry"])
    assert len(set(pos)) == 5
    assert pos[0][0] == 0          # tank front
    assert pos[1][0] >= 2          # carry back

    pos_big = heuristic_positions(["flex"] * 24)
    assert len(pos_big) == 24 and len(set(pos_big)) == 24


def test_loss_gradient_prefers_more_enemy_damage():
    # Both lose, but high DPS deals more damage before dying.
    weak_low = [SimUnit("a", 0, 0, 3, hp=300, dps=10)]
    weak_high = [SimUnit("a", 0, 0, 3, hp=300, dps=250)]
    boss = [SimUnit("boss", 1, 1, 3, hp=2000, dps=200)]
    assert evaluate(weak_high, boss) > evaluate(weak_low, boss)
    assert evaluate(weak_high, boss) < 1.0


def test_search_not_worse_than_start_and_empty_safe():
    ours = [SimUnit("tank", 0, 0, 3, hp=2000, dps=60),
            SimUnit("carry", 0, 3, 0, hp=800, dps=200, attack_range=4)]
    enemy = [SimUnit(f"e{i}", 1, 7, 2 + i, hp=1000, dps=100) for i in range(3)]
    _, score = search_positions(ours, enemy, iterations=300)
    assert score >= evaluate(ours, enemy)

    empty_pos, _ = search_positions([], enemy, iterations=10)
    assert empty_pos == []
    ex_pos, _ = exhaustive_small([], enemy)
    assert ex_pos == []

