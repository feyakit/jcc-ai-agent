# 架构

```
手机（横屏对局）
  │ USB / ADB
  ▼
profiles.py     多模式（常规/狂暴/恭喜发财/双人）+ 多赛季（当前/返场）规则与资源目录隔离
capture.py      取帧：FrameSource 统一接口（scrcpy/screenrecord+ffmpeg 视频流、raw、PNG）
  ▼
regions.py      归一化区域标定（支持默认→全局→赛季→模式逐层覆盖）
ocr.py          RapidOCR 读数字字段（小图放大预处理 + 模式血量范围校验）
recognition.py  BGR 彩色/多变体模板匹配认商店/备战席/装备/棋盘
scouting.py     对手 4x7 棋盘识别、镜像站位、对阵保护池与同行统计
  ▼
state.py        GameState 局面快照
  ▼
items.py        36 件装备配方 + 分支定界最优合装与上装规划 + 选秀散件优先级
decision.py     单阵容规则决策：买核心/凑星/合装上装/卡利息卖牌/阶段升人口/慢D与绝境搜牌
positioning.py  启发式站位 + 模拟退火单/多对手期望站位搜索
simulator.py    odd-r 六边形战斗模拟（无碰撞移动 + 接战快进）
  ▼
executor.py     ADB 点击/拖拽（边界裁剪+拟人抖动，支持上装/合装拖拽，默认 dry-run）
orchestrator.py 主循环：hint / custom 双模式 + 对手侦察轮询 + JSONL 回放日志
```

## 模式与边界

| 模式 | 行为 | 适用 |
|---|---|---|
| `hint` | 只打印建议，不碰手机 | 排位（玩家自己操作） |
| `custom`（dry-run） | 决策+记录动作，不真点 | 调试 |
| `custom --live --i-confirm-custom` | 真执行点击拖拽 | 人机/自定义研究对局 |

不读内存、不注入、不抓包，只处理屏幕画面。

## 速度预算

取帧 100–300ms（screencap）/ 30–70ms（scrcpy）+ OCR 50–100ms +
模板匹配 20–50ms + 决策毫秒级 + 点击 50–100ms，一轮约 0.2–0.5 秒。
瓶颈是识别准确率，不是速度。

## 与 AlphaJCC 的差距

AlphaJCC = 20M 参数策略模型 + 开战前近 10 万次战斗模拟站位搜索。
本项目决策是规则引擎（够用），模拟器是简化版（只排名站位候选），
搜索量级小几个数量级。目标是验证链路与方法，不是复刻国服第一。
