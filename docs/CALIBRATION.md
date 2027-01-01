# 标定指南

识别准确率决定项目成败，标定分三步：

## 1. 截样本图

手机开 USB 调试连电脑，进人机对局，在不同阶段各截一张：

```bash
.venv/bin/python -m jcc_agent capture --out calibration/shot_2_1.png
.venv/bin/python -m jcc_agent capture --out calibration/shot_4_1.png
.venv/bin/python -m jcc_agent capture --out calibration/shot_shop.png
```

## 2. 核对区域

```bash
.venv/bin/python -m jcc_agent grid calibration/shot_4_1.png
```

打开 `calibration/grid.png`，看绿框是否框住金币、等级、回合、商店五格。
不对就改 `calibration/regions.json`（归一化坐标 0–1，格式见
`src/jcc_agent/regions.py` 的 DEFAULT_REGIONS），改完重跑 grid 直到对齐。

## 3. 建棋子模板库

从截图里裁出商店棋子头像，存为 `calibration/templates/<棋子名>.png`，
名字要和阵容配置 `config/comp.example.json` 里的 `name` 一致。
模板越多、越清晰，商店识别越准；认不出的格子返回 None，不会乱买。

## 4. 验证

```bash
.venv/bin/python -m jcc_agent benchmark --frames 20   # 取帧速度
.venv/bin/python -m jcc_agent watch --rounds 10       # OCR 读数是否稳定
.venv/bin/python -m jcc_agent run --mode hint         # 提示是否合理
```

watch 读数与画面一致率目标 >98%，达不到先修标定，不要急着开自动。
