@echo off
:: Reinicia o servico FolhaPontoService com elevacao UAC automatica.
:: Duplo clique -> aceitar "Deseja permitir este aplicativo?"
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo Solicitando elevacao de administrador...
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

echo Parando o servico...
sc stop FolhaPontoService
timeout /t 5 /nobreak >nul

echo Iniciando o servico...
sc start FolhaPontoService
timeout /t 3 /nobreak >nul

echo.
echo Status final:
sc query FolhaPontoService | findstr "STATE"
echo.
echo Servico reiniciado. Pressione qualquer tecla para fechar.
pause >nul