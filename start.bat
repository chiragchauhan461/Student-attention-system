@echo off
cd /d "%~dp0backend"
py -3.12 -c "" 2>nul || (echo Install Python 3.12 from python.org, then run this again.& pause & exit /b 1)
if not exist venv\ready (
  if exist venv rmdir /s /q venv
  py -3.12 -m venv venv || goto fail
  venv\Scripts\python -m pip install -r requirements.txt || goto fail
  echo ok> venv\ready
)
venv\Scripts\python app.py
pause
exit /b
:fail
echo Setup failed. Take a screenshot of this window.
pause
