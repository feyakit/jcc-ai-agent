# Windows 一键环境准备（在仓库根目录执行）
# 前置：已装 Python 3.11+、Android platform-tools（adb 在 PATH）
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pip install -e .
adb devices
.venv\Scripts\python -m jcc_agent doctor
