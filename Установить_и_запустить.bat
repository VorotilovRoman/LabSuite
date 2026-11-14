@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Создание Python-окружения...
  py -3 -m venv .venv
  if errorlevel 1 (
    echo Не удалось создать окружение. Установите Python 3.11 или новее с python.org.
    pause
    exit /b 1
  )
)
echo Установка библиотек (при первом запуске требуется интернет)...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo Ошибка установки зависимостей. Проверьте доступ к интернету.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" main.py
if errorlevel 1 pause
