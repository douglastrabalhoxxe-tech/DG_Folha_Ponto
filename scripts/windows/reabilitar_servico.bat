@echo off
:: Reabilita e inicia o servico FolhaPontoService
:: Execute como Administrador (clique direito -> Executar como administrador)

echo Reabilitando servico FolhaPontoService...
sc config FolhaPontoService start= auto
if errorlevel 1 (
    echo ERRO: Nao foi possivel reabilitar o servico. Execute como Administrador.
    pause
    exit /b 1
)

echo Iniciando servico...
net start FolhaPontoService
if errorlevel 1 (
    echo AVISO: Servico pode ja estar rodando ou precisar de reinicio.
)

echo.
echo Status:
sc query FolhaPontoService | findstr "STATE"

echo.
echo Servico configurado para iniciar automaticamente no boot.
pause