@echo off
rem Daily job fetch (called by Task Scheduler). Output goes to data\logs\ingest.log.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m sara.ingest
