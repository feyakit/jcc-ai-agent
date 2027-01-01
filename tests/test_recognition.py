import cv2
import numpy as np

from jcc_agent import ocr
from jcc_agent.recognition import TemplateLibrary, board_cells, extract_template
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


def test_color_and_variant_template_matching(tmp_path):
    rng = np.random.default_rng(7)
    base = rng.integers(40, 200, (36, 36), dtype=np.uint8)
    blue_tpl = np.zeros((36, 36, 3), dtype=np.uint8)
    blue_tpl[:, :, 0] = base
    red_tpl = np.zeros((36, 36, 3), dtype=np.uint8)
    red_tpl[:, :, 2] = base

    cv2.imwrite(str(tmp_path / "蓝卡.png"), blue_tpl)
    (tmp_path / "红卡").mkdir()
    cv2.imwrite(str(tmp_path / "红卡" / "variant1.png"), red_tpl)
    cv2.imwrite(str(tmp_path / "蓝卡__2.png"), blue_tpl)

    lib = TemplateLibrary(tmp_path)
    assert len(lib) == 2

    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    frame[20:56, 30:66] = red_tpl
    name, score = lib.match(frame)
    assert name == "红卡" and score > 0.99


def test_oversized_template_and_extract(tmp_path):
    rng = np.random.default_rng(2)
    tpl = rng.integers(0, 255, (80, 80, 3), dtype=np.uint8)
    cv2.imwrite(str(tmp_path / "big.png"), tpl)
    lib = TemplateLibrary(tmp_path)
    small = cv2.resize(tpl, (40, 40), interpolation=cv2.INTER_AREA)
    name, score = lib.match(small)
    assert name == "big" and score > 0.9

    out = extract_template(tpl, Region(0.1, 0.1, 0.9, 0.9), tmp_path / "sub" / "crop.png")
    assert out.exists()


def test_board_cells_count_and_uniform_width():
    frame = np.zeros((1000, 2000, 3), dtype=np.uint8)
    cells = board_cells(frame, Region(0.1, 0.1, 0.9, 0.6))
    assert len(cells) == 28
    widths = [c.shape[1] for _, _, c in cells]
    assert max(widths) - min(widths) <= 2


def test_ocr_parsing_and_preprocessing():
    assert ocr.parse_int("Lv.7 12/36", min_val=1, max_val=10) == 7
    assert ocr.parse_int("68 / 100", min_val=0, max_val=100) == 68
    assert ocr.parse_int("999", min_val=1, max_val=10) is None
    assert ocr.parse_int("no digits") is None
    assert ocr.parse_round("回合 4 - 1") == "4-1"
    assert ocr.parse_round("3_5") == "3-5"
    assert ocr.parse_round("2.3") == "2-3"

    tiny = np.zeros((16, 30, 3), dtype=np.uint8)
    pre = ocr.preprocess_crop(tiny, min_height=48, pad=8)
    assert pre.shape[0] == 48 + 16
    assert ocr.read_text(np.zeros((0, 0, 3), dtype=np.uint8)) == ""

