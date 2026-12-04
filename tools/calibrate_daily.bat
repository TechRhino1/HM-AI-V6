@echo off
rem Daily calibration (Windows task "JARVIS daily calibration"): runs from the repo root, logs to data\logs.
cd /d "%~dp0.."
set OPENBLAS_NUM_THREADS=1
rem the traded-symbol history (FX on the # symbols the account trades)
if not defined HM_MARKET_DATA set HM_MARKET_DATA=D:\HM_V5.0\market_traded
python -m tools.calibrate_daily >> data\logs\calibrate_daily.log 2>&1
