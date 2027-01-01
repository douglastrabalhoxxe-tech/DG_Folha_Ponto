# Processos Python do serviço Windows — diagnóstico e origem única (2026-11-25)

## Sintoma

O serviço `FolhaPontoService` mantinha **quatro** processos `python.exe`,
provenientes de dois diretórios diferentes:

| PID | Pai | Caminho do executável | Papel |
|---:|---:|---|---|
| 3032 | 1824 (`FolhaPontoService.exe`) | `<pasta do sistema>\.venv\Scripts\python.exe` | launcher do supervisor |
| 1720 | 3032 | `<pasta do sistema>\tools\python\python.exe` | supervisor `windows_service.py console` |
| 7004 | 1720 | `<pasta do sistema>\.venv\Scripts\python.exe` | launcher da aplicação |
| 5788 | 7004 | `<pasta do sistema>\tools\python\python.exe` | aplicação `app.py` (porta 5000) |

A aplicação era uma só (`netstat` mostrava apenas 5788 em `127.0.0.1:5000`) e o
`/health` respondia 200. Não havia serviço duplicado, tarefa agendada extra nem
segunda instância do app: era **duplicação de processo por inicialização**.

## Causa raiz comprovada

1. `<pasta do sistema>\.venv\Scripts\python.exe` tinha 255.320 bytes e
   `VersionInfo.InternalName = "Python Launcher"` / `OriginalFilename = "py.exe"`.
2. `tools\python\Lib\venv\__init__.py` (Python 3.14.3) instala
   `venvlauncher.exe`/`venvwlauncher.exe` como `Scripts\python.exe`/`pythonw.exe`
   (linhas 356-379): é o *redirector* oficial do venv no Windows.
3. Cada execução do redirector inicia `home\python.exe` (de `pyvenv.cfg`) como
   **segundo processo**. O serviço inicia supervisor e aplicação por esse
   caminho, então cada papel aparecia duas vezes.
4. Um venv descartável criado com `python -m venv --copies` também recebeu o
   redirector; `--copies` não desativa o comportamento no 3.14.
5. `python -m venv --help` não oferece opção para desativar o redirector.

Sem defeito na aplicação: `windows_service.resolve_python()` apenas devolve
`.venv\Scripts\python.exe`, como documentado nos instaladores.

## Correção aplicada

- Novo `scripts/windows/venv_interpreter.ps1`
  (`Enable-SingleProcessVenvPython`): lê `home` do `pyvenv.cfg`, copia
  `python.exe`, `pythonw.exe`, `python*.dll` e `vcruntime*.dll` do runtime base
  para `.venv\Scripts` (somente quando o hash difere) e valida que
  `sys.prefix == .venv`, sem redirector.
- `scripts/windows/instalar_dependencias.ps1`: chama o helper após garantir o
  venv (antes de instalar dependências).
- `scripts/windows/instalar_servico_windows.ps1`: chama o helper após
  `Install-PythonRuntimeOnD` e antes de gravar/configurar o WinSW.
- `FolhaPontoService.xml` **não foi alterado** (continua apontando para
  `.venv\Scripts\python.exe`); nenhum código da aplicação foi modificado.
- `pyvenv.cfg`, `site-packages`, dependências, dados, ACLs, firewall e regras de
  negócio permaneceram intactos.

## Resultado validado

- Processos após reinício do serviço: **2**, ambos
  `<pasta do sistema>\.venv\Scripts\python.exe`:
  - 6408 (filho de `FolhaPontoService.exe` 7500): supervisor;
  - 6468 (filho de 6408): `app.py`, dono de `127.0.0.1:5000`.
- `/health` → 200 `{"status":"ok"}`; log do supervisor registra
  “Aplicacao iniciou com sucesso”.
- `python.exe -c "import flask, flask_wtf, waitress, cryptography, cv2, numpy,
  reportlab, flasgger, redis, win32serviceutil"` → OK; `sys.prefix` = `.venv`,
  `sys.base_prefix` = `tools\python`.
- `pip --version` → `pip 25.3 ... (python 3.14)` a partir de
  `.venv\Lib\site-packages`.
- `Enable-SingleProcessVenvPython` executado de novo retorna `False` (idempotente,
  nada copiado).
- ACL herdada confirma `AUTORIDADE NT\SISTEMA` com FullControl nos novos arquivos
  (necessário para o serviço LocalSystem).

## Comandos de verificação

```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Select-Object ProcessId,ParentProcessId,ExecutablePath,CommandLine
netstat -ano | Select-String ':5000'
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:5000/health
<pasta do sistema>\.venv\Scripts\python.exe -c "import sys; print(sys.prefix)"
```

## Riscos e limites

- Recriar o venv (`python -m venv --upgrade`, deleção ou troca de versão) restaura
  o redirector. Rodar `instalar_dependencias.ps1` ou
  `instalar_servico_windows.ps1` reaplica a materialização (o helper roda em toda
  execução e compara hashes).
- Atualização do runtime em `tools\python` exige nova execução de um instalador
  para sincronizar as DLLs copiadas.
- Não foi usado `--system-site-packages`, `PYTHONPATH`, `PYTHONHOME` nem variável
  interna `__PYVENV_LAUNCHER__`.
- Backup e hashes dos originais em
  `.opencode/safety/python-single-source-20261125/` (`manifest.json`).

## Observação não corrigida (fora do escopo)

`runtime/service-app.log` registra, desde antes desta mudança (00:48),
`Redis em fallback: Error 10061 connecting to 127.0.0.1:6380`, enquanto o
supervisor sobe Redis em `127.0.0.1:6379`. A aplicação cai para rate limit em
memória. A origem provável é `REDIS_URL` em `.env` (não lido, por poder conter
segredos). Nenhuma configuração operacional foi alterada nesta tarefa.
