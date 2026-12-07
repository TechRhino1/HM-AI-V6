@echo off
py -3 "%~dp0jarvis.py" %* 2>nul || python "%~dp0jarvis.py" %*
