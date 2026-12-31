@echo off
REM Deploy DG Folha Ponto to Kiri Kubernetes
REM Usage: deploy-kiri.bat [start|stop|status|logs|shell|build|import|help]

setlocal enabledelayedexpansion

set PROJECT_DIR=%~dp0..
set K8S_DIR=%~dp0
set KIRI_CMD=kiri

if "%1"=="" (
    goto :help
)

if "%1"=="help" goto :help
if "%1"=="start" goto :start
if "%1"=="stop" goto :stop
if "%1"=="status" goto :status
if "%1"=="logs" goto :logs
if "%1"=="shell" goto :shell
if "%1"=="build" goto :build
if "%1"=="import" goto :import

echo Unknown command: %1
goto :help

:help
echo Usage: %~nx0 [command]
echo.
echo Commands:
echo   start     - Start Kiri k8s cluster and deploy Folha Ponto
echo   stop      - Stop Kiri k8s cluster
echo   status    - Show deployment status
echo   logs      - Show application logs
echo   shell     - Open shell in app container
echo   build     - Build Docker image for Kiri
echo   import    - Import from Docker Desktop/OrbStack
echo   help      - Show this help
goto :eof

:check_kiri
where kiri >nul 2>nul
if errorlevel 1 (
    echo Error: 'kiri' command not found. Install Kiri first:
    echo   brew install --cask libracoder/kiri/kiri   ^(macOS^)
    echo   Download from https://runkiri.com/releases  ^(Windows/Linux^)
    exit /b 1
)
goto :eof

:check_secrets
if not exist "%K8S_DIR%\.env.secrets" (
    echo Error: %K8S_DIR%\.env.secrets not found!
    echo Copy %K8S_DIR%\.env.secrets.example to %K8S_DIR%\.env.secrets and fill in values
    exit /b 1
)
goto :eof

:start
call :check_secrets
echo Starting Kiri Kubernetes cluster...
kiri k8s start --wait

echo Waiting for cluster to be ready...
kubectl wait --for=condition=Ready nodes --all --timeout=120s

call :deploy
goto :eof

:deploy
echo Deploying Folha Ponto to Kiri Kubernetes...
cd /d "%K8S_DIR%"
kubectl apply -k .

echo Waiting for deployment to be ready...
kubectl rollout status deployment/folha-ponto -n folha-ponto --timeout=300s

echo.
echo Deployment complete!
echo.
echo Access the application at:
echo   https://folha-ponto.kiri.local
echo   https://api.folha-ponto.kiri.local
echo   https://tablet.folha-ponto.kiri.local
echo.
echo Kiri will automatically provision TLS certificates via its internal CA.
goto :eof

:stop
echo Stopping Kiri Kubernetes cluster...
kiri k8s stop
goto :eof

:status
echo === Kiri Status ===
kiri k8s status
echo.
echo === Nodes ===
kubectl get nodes -o wide
echo.
echo === Pods ===
kubectl get pods -n folha-ponto -o wide
echo.
echo === Services ===
kubectl get svc -n folha-ponto
echo.
echo === Ingress ===
kubectl get ingress -n folha-ponto
goto :eof

:logs
kubectl logs -n folha-ponto -l app=folha-ponto -f --tail=100
goto :eof

:shell
kubectl exec -n folha-ponto -it deployment/folha-ponto -- /bin/sh
goto :eof

:build
echo Building Docker image for Kiri...
cd /d "%PROJECT_DIR%"
docker --context kiri build -t folha-ponto:latest .
goto :eof

:import
echo Importing images from Docker Desktop/OrbStack...
kiri import
goto :eof

:eof