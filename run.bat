@echo off
cd /d "%~dp0"

rem Uses Sarvam AI if SARVAM_API_KEY is set, otherwise Claude (ANTHROPIC_API_KEY).
if "%SARVAM_API_KEY%%ANTHROPIC_API_KEY%"=="" set /p SARVAM_API_KEY=Enter your Sarvam API key (blank to use Anthropic):
if "%SARVAM_API_KEY%%ANTHROPIC_API_KEY%"=="" set /p ANTHROPIC_API_KEY=Enter your Anthropic API key:

pip install -q -r requirements.txt
python booking_agent.py
pause
