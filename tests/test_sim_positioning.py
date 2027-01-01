from jcc_agent.positioning import heuristic_positions, search_positions
from jcc_agent.simulator import SimUnit, simulate


def test_stronger_team_wins():
    ours = [SimUnit("a", 0, 0, 3, hp=2000, dps=300)]
    enemy = [SimUnit("b", 1, 7, 3, hp=500, dps=50)]
    assert simulate(ours + enemy)["winner"] == 0


def test_heuristic_unique_cells():
    pos = heuristic_positions(["tank", "carry", "support", "flex", "carry"])
    assert len(set(pos)) == 5
    assert pos[0][0] == 0          # tank front
    assert pos[1][0] >= 2          # carry back


def test_search_not_worse_than_start():
    ours = [SimUnit("tank", 0, 0, 3, hp=2000, dps=60),
            SimUnit("carry", 0, 3, 0, hp=800, dps=200, attack_range=4)]
    enemy = [SimUnit(f"e{i}", 1, 7, 2 + i, hp=1000, dps=100) for i in range(3)]
    _, score = search_positions(ours, enemy, iterations=300)
    from jcc_agent.positioning import evaluate
    assert score >= evaluate(ours, enemy)
