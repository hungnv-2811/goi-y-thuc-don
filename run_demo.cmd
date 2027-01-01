@echo off
cd /d "%~dp0"
py -3.11 -X utf8 -B -m streamlit run app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
