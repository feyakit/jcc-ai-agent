# 架构

```
手机（横屏对局）
  │ USB / ADB
  ▼
capture.py      取帧：adb screencap（Phase 1）→ scrcpy 视频流（需要更快时）
  ▼
regions.py      归一化区域标定（金币/等级/回合/商店/备战席/棋盘/按钮）
ocr.py          RapidOCR 读数字字段
recognition.py  模板匹配认商店/备战席棋子；棋盘切格
  ▼
state.py        GameState 局面快照
  ▼
decision.py     单阵容规则决策：买核心/凑星、阶段升人口、绝境搜牌、海克斯评分
positioning.py  启发式站位 + 模拟器引导的局部搜索
simulator.py    简化战斗模拟（索敌/集火/走位，技能装备折算为有效血量/输出）
  ▼
executor.py     ADB 点击/拖拽（人手抖动+随机间隔，默认 dry-run）
orchestrator.py 主循环：hint 提示模式 / custom 全自动模式 + JSONL 回放日志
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
