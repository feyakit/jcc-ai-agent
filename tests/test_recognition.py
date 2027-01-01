import cv2
import numpy as np

from jcc_agent.recognition import TemplateLibrary, board_cells
from jcc_agent.regions import Region


def test_template_match(tmp_path):
    rng = np.random.default_rng(0)
    tpl = rng.integers(0, 255, (40, 40), dtype=np.uint8)
    cv2.imwrite(str(tmp_path / "unit_a.png"), tpl)
    frame = np.zeros((200, 200, 3), dtype=np.uint8)
    frame[50:90, 60:100] = cv2.cvtColor(tpl, cv2.COLOR_GRAY2BGR)
    lib = TemplateLibrary(tmp_path)
    name, score = lib.match(frame)
    assert name == "unit_a" and score > 0.99


def test_board_cells_count():
    frame = np.zeros((1000, 2000, 3), dtype=np.uint8)
    cells = board_cells(frame, Region(0.1, 0.1, 0.9, 0.6))
    assert len(cells) == 28
