# jcc-ai-agent

AI 玩《金铲铲之战》研究项目：手机投屏/ADB 取帧 → 本地识别 → 决策引擎 → 操作执行。

## 边界

- 全自动模式仅用于人机、自定义对局与技术研究验证。
- 排位对局只使用提示模式（电脑识别提醒、玩家自己操作）。
- 不读取游戏内存、不注入、不抓包；只处理屏幕画面。

## 路线

1. **Phase 1 识别验证**：ADB 取帧测速、截图存档、区域标定、OCR 读金币/等级/回合。
2. **Phase 2 决策引擎**：单阵容规则状态机（升人口/搜牌停手/装备/海克斯），低频决策可接云端大模型。
3. **Phase 3 站位优化**：启发式站位 → 简化战斗模拟 + 候选站位搜索。

背景与可行性分析见 `docs/PLAN.md`。

## 快速开始（macOS）

```bash
brew install android-platform-tools   # 提供 adb
bash scripts/setup_macos.sh
.venv/bin/python -m jcc_agent capture --out calibration/shot1.png
.venv/bin/python -m jcc_agent benchmark --frames 20
```

## 快速开始（Windows）

```powershell
# 1. 手机开启 USB 调试，USB 连接电脑，确认 adb 能看到设备
adb devices

# 2. 安装依赖
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 3. 环境检查
.venv\Scripts\python -m jcc_agent doctor

# 4. 截一张图存档（打一局人机时多截几张，用于标定）
.venv\Scripts\python -m jcc_agent capture --out calibration/shot1.png

# 5. 取帧测速
.venv\Scripts\python -m jcc_agent benchmark --frames 20
```

运行前把 `src` 加入 `PYTHONPATH`，或执行 `pip install -e .`。

## 目录

- `src/jcc_agent/` 核心代码（取帧、标定、OCR、状态、决策、执行器）
- `calibration/` 标定截图与区域配置
- `docs/PLAN.md` 项目计划与架构
- `tests/` 单元测试
