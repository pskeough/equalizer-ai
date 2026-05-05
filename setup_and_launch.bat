@echo off
setlocal EnableDelayedExpansion

:: ============================================================================
:: EqualizerAI - Automated Setup and Launch Script
:: ============================================================================
:: This script automatically sets up the EqualizerAI environment and provides
:: an interactive menu to launch different components of the application.
:: ============================================================================

title EqualizerAI - Setup and Launch

:: Set colors for better readability
color 0A

:: Store the project root directory
set "PROJECT_DIR=%~dp0"
cd /d "%PROJECT_DIR%"

echo.
echo ============================================================================
echo                    EqualizerAI - Setup and Launch
echo ============================================================================
echo.

:: ============================================================================
:: STEP 1: Detect Python Installation
:: ============================================================================
echo [1/6] Detecting Python installation...

set "PYTHON_CMD="

:: Try 'python' command first
python --version >nul 2>&1
if !errorlevel! equ 0 (
    set "PYTHON_CMD=python"
    goto :python_found
)

:: Try 'py' launcher (Windows Python launcher)
py --version >nul 2>&1
if !errorlevel! equ 0 (
    set "PYTHON_CMD=py"
    goto :python_found
)

:: Try 'python3' command
python3 --version >nul 2>&1
if !errorlevel! equ 0 (
    set "PYTHON_CMD=python3"
    goto :python_found
)

:: Python not found in PATH
echo [ERROR] Python not found in PATH!
echo.
echo Please install Python 3.8 or higher from:
echo https://www.python.org/downloads/
echo.
echo Make sure to check "Add Python to PATH" during installation.
echo.
pause
exit /b 1

:python_found
echo [OK] Found Python: !PYTHON_CMD!
for /f "tokens=*" %%i in ('!PYTHON_CMD! --version') do set "PYTHON_VERSION=%%i"
echo [OK] Version: !PYTHON_VERSION!
echo.

:: ============================================================================
:: STEP 2: Virtual Environment Setup
:: ============================================================================
echo [2/6] Checking virtual environment...

if not exist "venv\" (
    echo [INFO] Virtual environment not found. Creating new environment...
    !PYTHON_CMD! -m venv venv
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to create virtual environment!
        echo [INFO] Try installing: !PYTHON_CMD! -m pip install virtualenv
        pause
        exit /b 1
    )
    echo [OK] Virtual environment created successfully!
) else (
    echo [OK] Virtual environment found!
)
echo.

:: Activate virtual environment
echo [INFO] Activating virtual environment...
call venv\Scripts\activate.bat
if !errorlevel! neq 0 (
    echo [ERROR] Failed to activate virtual environment!
    pause
    exit /b 1
)
echo [OK] Virtual environment activated!
echo.

:: ============================================================================
:: STEP 3: Install/Update Dependencies
:: ============================================================================
echo [3/6] Checking dependencies...

if not exist "requirements.txt" (
    echo [WARNING] requirements.txt not found! Skipping dependency installation.
    echo.
) else (
    :: Check if we need to install/update dependencies
    set "INSTALL_DEPS=0"

    :: Check if dependencies are already installed by trying to import key packages
    python -c "import spotipy, flask, pywebview" >nul 2>&1
    if !errorlevel! neq 0 (
        set "INSTALL_DEPS=1"
    )

    if !INSTALL_DEPS! equ 1 (
        echo [INFO] Installing dependencies from requirements.txt...
        python -m pip install --upgrade pip
        python -m pip install -r requirements.txt
        if !errorlevel! neq 0 (
            echo [ERROR] Failed to install dependencies!
            pause
            exit /b 1
        )
        echo [OK] Dependencies installed successfully!
    ) else (
        echo [OK] Dependencies already installed!
    )
)
echo.

:: ============================================================================
:: STEP 4: Configuration Validation
:: ============================================================================
echo [4/6] Validating configuration...

:: Check if config.yaml exists
if not exist "config.yaml" (
    if exist "config.example.yaml" (
        echo [WARNING] config.yaml not found!
        echo [INFO] Running first-time setup wizard...
        echo.
        python setup.py
        if !errorlevel! neq 0 (
            echo [ERROR] Setup wizard failed!
            pause
            exit /b 1
        )
        echo [OK] Configuration completed!
    ) else (
        echo [ERROR] Neither config.yaml nor config.example.yaml found!
        echo [INFO] Please ensure config files are present in the project directory.
        pause
        exit /b 1
    )
) else (
    echo [OK] config.yaml found!
)
echo.

:: Check if .env exists (optional but recommended)
if not exist ".env" (
    echo [WARNING] .env file not found (optional)
    echo [INFO] You can create .env file with your API credentials for backup.
) else (
    echo [OK] .env file found!
)
echo.

:: ============================================================================
:: STEP 5: Verify Required Directories
:: ============================================================================
echo [5/6] Verifying project structure...

if not exist "data\" (
    echo [INFO] Creating data directory...
    mkdir data
)
echo [OK] Data directory verified!

if not exist "logs\" (
    echo [INFO] Creating logs directory...
    mkdir logs
)
echo [OK] Logs directory verified!
echo.

:: ============================================================================
:: STEP 6: Optional - Equalizer APO Check
:: ============================================================================
echo [6/6] Checking Equalizer APO installation...

if exist "C:\Program Files\EqualizerAPO\config\config.txt" (
    echo [OK] Equalizer APO found!
) else (
    echo [WARNING] Equalizer APO not found at default location!
    echo [INFO] If not installed, download from: https://sourceforge.net/projects/equalizerapo/
    echo [INFO] Some features may not work without Equalizer APO.
)
echo.

:: ============================================================================
:: Setup Complete - Show Launch Menu
:: ============================================================================
echo ============================================================================
echo                         Setup Complete!
echo ============================================================================
echo.

:menu
cls
echo.
echo ============================================================================
echo                    EqualizerAI - Main Menu
echo ============================================================================
echo.
echo Please select an option:
echo.
echo   1. Run Real-Time EQ Orchestrator (Background Monitor)
echo   2. Archive Songs from Spotify (Import Library)
echo   3. Generate EQ Profiles (Create Audio Profiles)
echo   4. Generate Song Tags (AI-Powered Tagging)
echo   5. Launch Visual UI (Web Interface)
echo   6. Launch AI Music Chatbot (Terminal Interface)
echo   7. Run Setup Wizard (Reconfigure)
echo   8. Exit
echo.
echo ============================================================================
echo.

set /p choice="Enter your choice (1-8): "

if "%choice%"=="1" goto :option1
if "%choice%"=="2" goto :option2
if "%choice%"=="3" goto :option3
if "%choice%"=="4" goto :option4
if "%choice%"=="5" goto :option5
if "%choice%"=="6" goto :option6
if "%choice%"=="7" goto :option7
if "%choice%"=="8" goto :exit

echo [ERROR] Invalid choice! Please enter a number between 1 and 8.
timeout /t 2 >nul
goto :menu

:: ============================================================================
:: MENU OPTION HANDLERS
:: ============================================================================

:option1
echo.
echo ============================================================================
echo              Launching Real-Time EQ Orchestrator
echo ============================================================================
echo.
echo [INFO] Starting real-time monitoring service...
echo [INFO] This will monitor your Spotify playback and adjust EQ automatically.
echo [INFO] Press Ctrl+C to stop the orchestrator.
echo.
python -m src.orchestrator
echo.
echo [INFO] Orchestrator stopped.
pause
goto :menu

:option2
echo.
echo ============================================================================
echo                   Archiving Songs from Spotify
echo ============================================================================
echo.
echo [INFO] This will import your Spotify library into the local database.
echo [INFO] First run may take a few minutes depending on library size.
echo.
python -m src.song_archivist
echo.
echo [INFO] Archiving complete!
pause
goto :menu

:option3
echo.
echo ============================================================================
echo                     Generating EQ Profiles
echo ============================================================================
echo.
echo [INFO] Creating EQ profiles based on song analysis...
echo.
python -m src.eq_generator
echo.
echo [INFO] EQ profile generation complete!
pause
goto :menu

:option4
echo.
echo ============================================================================
echo                   Generating Song Tags (AI)
echo ============================================================================
echo.
echo [INFO] Using AI to analyze and tag songs in the database...
echo.
python -m src.song_tagger
echo.
echo [INFO] Song tagging complete!
pause
goto :menu

:option5
echo.
echo ============================================================================
echo                      Launching Visual UI
echo ============================================================================
echo.
echo [INFO] Starting Flask web server...
echo [INFO] The web interface will open automatically in your browser.
echo [INFO] Press Ctrl+C in this window to stop the server.
echo.
python app.py
echo.
echo [INFO] Web UI stopped.
pause
goto :menu

:option6
echo.
echo ============================================================================
echo                   Launching AI Music Chatbot
echo ============================================================================
echo.
echo [INFO] Starting terminal-based chatbot interface...
echo.
python -m src.chatbot_cli
echo.
echo [INFO] Chatbot session ended.
pause
goto :menu

:option7
echo.
echo ============================================================================
echo                      Running Setup Wizard
echo ============================================================================
echo.
echo [INFO] Starting configuration wizard...
echo.
python setup.py
echo.
echo [INFO] Setup complete!
pause
goto :menu

:exit
echo.
echo ============================================================================
echo                    Thank you for using EqualizerAI!
echo ============================================================================
echo.
timeout /t 2 >nul
exit /b 0
