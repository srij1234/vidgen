@echo off
echo.
echo  ==========================================
echo   SketchFrame AI -- Video Art Generator
echo  ==========================================
echo.

:: Install dependencies if needed
echo [1/2] Installing Python dependencies...
pip install -r requirements.txt --quiet

:: Start server
echo.
echo [2/2] Starting server on http://localhost:5000
echo       Open your browser at: http://localhost:5000
echo.
python server.py
pause
