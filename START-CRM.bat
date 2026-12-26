@echo off
title SEO CRM - http://localhost:8787
cd /d "%~dp0"
echo ===============================================
echo   SEO CRM starting...
echo   Browser mein khulega: http://localhost:8787
echo   Band karne ke liye ye window close kar dein.
echo ===============================================
echo.

if exist "%~dp0python\python.exe" (
    "%~dp0python\python.exe" app.py
    goto :end
)

py -3 --version >nul 2>&1
if %errorlevel%==0 (
    py -3 app.py
    goto :end
)

python --version >nul 2>&1
if %errorlevel%==0 (
    python app.py
    goto :end
)

echo [ERROR] Python nahi mila. CRM folder pura unzip karein,
echo python wala folder bhi sath hona chahiye.
echo.

:end
echo.
echo SEO CRM band ho gaya hai. Koi key dabayein window close karne ke liye.
pause >nul
