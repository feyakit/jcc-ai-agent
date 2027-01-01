# jcc-ai-agent

AI 玩《金铲铲之战》研究项目：手机画面 → 本地识别 → 决策引擎 → 站位搜索 → 操作执行。

灵感来源：AlphaJCC（20M 参数模型 + 站位暴力搜索登顶国服，作者拒开源）与
ChatGPT Skydive（通用 GUI Agent 连手机实测第二名）。本项目走本地识别 +
规则决策 + 简化模拟搜索路线，验证这条链路能做到什么程度。

## 边界（先说清）

- 全自动模式仅用于**人机、自定义对局与技术研究**；排位只用提示模式（电脑提醒、玩家自己操作）。
- 不读取游戏内存、不注入、不抓包，只处理屏幕画面。
- 全自动上排位等于外挂，官方已表态严打，账号必封——不要这么用。

## 功能现状

| 模块 | 状态 |
|---|---|
| ADB 取帧 + 测速 | ✅ `capture` / `benchmark` |
| 区域标定工具 | ✅ `grid` 画框核对，归一化坐标 |
| OCR 读金币/等级/回合 | ✅ RapidOCR，`watch` 循环验证 |
| 商店/备战席棋子识别 | ✅ 模板匹配，模板库自建 |
| 单阵容决策引擎 | ✅ 买核心/凑星/阶段升人口/绝境搜牌/海克斯评分 |
| 启发式站位 | ✅ 主坦前排、主C后角、辅助中排 |
| 简化战斗模拟 + 站位搜索 | ✅ 局部搜索排名候选站位 |
| 执行器 | ✅ ADB 点击/拖拽，人手抖动，默认 dry-run |
| 主循环 + 回放日志 | ✅ hint / custom 双模式，JSONL 记录 |
| 金铲铲实时数据 | ✅ dataj.cc 阵容/装备/海克斯同步与缓存 |
| LLM AI 教练（可选） | ✅ OpenAI 兼容接口，海克斯仲裁/阵容推荐/复盘 |
| 真实对局标定 | ⏳ 待手机连机截图标定区域与模板 |
| scrcpy 低延迟取帧 | ✅ `scrcpy` / `screenrecord` + `ffmpeg` 零堆积视频流，`--backend auto` |
| 对手棋盘侦察 | ✅ 4×7 识别、镜像站位、对阵保护与同行统计，`scout` |
| 装备合成与上装 | ✅ 36 件成装配方、分支定界最优合装、3 装备/唯一件约束与选秀优先级，`items` |
| 多模式与多赛季系统 | ✅ 常规/狂暴/恭喜发财/双人 + 当前/返场赛季模板与装备别名隔离，`profile` |

## 快速开始（macOS）

```bash
brew install android-platform-tools   # 提供 adb
brew install scrcpy ffmpeg            # 可选：启用 30–70ms 低延迟视频流
git clone https://github.com/feyakit/jcc-ai-agent.git
cd jcc-ai-agent
bash scripts/setup_macos.sh           # 建 venv、装依赖、跑 doctor
```

手机开 USB 调试连 Mac（弹窗点允许；Oppo 需选“传输文件”），然后：

```bash
.venv/bin/python -m jcc_agent doctor                                  # 环境与取帧后端检查
.venv/bin/python -m jcc_agent benchmark --frames 20 --backend auto    # 取帧测速（自动选 scrcpy/raw）
.venv/bin/python -m jcc_agent capture --out calibration/shot1.png
.venv/bin/python -m jcc_agent grid calibration/shot1.png              # 核对识别区域
.venv/bin/python -m jcc_agent watch --rounds 10 --backend auto        # OCR 读数验证
.venv/bin/python -m jcc_agent demo                                    # 离线演示决策+合装+多对手站位
.venv/bin/python -m jcc_agent run --mode hint --backend auto          # 提示模式
```

Windows：`scripts/setup_windows.ps1`，命令把 `.venv/bin/` 换成 `.venv\Scripts\`。

## 多模式与多赛季支持

支持**玩法模式（`--game-mode`）**与**赛季卡池（`--season`）**正交组合：

- **内置玩法模式**：`standard`（常规）、`hyper_roll`（狂暴：20 血/无利息/禁买经验/积极搜牌）、`fortunes_favor`（恭喜发财：速 9/10 人口 + 4 散件积极合装防爆格）、`double_up`（双人：6 对手侦察 + 1 血兜底阈值）。
- **内置赛季配置**：`current`（当前主赛季）、`return_fuxing`（返场·天选福星）、`return_s6`（返场·双城之战）、`return_s9`（返场·符文大陆传奇），各自隔离棋子/装备模板库、阵容配置与旧赛季装备别名；坐标采用逐层覆盖（默认 → 全局标定 → 赛季覆盖 → 模式覆盖）。

```bash
# 查看所有模式与赛季配置 / 检查组合生效路径与规则
.venv/bin/python -m jcc_agent profile list
.venv/bin/python -m jcc_agent profile show --game-mode hyper_roll --season return_fuxing

# 为新赛季或返场赛季一键创建独立目录（profiles/seasons/<id>/）
.venv/bin/python -m jcc_agent profile init-season s14_cyber --label "S14 赛博之城"
# 为自定义娱乐玩法创建规则配置（profiles/modes/<name>/）
.venv/bin/python -m jcc_agent profile init-mode my_fun --base fortunes_favor --label "自定义恭喜发财"

# 任意命令均可组合指定 --game-mode 与 --season
.venv/bin/python -m jcc_agent run --mode hint --game-mode hyper_roll --season current --backend auto
.venv/bin/python -m jcc_agent run --mode hint --game-mode fortunes_favor --season return_fuxing
.venv/bin/python -m jcc_agent crop-template shot.png --slot shop_0 --name 亚索 --season return_fuxing
```

## 全自动（仅人机/自定义）

```bash
# dry-run：只记录动作不真点
.venv/bin/python -m jcc_agent run --mode custom --replay var/replay.jsonl
# 真执行：必须显式确认是自定义/人机研究对局
.venv/bin/python -m jcc_agent run --mode custom --live --i-confirm-custom
```

## 金铲铲数据（dataj.cc 实时）

```bash
.venv/bin/python -m jcc_agent data sync        # 同步阵容/装备/海克斯到 var/jcc-data.json
.venv/bin/python -m jcc_agent data list --top 10
.venv/bin/python -m jcc_agent data use 琴女17   # 生成 config/comp.current.json 供决策引擎用
```

## AI 在哪（说清）

每回合买牌/升人口/搜牌/合装是**本地规则引擎**，站位是**模拟器搜索**——这两处不用大模型，
因为要毫秒级、免费、确定。大模型只接低频判断：海克斯仲裁、结合实时数据推荐阵容、赛后复盘。

```bash
export JCC_AI_BASE_URL=https://wb.feyakit.dpdns.org/v1   # 或 DeepSeek/通义等 OpenAI 兼容接口
export JCC_AI_API_KEY=你的Key
export JCC_AI_MODEL=deepseek-v4.1-flash
.venv/bin/python -m jcc_agent ai status
.venv/bin/python -m jcc_agent ai recommend                  # 结合 dataj 排行推荐阵容
.venv/bin/python -m jcc_agent ai ask "4-1 该不该大搜？"
.venv/bin/python -m jcc_agent ai review var/replay.jsonl    # 复盘回放日志
.venv/bin/python -m jcc_agent ai augment "升级咯,珠光莲花,开摆" --context "4-2 68血"
```

## 装备合装、对手侦察与标定工具

```bash
# 离线装备合成与上装规划 + 选秀散件优先级
.venv/bin/python -m jcc_agent items --comp config/comp.current.json \
  --have "女神之泪,女神之泪,无用大棒,拳套,巨人腰带,巨人腰带" --board "娑娜,蒙多医生"
# 对手棋盘截屏侦察与针对站位搜索
.venv/bin/python -m jcc_agent scout calibration/opp_shot.png --comp config/comp.current.json
# 从校准截图直接裁切棋子/装备头像到模板库（支持 unit__2.png 或子目录多模板）
.venv/bin/python -m jcc_agent crop-template calibration/shot1.png --slot shop_0 --name 娑娜
# 离线查看回放摘要（不调用大模型）
.venv/bin/python -m jcc_agent replay var/replay.jsonl
# 指定低延迟取帧后端测速（auto / scrcpy / screenrecord / raw / screencap）
.venv/bin/python -m jcc_agent benchmark --frames 30 --backend scrcpy
```

## 配置

- 阵容：`config/comp.example.json`（棋子、核心标记、升人口计划、海克斯关键词），改成你的阵容。
- 识别区域：`calibration/regions.json`（支持只写部分覆盖键，其余自动回退内置默认值）。
- 棋子模板：`calibration/templates/<棋子名>.png`（或 `<棋子名>__2.png`、`<棋子名>/*.png` 多变体），从截图裁头像。
- 模式/赛季隔离：`profiles/seasons/<season>/` 与 `profiles/modes/<mode>/`（用 `profile init-season` / `init-mode` 生成）。

标定步骤见 `docs/CALIBRATION.md`，架构见 `docs/ARCHITECTURE.md`，规划见 `docs/PLAN.md`。

## 测试

```bash
.venv/bin/python -m pytest -q
```

