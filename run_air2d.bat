@echo off
REM Double-click to launch AIR2D-Py in your browser (first run: pip install -r requirements.txt)
cd /d %~dp0
python -m streamlit run app.py
