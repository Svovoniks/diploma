@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0port-forward.ps1" %*
