#!/usr/bin/env bash
# macOS 环境准备（在仓库根目录执行）
# 前置：Python 3.11+；adb 可用 brew install android-platform-tools
set -e
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .
adb devices
.venv/bin/python -m jcc_agent doctor
