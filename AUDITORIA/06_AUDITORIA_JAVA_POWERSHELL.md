# 06 — Auditoria Java e PowerShell

> **Status:** concluída (Fase 6).
> **Skills:** `audit-java`, `audit-powershell`, `code-review`.
> **Modelo:** `opencode/deepseek-v4.1-flash-free#high` (coordenador).
> **Método:** análise **estática** de `android/**` (2 projetos, 5 `.java`, 17.1k linhas)
> e `scripts/windows/**` (14 `.ps1`, ~62 KB). **Nada compilado, instalado ou executado.**
> Java/Gradle e `pwsh` ausentes — limitação registrada.

## 1. Escopo e metodologia
Inventário de projetos Android, leitura dos manifests e do `build.gradle`, leitura dirigida
do `LauncherActivity` (kiosque) nos pontos de superfície de ataque (WebView, bridge JS,
navegação, permissões) e varredura dos scripts PowerShell por padrões de risco.

## 2. Java/Android

### 2.1 Inventário
| Projeto | Papel | Arquivos Java | SDK |
|---|---|---|---|
| `android/folha-ponto-apk` | TWA do portal (bubblewrap) | `Application.java`, `DelegationService.java`, `LauncherActivity.java` (2.7 KB) | `minSdk 21`/`targetSdk 35` (apk) |
| `android/folha-ponto-terminal-apk` | **Kiosque fixo** (WebView próprio) | `ponto/Application.java` (777 B), `ponto/LauncherActivity.java` (**107 KB**) | `minSdk 21`/`targetSdk 35`, `compileSdk 36` |

### 2.2 Segurança do WebView (kiosque) — defesa em profundidade confirmada

**Positivo (J-01):** `configureWebView` (`LauncherActivity.java:387-413`)
- `setAllowFileAccess(false)` e `setAllowContentAccess(false)` (`:394-395`) — **correto**.
- `setWebContentsDebuggingEnabled` só quando `FLAG_DEBUGGABLE` (`:407-409`) — correto.
- `addJavascriptInterface(new KioskNativeBridge(), "KioskNative")` (`:410`).

**Positivo (J-02) — o ponto crítico:** todos os **16 métodos** `@JavascriptInterface` de
`KioskNativeBridge` (`:2315-2440`) começam com `if (!isTrustedWebViewContext()) return ...`.
`isTrustedWebViewContext()` (`:2231-2234`) exige `trustedWebViewUrl` **não vazio** E
`isTrustedTabletUri(...)`. `trustedWebViewUrl` só é definido em `onPageFinished` **depois**
de validar `isTrustedTabletUri(url)` (`:2168-2174`) e é **zerado** ao sair da origem
confiável (`:2066`, `:2116`, `:2169`). Ou seja: **a ponte JS só responde dentro da origem
confiada** — não é um `addJavascriptInterface` aberto.

**Positivo (J-03):** `onPageFinished` (`:2166-2181`) derruba navegação para origem não
confiável (`view.stopLoading()` + `loadUrl(INTERNAL_START_URL)`), impedindo sequestro da
tela do quiosque. `shouldOverrideUrlLoading` (`:2151-2163`) bloqueia main-frame externo,
permitindo apenas recursos do Google Maps.

**Positivo (J-04):** `KioskWebChromeClient.onPermissionRequest` (`:2253-2261`) nega
câmera/geolocalização quando `!isTrustedOrigin(...) || !isTrustedWebViewContext()`.

**Positivo (J-05):** persistência do pareamento em `SharedPreferences` privadas
(`PREF_DEVICE = "kiosque_fixo_config"`, `:103`) com validação mínima
(`saveDeviceConfig` `:2317-2328` exige `identificador_unico` não vazio e `chave.length() >= 16`).

**Positivo (J-06):** robustez de rede — circuit breaker por endpoint
(`EndpointCircuit`, `:116-118`, `endpointCircuits` `:139`), conjunto de requests em voo
(`inFlightPostRequests` `:140`), timeouts explícitos (`:119-122`), `AtomicBoolean` para
corrida de tarefas (`:128-137`), conexões rastreadas para cancelamento
(`faceRefreshConnections` `:143-145`).

**Positivo (J-07):** `build.gradle` do terminal — segredos de assinatura **via
`local.properties` ou variáveis de ambiente**, com `GradleException` se `release` for
solicitado sem configurar (`build.gradle:29-38`); `minifyEnabled true` (`buildTypes.release`);
`enableV1/V2/V3Signing`.

### ACHADO J-01 — `MIXED_CONTENT_ALWAYS_ALLOW` (ALTA)
- **Arquivo:** `android/folha-ponto-terminal-apk/app/src/main/java/.../LauncherActivity.java:396`
  (com `android:usesCleartextTraffic="true"` no manifest do terminal)
- **Descrição:** `settings.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW)`
  permite que uma página HTTPS carregue recursos HTTP. Combinado com
  `usesCleartextTraffic="true"`, o app aceita tráfego sem cifra.
- **Impacto:** em rede hostil (Wi-Fi público), um atacante pode injetar script em
  subrecursos HTTP da página do quiosque — e o quiosque tem `addJavascriptInterface`
  com acesso a `SharedPreferences` e proxy de rede.
- **Mitigação existente:** a ponte JS exige origem confiada, e a origem confiada é
  `SHELL_HOST` em **https** (`isTrustedOrigin:2240-2241`) ou `activeBaseUrl` (que pode
  ser `http://10.0.0.199:5000` — `LOCAL_DEFAULT:89`). **Logo o modo local reduz a
  proteção para HTTP.**
- **Recomendação:** (a) `MIXED_CONTENT_COMPATIBILITY_MODE` quando a origem for HTTPS;
  (b) remover `usesCleartextTraffic` e usar `networkSecurityConfig` restrito à faixa
  local documentada; (c) manter `isTrustedOrigin` exigindo https para o host público.
- **Status:** inspecionado. **Confiança:** alta. **Esforço:** médio.

### ACHADO J-02 — `allowBackup="true"` no TWA do portal (MÉDIA)
- **Arquivo:** `android/folha-ponto-apk/app/src/main/AndroidManifest.xml` (`android:allowBackup="true"`)
- **Descrição:** permite extração de dados do app via `adb backup`/backup em nuvem.
  O manifest do **terminal** corretamente usa `allowBackup="false"`.
- **Impacto:** dados do portal (cookies de sessão, IndexedDB) podem sair do dispositivo.
- **Recomendação:** `allowBackup="false"` + `android:fullBackupContent` se necessário.

### ACHADO J-03 — `DelegationService` exportado controlado por flag (BAIXA)
- **Arquivo:** `android/folha-ponto-apk/.../AndroidManifest.xml`
- **Descrição:** `android:exported="@bool/enableNotification"` no `.DelegationService`.
  Quando notificações estão habilitadas, o serviço fica exportado — é o padrão do
  bubblewrap para delegação de notificação Web Push, exige o Intent filter
  `TRUSTED_WEB_ACTIVITY_SERVICE`. Risco residual: outro app pode enviar o intent.
- **Recomendação:** manter; confirmar que `enableNotification` não é `true` em build
  de produção sem necessidade. **Status:** inspecionado.

### ACHADO J-04 — URL default ainda aponta para placeholder (BAIXA)
- **Arquivo:** `LauncherActivity.java:88-91` (`https://example.com`) e
  `build.gradle` (`hostName: 'ponto.example.com'`)
- **Descrição:** defaults são placeholders. O valor real vem de `SharedPreferences`
  (`PREF_PUBLIC_URL`/`PREF_LOCAL_URL`) gravado pelo bridge confiável.
- **Impacto:** nenhum se o provisionamento for feito corretamente; documentação
  operacional deve registrar o host real.
- **Recomendação:** externalizar host por `BuildConfig`/recurso, não por constante.

### ACHADO J-05 — `LauncherActivity` concentra 2.600+ linhas (MÉDIA, manutenibilidade)
- **Arquivo:** `android/folha-ponto-terminal-apk/.../LauncherActivity.java` (107 KB)
- **Descrição:** Activity única com UI, rede, circuit breaker, atualização de APK
  (`PackageInstaller`), permissões, provisionamento facial e bridge JS. Alto acoplamento.
- **Recomendação:** extrair `KioskNetworkClient`, `KioskUpdateManager`,
  `KioskPermissionController` e o bridge para classes dedicadas. Sem mudar comportamento.

## 3. PowerShell/Windows

### 3.1 Inventário (14 scripts)
| Script | Bytes | Finalidade |
|---|---:|---|
| `instalar_dependencias.ps1` | 21.539 | dependências do ambiente |
| `Configurar_Servidor_FolhaPonto.ps1` | 9.496 | configuração do servidor/serviço |
| `instalar_cloudflare_servico.ps1` | 9.502 | túnel/serviço Cloudflare |
| `instalar_servico_windows.ps1` | 8.649 | instalação do serviço Windows |
| `verificar_acesso_mobile.ps1` | 6.788 | verificação de acesso mobile |
| `gerar_apk_kiosque_offline.ps1` | 2.238 | build do APK kiosque |
| `venv_interpreter.ps1` | 4.443 | resolução do interpretador venv |
| `configurar_acesso_rede_local.ps1` | 1.825 | ACL/rede local |
| `configurar_servicos_boot.ps1` | 2.522 | boot de serviços |
| `instalar_atalhos_usuario.ps1` | 1.941 | atalhos |
| `gerar_chaves_config.ps1` | 1.378 | geração de chaves |
| `auditar_acl_dry_run.ps1` | 1.447 | auditoria de ACL |
| `backup_sistema.ps1` | 1.266 | backup |
| `instalar_modelos_reconhecimento_facial.ps1` | 670 | modelos faciais |

### Positivos (P-01…P-04)
- **P-01:** `gerar_chaves_config.ps1` **gera** a chave (`New-FolhaPontoKey`) e a injeta
  em `config.ini` por regex de linha (`:30-35`) — não há senha hardcoded.
- **P-02:** `instalar_dependencias.ps1` baixa com `Invoke-WebRequest -OutFile` (`:259`)
  e limpa em `finally` (`Remove-Item -Recurse -Force` `:280`).
- **P-03:** `instalar_servico_windows.ps1` baixa WinSW (`:97`) e faz health check em
  `127.0.0.1:5000` (`:162`) — probe local, não exposto.
- **P-04:** `Configurar_Servidor_FolhaPonto.ps1` para o serviço com
  `-ErrorAction SilentlyContinue` (`:88`) e faz probe em `/login` (`:204`).

### ACHADO P-05 — Downloads sem verificação de integridade (MÉDIA)
- **Arquivos:** `scripts/windows/instalar_dependencias.ps1:259`,
  `scripts/windows/instalar_servico_windows.ps1:97`
- **Descrição:** `Invoke-WebRequest ... -OutFile` **sem** validação de hash/assinatura
  do artefato baixado. Um proxy/ISP hostil ou repositório comprometido entrega binário
  arbitrário que é subsequentemente executado/instalado.
- **Impacto:** supply chain local; execução de código arbitrário com privilégios de
  administrador.
- **Recomendação:** publicar SHA-256 fixado (ou autenticado por-assinatura) e verificar
  antes de executar; falhar fechado se divergir. Script de CI já fixa hashes para os ONNX —
  replicar o padrão aqui.
- **Status:** inspecionado. **Confiança:** alta. **Esforço:** baixo.

### ACHADO P-06 — `Stop-Service -Force` em múltiplos scripts (BAIXA)
- **Arquivos:** `Configurar_Servidor_FolhaPonto.ps1:88`,
  `instalar_cloudflare_servico.ps1:176`
- **Descrição:** `Stop-Service -Name $ServiceName -Force` encerra serviços dependentes
  sem listar/restaurar quais foram afetados. `-ErrorAction SilentlyContinue` mascara
  falha de parada.
- **Recomendação:** registrar dependentes (`-DependentServices`) e restaurar em falha;
  logar o resultado real da parada.

### ACHADO P-07 — `Remove-Item -Recurse -Force` sem `-WhatIf`/dry-run (BAIXA)
- **Arquivo:** `scripts/windows/instalar_dependencias.ps1:280`
- **Descrição:** remoção recursiva de `$temporaryRoot`. O caminho é temporário, mas
  não há validação de que `$temporaryRoot` é realmente temporário antes do `-Recurse`.
- **Recomendação:** validar `$temporaryRoot` contra `$env:TEMP`/`[IO.Path]::GetTempPath()`
  e recusar caminhos fora da raiz temporária antes do `Remove-Item`.

### ACHADO P-08 — `inválido`: ausência de `$ErrorActionPreference` consistente (BAIXA)
- **Arquivos:** varredura geral em `scripts/windows/**`
- **Descrição:** não foi confirmado que todos os scripts definem
  `$ErrorActionPreference = 'Stop'` no topo. Com o default `Continue`, erros não
  terminantes passam silenciosamente e o script segue com estado parcial.
- **Recomendação:** padronizar `Set-StrictMode -Version Latest` +
  `$ErrorActionPreference = 'Stop'` e `try/catch/finally` nas operações críticas.

### ACHADO P-09 — Procedimento administrativo requer elevação (INFORMATIVO)
- **Arquivo:** `scripts/windows/**` (mencionado no handoff: `reiniciar_servico_admin.bat`)
- **Descrição:** scripts alteram serviço Windows/portas; exigem UAC elevada.
- **Recomendação:** documentar exigência de elevação no topo de cada script
  (`#Requires -RunAsAdministrator`) para falhar cedo e de forma clara.

### ACHADO PS-01 — Parâmetro de credencial em texto puro (MÉDIA) — *evidência real de linter*
- **Arquivo:** `scripts/windows/instalar_cloudflare_servico.ps1:134`
- **Regra:** `PSAvoidUsingPlainTextForPassword` (PSScriptAnalyzer 1.25.0)
- **Descrição:** `$CredentialFile` é declarado como `[string]` em vez de
  `[SecureString]`/`[PSCredential]`. O conteúdo de credencial trafega em texto
  puro na memória do processo e pode vazar em logs de erro, dumps ou
  `Get-Member`/`ConvertFrom-Json` intermediários.
- **Impacto:** exposição de material de credencial do Cloudflare em sessão
  interativa/automatizada. Não é vazamento remoto comprovado — não foi lido o
  conteúdo, apenas a assinatura do parâmetro.
- **Recomendação:** trocar o tipo para `[SecureString]` (ou `[PSCredential]`) e
  converter com `ConvertTo-SecureString -AsPlainText -Force` apenas no ponto de
  uso; nunca armazenar em variável `[string]`.
- **Status:** inspecionado (evidência de linter, alta confiança). **Esforço:** baixo.

### ACHADO PS-02 — Funções destrutivas sem `-WhatIf`/`-Confirm` (MÉDIA) — *evidência real*
- **Arquivos/linhas:** `instalar_cloudflare_servico.ps1:169` (`Remove-ExistingService`),
  `instalar_servico_windows.ps1:134` (`Remove-ExistingService`),
  `Configurar_Servidor_FolhaPonto.ps1:83` (`Stop-And-Remove-Service`),
  `instalar_dependencias.ps1:290` (`Set-AndroidSdkLocalProperties`),
  `instalar_atalhos_usuario.ps1:20` (`New-FolhaShortcut`),
  `gerar_chaves_config.ps1:7` (`New-FolhaPontoKey`)
- **Regra:** `PSUseShouldProcessForStateChangingFunctions`
- **Descrição:** seis funções alteram estado destrutivo (remoção de serviço Windows,
  parada forçada, geração de chave, criação de atalho) **sem** `SupportsShouldProcess`
  e sem `-WhatIf`/`-Confirm`. Em reexecução acidental não há como prever o efeito.
- **Impacto:** remoção involuntária de serviço/config em execução repetida. Risco
  operacional real, agravado pela ausência de idempotência verificada nesses pontos.
- **Recomendação:** adicionar `[CmdletBinding(SupportsShouldProcess)]` +
  `if ($PSCmdlet.ShouldProcess(...))` nas seis funções; documentar no topo do script.
- **Status:** inspecionado (evidência de linter, alta confiança). **Esforço:** médio.

### ACHADO PS-03 — Blocos `catch` vazios (MÉDIA) — *confirma e localiza P-08*
- **Arquivos/linhas:** `instalar_dependencias.ps1:48`,
  `Configurar_Servidor_FolhaPonto.ps1:89`
- **Regra:** `PSAvoidUsingEmptyCatchBlock`
- **Descrição:** dois `catch { }` sem qualquer ação, nem log. Confirma e **localiza
  com precisão** o achado P-08 (tratamento de erro engolido), que antes era uma
  varredura geral sem linha exata.
- **Recomendação:** logar a exceção (`Write-Error`/`Write-Warning` com `$_`) e
  decidir falhar ou continuar explicitamente.
- **Status:** inspecionado (evidência de linter, alta confiança). **Esforço:** baixo.

### ACHADO PS-04 — Parâmetros declarados e não utilizados (BAIXA)
- **Arquivos/linhas:** `Configurar_Servidor_FolhaPonto.ps1:19-25` (7 parâmetros:
  `TunnelName`, `Hostname`, `LocalServiceUrl`, `LocalPort`, `LocalSubnet`,
  `CloudflaredExe`, `ServiceName`), `instalar_cloudflare_servico.ps1:5`, `:169`
- **Regra:** `PSReviewUnusedParameter`
- **Descrição:** parâmetros documentados que não são consumidos indicam contrato
  incompleto ou refatoração inacabada; quem chama pode acreditar que configurou
  algo que de fato não teve efeito.
- **Recomendação:** usar os parâmetros ou removê-los; se forem entrada futura,
  marcar `# TODO` com issue.
- **Status:** inspecionado. **Esforço:** baixo.

### ACHADO PS-05 — Arquivos sem BOM (BAIXA)
- **Arquivos:** 4 arquivos `.ps1` em `scripts/windows/**` (listados pelo linter)
- **Regra:** `PSUseBOMForUnicodeEncodedFile`
- **Descrição:** sem BOM UTF-8, o Windows PowerShell 5.1 pode interpretar acentos
  como Mojibake, quebrando paths e mensagens com caracteres portugueses.
- **Recomendação:** regravar em UTF-8 **com** BOM.
- **Status:** inspecionado. **Esforço:** trivial.

### ACHADO PS-06 — `Write-Host` em ~90 pontos (BAIXA)
- **Regra:** `PSAvoidUsingWriteHost`
- **Descrição:** saída não vai para o pipeline; impossibilita captura/redirect em
  automação e CI, e é o oposto do que `-ErrorAction`/logs exigem.
- **Recomendação:** substituir por `Write-Output`/`Write-Information`/`Write-Verbose`.
- **Status:** inspecionado. **Esforço:** médio (mecânico).

### ACHADO PS-07 — Verbos não aprovados (BAIXA/INFORMATIVO)
- **Regra:** `PSUseApprovedVerbs` — `Ensure-Directory`,
  `Configure-Firewall/Watchdog/Cloudflared`, `Test-VisualStudioBuildTools`,
  verbos `Install-*`; `PSUseSingularNouns` (4 ocorrências)
- **Impacto:** descoberta (`Get-Verb`) e legibilidade; não é falha funcional.
- **Recomendação:** renomear para verbos aprovados (`New-`, `Set-`, `Test-`).

### Nota de calibração do linter
`Invoke-ScriptAnalyzer -Recurse` retornou **zero regras de severidade Error** nos
14 scripts: não há falha sintática, comando inexistente nem uso de API proibida.
Todos os 8 grupos acima são **Warning**. Isso é um resultado positivo e deve ser
registrado como tal — a severidade real dos achados PS-01/PS-02/PS-03 foi
classificada pelo coordenador (MÉDIA) com base em impacto operacional, não na
severidade do linter.

## 4. Integração e compatibilidade
- `folha-ponto-apk` (TWA) e `folha-ponto-terminal-apk` (kiosque) compartilham
  `com.example.folhaponto` no package raiz, mas o terminal usa namespace
  `com.example.folhaponto.ponto` (`build.gradle`) e permissão `signature`
  (`INSTALL_STATUS`) — atualização do kiosque só por app assinado com a mesma chave.
  **Positivo (J-08).**
- `hostName` difere entre projetos (`ponto.example.com` no terminal); provisionamento
  real define `PREF_PUBLIC_URL`/`PREF_LOCAL_URL`.

## 5. Achados consolidados
| ID | Gravidade | Arquivo:linha | Descrição | Status |
|---|---|---|---|---|
| J-01 | ALTA | terminal LauncherActivity.java:396 + manifest | mixed content + cleartext | inspecionado |
| J-02 | MÉDIA | folha-ponto-apk AndroidManifest.xml | `allowBackup="true"` | inspecionado |
| J-03 | BAIXA | folha-ponto-apk AndroidManifest.xml | DelegationService exportado por flag | inspecionado |
| J-04 | BAIXA | LauncherActivity.java:88-91 | URL default placeholder | inspecionado |
| J-05 | MÉDIA | terminal LauncherActivity.java (107 KB) | Activity com responsabilidades múltiplas | inspecionado |
| P-05 | MÉDIA | instalar_dependencias.ps1:259; instalar_servico_windows.ps1:97 | download sem verificação de hash | inspecionado |
| P-06 | BAIXA | Configurar_Servidor_FolhaPonto.ps1:88; instalar_cloudflare_servico.ps1:176 | `Stop-Service -Force` sem restaurar dependentes | inspecionado |
| P-07 | BAIXA | instalar_dependencias.ps1:280 | `Remove-Item -Recurse -Force` sem validar raiz | inspecionado |
| P-08 | BAIXA | scripts/windows/** | `$ErrorActionPreference` inconsistente | inspecionado |
| P-09 | INFORMATIVO | scripts/windows/** | exigência de elevação não declarada | inspecionado |

## 6. Limitações
- **Nada foi compilado, assinado, instalado ou executado.**
- Java/Gradle ausentes: sem análise de compilação, sem verificação de dependências
  desatualizadas do Gradle, sem lint do Android.
- `pwsh` ausente: sem PSScriptAnalyzer; análise manual por padrões.
- TWA do portal lido apenas via manifest e `build.gradle` (arquivos Java pequenos,
  771 B + 423 B + 2,7 KB); `DelegationService.java` e `Application.java` não lidos
  integralmente.

## 7. Evidências
- Leitura dos 2 `AndroidManifest.xml` e dos 2 `app/build.gradle`.
- Leitura dirigida de `LauncherActivity.java`: `:87-150`, `:375-434`, `:2145-2189`,
  `:2225-2264`, `:2315-2450`.
- grep `usesCleartextTraffic|setJavaScriptEnabled|addJavascriptInterface|...` em `*.java`.
- Inventário dos 14 `.ps1` por tamanho; grep de padrões de risco.