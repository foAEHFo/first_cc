# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

桌面番茄钟 (Pomodoro Timer) — 用于番茄工作法计时和专注统计。有两个版本：

| 版本 | 文件 | 运行方式 |
|------|------|----------|
| **Web 版** | `pomodoro.html` | 浏览器直接打开，或双击 |
| **Python 版** | `pomodoro.py` | `python pomodoro.py` |

Web 版功能完整（计时、设置、统计、音效、通知、localStorage 持久化），推荐使用。

## Run

```bash
# Web 版 — 双击 pomodoro.html 或用浏览器打开
start pomodoro.html          # Windows

# Python 版
python pomodoro.py           # 前台运行
pythonw pomodoro.py          # Windows 后台运行（无控制台窗口）
```

或双击 `启动番茄钟.bat`（Windows，启动 Python 版）。

## Architecture: Web 版 (pomodoro.html)

单 HTML 文件，无需服务器或构建工具。分层：

- **CSS** — 暗色主题，CSS 变量驱动的配色，响应式布局，关键帧动画
- **JS 状态机** — `mode` (focus/short_break/long_break) × `state` (idle/running/paused)
- **计时引擎** — `setTimeout` 每秒 tick，到 0 触发阶段切换
- **音效** — Web Audio API 合成双音阶提示音（无外部音频文件）
- **持久化** — 配置和统计存 `localStorage`（key: `pomodoro_config`, `pomodoro_stats`）

## Architecture: Python 版 (pomodoro.py)

单文件 tkinter 应用，状态机驱动：
- **状态机** — `mode`: focus/short_break/long_break, `state`: idle/running/paused
- **通知层** — 跨平台声音 (`winsound`/`afplay`) 和桌面通知 (plyer)
- **持久化** — JSON 文件在 `~/.pomodoro/`
- 无外部依赖（仅 Python 标准库 + 可选 plyer）

## Key Design Decisions

- 两版本均为单文件，零构建、零配置
- Web 版用 `localStorage`，Python 版用 `~/.pomodoro/*.json`
- 专注/短休/长休时长和自动开始行为可通过 UI 设置面板调整
