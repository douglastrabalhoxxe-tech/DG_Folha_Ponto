@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
set "BASE_DIR=%~dp0..\.."
set "PYTHON_EXE=%BASE_DIR%\tools\python\python.exe"
if not defined TRAY_DISTPATH set "TRAY_DISTPATH=%BASE_DIR%\dist"

cd /d "%BASE_DIR%"

echo Preparando icone da bandeja...
if exist "%PYTHON_EXE%" (
    "%PYTHON_EXE%" -c "from pathlib import Path; from PIL import Image; base = Path(r'%BASE_DIR%'); src = base / 'static' / 'ponto-512.png'; out = base / 'runtime' / 'tray' / 'folha_ponto_tray.ico'; out.parent.mkdir(parents=True, exist_ok=True); img = Image.open(src).convert('RGBA'); sizes = [16, 32, 48, 256]; resized = [img.resize((size, size), Image.LANCZOS) for size in sizes]; resized[-1].save(out, sizes=[(size, size) for size in sizes]); print(out)"
) else (
    py -3 -c "from pathlib import Path; from PIL import Image; base = Path(r'%BASE_DIR%'); src = base / 'static' / 'ponto-512.png'; out = base / 'runtime' / 'tray' / 'folha_ponto_tray.ico'; out.parent.mkdir(parents=True, exist_ok=True); img = Image.open(src).convert('RGBA'); sizes = [16, 32, 48, 256]; resized = [img.resize((size, size), Image.LANCZOS) for size in sizes]; resized[-1].save(out, sizes=[(size, size) for size in sizes]); print(out)"
)
if errorlevel 1 exit /b 1

echo Verificando PyInstaller...
if exist "%PYTHON_EXE%" (
    "%PYTHON_EXE%" -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('PyInstaller') else 1)"
) else (
    py -3 -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('PyInstaller') else 1)"
)
if errorlevel 1 (
    echo PyInstaller nao encontrado. Instalando no Python do projeto...
    if exist "%PYTHON_EXE%" (
        "%PYTHON_EXE%" -m pip install pyinstaller
    ) else (
        py -3 -m pip install pyinstaller
    )
    if errorlevel 1 exit /b 1
)

echo Gerando executavel...
if exist "%PYTHON_EXE%" (
    "%PYTHON_EXE%" -m PyInstaller ^
        --noconfirm ^
        --clean ^
        --onefile ^
        --windowed ^
        --uac-admin ^
        --name FolhaPontoTray ^
        --icon "%BASE_DIR%\runtime\tray\folha_ponto_tray.ico" ^
        --distpath "%TRAY_DISTPATH%" ^
        --workpath "%BASE_DIR%\build\folha_ponto_tray" ^
        --specpath "%BASE_DIR%\build\folha_ponto_tray" ^
        "%BASE_DIR%\scripts\windows\folha_ponto_tray.py"
) else (
    py -3 -m PyInstaller ^
        --noconfirm ^
        --clean ^
        --onefile ^
        --windowed ^
        --uac-admin ^
        --name FolhaPontoTray ^
        --icon "%BASE_DIR%\runtime\tray\folha_ponto_tray.ico" ^
        --distpath "%TRAY_DISTPATH%" ^
        --workpath "%BASE_DIR%\build\folha_ponto_tray" ^
        --specpath "%BASE_DIR%\build\folha_ponto_tray" ^
        "%BASE_DIR%\scripts\windows\folha_ponto_tray.py"
)

exit /b %ERRORLEVEL%
