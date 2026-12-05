@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul || (echo Install Python 3.13 or newer first. & pause & exit /b 1)
python -c "import streamlit.web.cli, pandas, dotenv" >nul 2>nul
if errorlevel 1 if exist "%USERPROFILE%\Documents\deepseek-harness\default-workspace\timemgt_v1.1\timemgt\.pylibs\streamlit\__init__.py" set "PYTHONPATH=%USERPROFILE%\Documents\deepseek-harness\default-workspace\timemgt_v1.1\timemgt\.pylibs;%PYTHONPATH%"
python -c "import streamlit.web.cli, pandas, dotenv" >nul 2>nul || (echo Run: python -m pip install -r requirements.txt & pause & exit /b 1)
if /i "%~1"=="demo" (
 set "TODAYS_RECKONING_DATA=%~dp0raccoon-demo.json"
 python -X utf8 scripts/open_demo.py || (pause & exit /b 1)
)
echo Today's Reckoning: http://127.0.0.1:8501
echo If port 8501 is already in use, close the previous app terminal and try again.
python -m streamlit run app.py --global.developmentMode=false --server.address=127.0.0.1 --server.port=8501 --server.headless=false
if errorlevel 1 pause
