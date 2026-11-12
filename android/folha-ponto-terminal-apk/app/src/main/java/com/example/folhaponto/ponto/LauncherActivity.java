package com.example.folhaponto.ponto;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.ActivityManager;
import android.app.AlertDialog;
import android.app.PendingIntent;
import android.app.admin.DevicePolicyManager;
import android.app.KeyguardManager;
import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.JavascriptInterface;
import android.webkit.MimeTypeMap;
import android.webkit.PermissionRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;

import org.json.JSONObject;

public class LauncherActivity extends Activity {
    private static final String PUBLIC_DEFAULT = "https://example.com";
    private static final String LOCAL_DEFAULT = "http://10.0.0.199:5000";
    // Mantem a origem da versao anterior para preservar IndexedDB, chaves e fila.
    private static final String SHELL_HOST = "example.com";
    private static final String INTERNAL_ORIGIN = "https://" + SHELL_HOST;
    private static final String INTERNAL_START_URL = INTERNAL_ORIGIN + "/tablet/ponto";
    private static final String TABLET_PATH = "/tablet/ponto";
    private static final String HEALTH_PATH = "/health";
    private static final String FACE_PROVISION_PATH = "/api/v1/dispositivos/offline/provisionamentos";
    private static final String UPDATE_PATH = "/api/v1/dispositivos/apks/atualizacoes";
    private static final String UPDATE_DOWNLOAD_PATH = "/api/v1/dispositivos/apks/atualizacoes/download";
    private static final String INSTALL_STATUS_ACTION = "com.example.folhaponto.ponto.INSTALL_STATUS";
    private static final String INSTALL_STATUS_NONCE_EXTRA = "install_status_nonce";
    private static final String INSTALL_STATUS_PERMISSION =
            "com.example.folhaponto.ponto.permission.INSTALL_STATUS";
    private static final String PREFS_NAME = "kiosque_fixo_config";
    private static final String PREF_PUBLIC_URL = "public_url";
    private static final String PREF_LOCAL_URL = "local_url";
    private static final String PREF_PUBLIC_ENABLED = "public_enabled";
    private static final String PREF_LOCAL_ENABLED = "local_enabled";
    private static final String PREF_LAST_URL = "last_url";
    private static final String PREF_DEVICE = "tablet_device";
    private static final int REQUEST_WEB_PERMISSIONS = 701;
    private static final int REQUEST_GEOLOCATION = 702;
    private static final int REQUEST_SETTINGS_ACCESS = 703;
    private static final int REQUEST_INSTALL_PERMISSION = 704;
    private static final long HEARTBEAT_MIN_INTERVAL_MS = 60_000L;
    private static final long HEARTBEAT_MAX_INTERVAL_MS = 120_000L;
    private static final int CIRCUIT_FAILURE_THRESHOLD = 2;
    private static final long CIRCUIT_BASE_OPEN_MS = 30_000L;
    private static final long CIRCUIT_MAX_OPEN_MS = 120_000L;
    private static final long UPDATE_INTERVAL_MS = 6 * 60 * 60 * 1000L;
    private static final long MANUAL_SYNC_TIMEOUT_MS = 45_000L;
    private static final long FACE_REFRESH_TIMEOUT_MS = 45_000L;
    private static final long PUNCH_RETURN_FALLBACK_MS = 6_000L;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final ExecutorService networkExecutor = Executors.newSingleThreadExecutor();
    private final Object faceRefreshExecutorLock = new Object();
    private ExecutorService faceRefreshExecutor = Executors.newSingleThreadExecutor();
    private final AtomicBoolean connectionSelectionRunning = new AtomicBoolean(false);
    private final AtomicBoolean manualSyncRunning = new AtomicBoolean(false);
    private final AtomicBoolean faceRefreshRunning = new AtomicBoolean(false);
    private final AtomicBoolean updateCheckRunning = new AtomicBoolean(false);
    private final AtomicBoolean updateGateRunning = new AtomicBoolean(false);
    private final AtomicBoolean installGateRunning = new AtomicBoolean(false);
    private final AtomicBoolean heartbeatRunning = new AtomicBoolean(false);
    private final AtomicBoolean networkRecoveryRequested = new AtomicBoolean(false);
    private final AtomicBoolean punchConfirmationActive = new AtomicBoolean(false);
    private final AtomicBoolean activityDestroyed = new AtomicBoolean(false);
    private final AtomicLong faceRefreshGeneration = new AtomicLong(0L);
    private final Map<String, EndpointCircuit> endpointCircuits = new ConcurrentHashMap<>();
    private final Set<String> inFlightPostRequests = Collections.newSetFromMap(
            new ConcurrentHashMap<String, Boolean>()
    );
    private final Set<HttpURLConnection> faceRefreshConnections = Collections.newSetFromMap(
            new ConcurrentHashMap<HttpURLConnection, Boolean>()
    );
    private SharedPreferences preferences;
    private WebView webView;
    private volatile String trustedWebViewUrl = "";
    private TextView connectionStatus;
    private ImageButton settingsButton;
    private ImageButton syncButton;
    private volatile String activeBaseUrl = "";
    private volatile long activeFaceRefreshOperationId = 0L;
    private volatile int activeInstallSessionId = -1;
    private volatile String activeInstallNonce = "";
    private Runnable activeFaceRefreshTimeout;
    private volatile boolean systemNetworkAvailable = true;
    private long nextHeartbeatIntervalMs = HEARTBEAT_MIN_INTERVAL_MS;
    private int heartbeatFailures;
    private int consecutiveProbeFailures = 0;
    private ConnectivityManager connectivityManager;
    private ConnectivityManager.NetworkCallback networkCallback;
    private boolean networkCallbackRegistered;
    private File pendingInstallFile;
    private PermissionRequest pendingWebPermission;
    private GeolocationPermissions.Callback pendingGeolocationCallback;
    private String pendingGeolocationOrigin;

    private final BroadcastReceiver installStatusReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            if (!isTrustedInstallStatusIntent(intent)) return;
            int status = intent.getIntExtra(
                    PackageInstaller.EXTRA_STATUS,
                    PackageInstaller.STATUS_FAILURE
            );
            if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
                Intent confirmation = intent.getParcelableExtra(Intent.EXTRA_INTENT);
                if (confirmation != null && isTrustedInstallerIntent(confirmation)) {
                    leaveLockTaskForSystemPrompt();
                    confirmation.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(confirmation);
                }
            } else if (status == PackageInstaller.STATUS_SUCCESS) {
                activeInstallSessionId = -1;
                activeInstallNonce = "";
                Toast.makeText(context, "Kiosque atualizado.", Toast.LENGTH_LONG).show();
            } else {
                activeInstallSessionId = -1;
                activeInstallNonce = "";
                Toast.makeText(
                        context,
                        "Nao foi possivel instalar a atualizacao.",
                        Toast.LENGTH_LONG
                ).show();
            }
        }
    };

    private final Runnable periodicUpdateCheck = new Runnable() {
        @Override
        public void run() {
            checkForUpdates();
            handler.postDelayed(this, UPDATE_INTERVAL_MS);
        }
    };

    private final Runnable punchReturnFallback = () -> {
        if (webView == null) return;
        webView.evaluateJavascript(
                "if(window.KioskForceReturnHome){window.KioskForceReturnHome();}",
                null
        );
    };

    private static final class EndpointCircuit {
        private int consecutiveFailures;
        private int openCount;
        private long openUntilElapsedMs;
    }

    private final Runnable evaluateSystemNetwork = () -> {
        if (activityDestroyed.get()) return;
        boolean available = isSystemNetworkAvailable();
        boolean changed = available != systemNetworkAvailable;
        boolean recoveryRequested = networkRecoveryRequested.getAndSet(false);
        systemNetworkAvailable = available;
        if (!available) {
            nextHeartbeatIntervalMs = HEARTBEAT_MIN_INTERVAL_MS;
            activeBaseUrl = "";
            consecutiveProbeFailures = 0;
            if (!faceRefreshRunning.get()) {
                showStatus("Sem rede. Batidas continuam salvas no aparelho.");
                notifyConnectionChanged();
            }
            scheduleHeartbeat(HEARTBEAT_MAX_INTERVAL_MS);
            return;
        }
        if (changed || recoveryRequested) {
            resetEndpointCircuits();
            if (faceRefreshRunning.get()) {
                scheduleHeartbeat(HEARTBEAT_MIN_INTERVAL_MS);
                return;
            }
            if (changed) showStatus("Rede restaurada. Verificando o servidor...");
            notifyConnectionChanged();
            selectAndLoad(false);
        }
    };

    private final Runnable heartbeat = new Runnable() {
        @Override
        public void run() {
            if (activityDestroyed.get()) return;
            if (faceRefreshRunning.get()) {
                scheduleHeartbeat(HEARTBEAT_MIN_INTERVAL_MS);
                return;
            }
            if (!heartbeatRunning.compareAndSet(false, true)) return;
            if (!systemNetworkAvailable) {
                heartbeatRunning.set(false);
                scheduleHeartbeat(HEARTBEAT_MAX_INTERVAL_MS);
                return;
            }
            if (!activeBaseUrl.isEmpty()) {
                final String checkedUrl = activeBaseUrl;
                networkExecutor.execute(() -> {
                    String localUrl = getLocalUrl();
                    boolean localRecovered = !checkedUrl.equals(localUrl) && probe(localUrl);
                    boolean available = localRecovered || probe(checkedUrl);
                    runOnUiThread(() -> {
                        heartbeatRunning.set(false);
                        if (activityDestroyed.get() || faceRefreshRunning.get()) {
                            if (!activityDestroyed.get()) scheduleHeartbeat(HEARTBEAT_MIN_INTERVAL_MS);
                            return;
                        }
                        if (!systemNetworkAvailable || !checkedUrl.equals(activeBaseUrl)) {
                            scheduleHeartbeat(HEARTBEAT_MIN_INTERVAL_MS);
                            return;
                        }
                        if (localRecovered) {
                            loadEndpoint(localUrl);
                        } else if (available) {
                            consecutiveProbeFailures = 0;
                        } else if (++consecutiveProbeFailures >= 2) {
                            selectAndLoad(false);
                        }
                        scheduleHeartbeat(nextHeartbeatDelay(available || localRecovered));
                    });
                });
            } else {
                heartbeatRunning.set(false);
                selectAndLoad(false);
                scheduleHeartbeat(nextHeartbeatDelay(false));
            }
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().setFlags(
                WindowManager.LayoutParams.FLAG_SECURE,
                WindowManager.LayoutParams.FLAG_SECURE
        );
        setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);
        preferences = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);
        registerInstallStatusReceiver();
        registerNetworkCallback();
        createKioskView();
        enterImmersiveMode();
        webView.loadUrl(INTERNAL_START_URL);
        selectAndLoad(true);
        scheduleHeartbeat(HEARTBEAT_MIN_INTERVAL_MS);
        handler.postDelayed(periodicUpdateCheck, 60_000L);
        maybeStartLockTask();
    }

    private void createKioskView() {
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.rgb(5, 5, 7));

        webView = new WebView(this);
        FrameLayout.LayoutParams webViewParams = new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT
        );
        // Reserva a faixa dos controles nativos para que eles nunca cubram
        // o relogio ou qualquer outro conteudo renderizado pelo WebView.
        webViewParams.topMargin = dp(64);
        root.addView(webView, webViewParams);
        configureWebView();

        connectionStatus = new TextView(this);
        connectionStatus.setTextColor(Color.WHITE);
        connectionStatus.setTextSize(13);
        connectionStatus.setPadding(dp(12), dp(8), dp(12), dp(8));
        connectionStatus.setBackground(roundedBackground(Color.argb(220, 24, 24, 28), 6));
        connectionStatus.setVisibility(View.GONE);
        FrameLayout.LayoutParams statusParams = new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT,
                FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.TOP | Gravity.CENTER_HORIZONTAL
        );
        statusParams.topMargin = dp(10);
        root.addView(connectionStatus, statusParams);

        settingsButton = new ImageButton(this);
        settingsButton.setImageResource(android.R.drawable.ic_menu_preferences);
        settingsButton.setColorFilter(Color.WHITE);
        settingsButton.setContentDescription(
                "Abrir configuracoes do "
                        + getPackageManager().getApplicationLabel(getApplicationInfo())
        );
        settingsButton.setPadding(dp(11), dp(11), dp(11), dp(11));
        settingsButton.setBackground(roundedBackground(Color.argb(225, 22, 24, 29), 24));
        settingsButton.setOnClickListener(view -> requestSettingsAccess());
        settingsButton.setOnLongClickListener(view -> {
            requestSettingsAccess();
            return true;
        });
        FrameLayout.LayoutParams settingsParams = new FrameLayout.LayoutParams(
                dp(48), dp(48), Gravity.TOP | Gravity.END
        );
        settingsParams.topMargin = dp(8);
        settingsParams.rightMargin = dp(8);
        root.addView(settingsButton, settingsParams);

        syncButton = new ImageButton(this);
        syncButton.setImageResource(android.R.drawable.ic_popup_sync);
        syncButton.setColorFilter(Color.WHITE);
        syncButton.setContentDescription("Sincronizar pontos pendentes agora");
        syncButton.setPadding(dp(11), dp(11), dp(11), dp(11));
        syncButton.setBackground(roundedBackground(Color.argb(225, 22, 24, 29), 24));
        syncButton.setOnClickListener(view -> forceKioskSync());
        FrameLayout.LayoutParams syncParams = new FrameLayout.LayoutParams(
                dp(48), dp(48), Gravity.TOP | Gravity.END
        );
        syncParams.topMargin = dp(8);
        syncParams.rightMargin = dp(64);
        root.addView(syncButton, syncParams);

        setContentView(root);
    }

    private void configureWebView() {
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setGeolocationEnabled(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        // Recursos empacotados continuam com no-store em packagedResource().
        // Para recursos externos permitidos, como o Google Maps, respeita o cache
        // HTTP normal e evita baixar novamente a mesma base a cada abertura.
        settings.setCacheMode(WebSettings.LOAD_DEFAULT);
        settings.setUserAgentString(
                settings.getUserAgentString() + " KiosqueFixo/" + currentVersionName()
        );

        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, true);
        WebView.setWebContentsDebuggingEnabled(
                (getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0
        );
        webView.addJavascriptInterface(new KioskNativeBridge(), "KioskNative");
        webView.setWebViewClient(new KioskWebViewClient());
        webView.setWebChromeClient(new KioskWebChromeClient());
    }

    private void registerNetworkCallback() {
        connectivityManager = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
        systemNetworkAvailable = isSystemNetworkAvailable();
        if (connectivityManager == null) return;
        networkCallback = new ConnectivityManager.NetworkCallback() {
            @Override
            public void onAvailable(Network network) {
                networkRecoveryRequested.set(true);
                scheduleSystemNetworkEvaluation(0L);
            }

            @Override
            public void onLost(Network network) {
                // Pequeno atraso evita anunciar offline durante a troca entre Wi-Fi e dados moveis.
                scheduleSystemNetworkEvaluation(350L);
            }

            @Override
            public void onCapabilitiesChanged(Network network, NetworkCapabilities capabilities) {
                scheduleSystemNetworkEvaluation(0L);
            }
        };
        try {
            NetworkRequest request = new NetworkRequest.Builder().build();
            connectivityManager.registerNetworkCallback(request, networkCallback);
            networkCallbackRegistered = true;
        } catch (RuntimeException ignored) {
            // O heartbeat adaptativo permanece como contingencia em aparelhos sem callback disponivel.
        }
    }

    private void scheduleSystemNetworkEvaluation(long delayMs) {
        handler.removeCallbacks(evaluateSystemNetwork);
        handler.postDelayed(evaluateSystemNetwork, Math.max(0L, delayMs));
    }

    private boolean isSystemNetworkAvailable() {
        if (connectivityManager == null) return true;
        try {
            Network[] networks = connectivityManager.getAllNetworks();
            if (networks == null) return false;
            for (Network network : networks) {
                NetworkCapabilities capabilities = connectivityManager.getNetworkCapabilities(network);
                if (capabilities == null) continue;
                if (capabilities.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                        || capabilities.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
                        || capabilities.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)
                        || capabilities.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) {
                    return true;
                }
            }
            return false;
        } catch (RuntimeException ignored) {
            return true;
        }
    }

    private void scheduleHeartbeat(long delayMs) {
        if (activityDestroyed.get()) return;
        handler.removeCallbacks(heartbeat);
        handler.postDelayed(heartbeat, Math.max(HEARTBEAT_MIN_INTERVAL_MS, delayMs));
    }

    private long nextHeartbeatDelay(boolean successful) {
        if (successful) {
            heartbeatFailures = 0;
            nextHeartbeatIntervalMs = Math.min(
                    HEARTBEAT_MAX_INTERVAL_MS,
                    Math.max(HEARTBEAT_MIN_INTERVAL_MS, nextHeartbeatIntervalMs * 2L)
            );
        } else {
            heartbeatFailures = Math.min(heartbeatFailures + 1, 2);
            nextHeartbeatIntervalMs = heartbeatFailures <= 1
                    ? HEARTBEAT_MIN_INTERVAL_MS
                    : HEARTBEAT_MAX_INTERVAL_MS;
        }
        return nextHeartbeatIntervalMs;
    }

    private void selectAndLoad(boolean initialLoad) {
        if (activityDestroyed.get() || faceRefreshRunning.get()) return;
        if (!systemNetworkAvailable) {
            showStatus("Sem rede. Batidas continuam salvas no aparelho.");
            notifyConnectionChanged();
            scheduleHeartbeat(HEARTBEAT_MAX_INTERVAL_MS);
            return;
        }
        if (!connectionSelectionRunning.compareAndSet(false, true)) return;
        showStatus("Verificando conexoes...");
        final String publicUrl = getPublicUrl();
        final String localUrl = getLocalUrl();
        final String currentUrl = activeBaseUrl;
        networkExecutor.execute(() -> {
            String selected = "";
            if (isLocalEnabled() && probe(localUrl)) {
                selected = localUrl;
            } else if (!initialLoad && !currentUrl.isEmpty()
                    && isEndpointEnabled(currentUrl)
                    && !currentUrl.equals(localUrl) && probe(currentUrl)) {
                selected = currentUrl;
            } else if (isPublicEnabled() && probe(publicUrl)) {
                selected = publicUrl;
            }
            final String selectedUrl = selected;
            runOnUiThread(() -> {
                connectionSelectionRunning.set(false);
                if (activityDestroyed.get() || faceRefreshRunning.get()) return;
                if (!systemNetworkAvailable) {
                    scheduleHeartbeat(HEARTBEAT_MAX_INTERVAL_MS);
                    return;
                }
                if (selectedUrl.isEmpty()) {
                    activeBaseUrl = "";
                    consecutiveProbeFailures = 0;
                    showStatus("Modo offline: batidas salvas neste aparelho.");
                    notifyConnectionChanged();
                    scheduleHeartbeat(nextHeartbeatDelay(false));
                    return;
                }
                loadEndpoint(selectedUrl);
                scheduleHeartbeat(nextHeartbeatDelay(true));
            });
        });
    }

    private void loadEndpoint(String baseUrl) {
        if (activityDestroyed.get() || faceRefreshRunning.get()) return;
        activeBaseUrl = baseUrl;
        consecutiveProbeFailures = 0;
        preferences.edit().putString(PREF_LAST_URL, baseUrl).apply();
        showStatus(baseUrl.equals(getLocalUrl()) ? "Conectado pela rede local" : "Conectado pela internet");
        notifyConnectionChanged();
    }

    private void forceKioskSync() {
        if (faceRefreshRunning.get()) {
            showStatus("Aguarde a atualizacao dos cadastros faciais terminar.");
            return;
        }
        if (!manualSyncRunning.compareAndSet(false, true)) {
            showStatus("Sincronizacao ja esta em andamento.");
            return;
        }
        syncButton.setEnabled(false);
        showStatus("Procurando servidor para sincronizar...");
        final String localUrl = getLocalUrl();
        final String publicUrl = getPublicUrl();
        networkExecutor.execute(() -> {
            String selected = "";
            if (isLocalEnabled() && probe(localUrl, true)) selected = localUrl;
            else if (isPublicEnabled() && probe(publicUrl, true)) selected = publicUrl;
            final String selectedUrl = selected;
            runOnUiThread(() -> {
                if (selectedUrl.isEmpty()) {
                    manualSyncRunning.set(false);
                    syncButton.setEnabled(true);
                    deactivateEndpoint();
                    showStatus("Sem conexao. Batidas continuam salvas no aparelho.");
                    return;
                }
                loadEndpoint(selectedUrl);
                showStatus("Sincronizando pontos pendentes...");
                handler.removeCallbacks(manualSyncTimeout);
                handler.postDelayed(manualSyncTimeout, MANUAL_SYNC_TIMEOUT_MS);
                webView.evaluateJavascript(
                        "(function(){"
                                + "var report=function(result){"
                                + "try{window.KioskNative.reportSyncResult(JSON.stringify(result||{}));}"
                                + "catch(ignore){}"
                                + "};"
                                + "if(!window.KioskForceSync){"
                                + "report({ok:false,error:'Funcao de sincronizacao indisponivel.'});"
                                + "return;"
                                + "}"
                                + "Promise.resolve(window.KioskForceSync())"
                                + ".then(report)"
                                + ".catch(function(error){"
                                + "report({ok:false,error:String(error&&error.message||error)});"
                                + "});"
                                + "})();",
                        null
                );
            });
        });
    }

    private void refreshOfflineFaces() {
        if (manualSyncRunning.get() || connectionSelectionRunning.get()
                || punchConfirmationActive.get() || !inFlightPostRequests.isEmpty()) {
            Toast.makeText(
                    this,
                    "Aguarde a operacao atual do quiosque terminar.",
                    Toast.LENGTH_LONG
            ).show();
            return;
        }
        if (!faceRefreshRunning.compareAndSet(false, true)) {
            Toast.makeText(
                    this,
                    "A verificacao dos cadastros faciais ja esta em andamento.",
                    Toast.LENGTH_LONG
            ).show();
            return;
        }
        final long operationId = faceRefreshGeneration.incrementAndGet();
        activeFaceRefreshOperationId = operationId;
        if (!systemNetworkAvailable) {
            finishOfflineFaceRefresh(
                    operationId,
                    false,
                    "Sem rede. Os cadastros faciais locais continuam preservados no aparelho.",
                    0
            );
            return;
        }
        showStatus("Verificando cadastros faciais no servidor...");
        final String localUrl = getLocalUrl();
        final String publicUrl = getPublicUrl();
        ExecutorService executor = currentFaceRefreshExecutor();
        if (executor == null) {
            finishOfflineFaceRefresh(
                    operationId,
                    false,
                    "O quiosque foi encerrado antes de iniciar a atualizacao.",
                    0
            );
            return;
        }
        try {
            executor.execute(() -> {
                if (!isFaceRefreshOperationActive(operationId)) return;
                String selected = "";
                if (isLocalEnabled() && probe(localUrl, true, true)) selected = localUrl;
                else if (isFaceRefreshOperationActive(operationId)
                        && isPublicEnabled() && probe(publicUrl, true, true)) selected = publicUrl;
                final String selectedUrl = selected;
                runOnUiThread(() -> {
                    if (!isFaceRefreshOperationActive(operationId)) return;
                    if (selectedUrl.isEmpty()) {
                        finishOfflineFaceRefresh(
                                operationId,
                                false,
                                "Nenhum servidor habilitado esta disponivel para verificar os cadastros faciais.",
                                0
                        );
                        return;
                    }
                    selectEndpointForFaceRefresh(selectedUrl);
                    armFaceRefreshTimeout(operationId);
                    startOfflineFaceRefresh(operationId);
                });
            });
        } catch (RuntimeException error) {
            finishOfflineFaceRefresh(
                    operationId,
                    false,
                    "A fila da atualizacao foi reiniciada. Tente novamente.",
                    0
            );
        }
    }

    private void selectEndpointForFaceRefresh(String endpoint) {
        activeBaseUrl = endpoint;
        consecutiveProbeFailures = 0;
        preferences.edit().putString(PREF_LAST_URL, endpoint).apply();
    }

    private void startOfflineFaceRefresh(long operationId) {
        if (!isFaceRefreshOperationActive(operationId)) return;
        if (webView == null || isFinishing() || isDestroyed()) {
            finishOfflineFaceRefresh(
                    operationId,
                    false,
                    "A tela do quiosque nao esta disponivel para iniciar a atualizacao.",
                    0
            );
            return;
        }
        showStatus("Atualizando e conferindo os cadastros faciais...");
        String script = "(function(){"
                + "var operationId=" + operationId + ";"
                + "var report=function(result){"
                + "var payload=(result&&typeof result==='object')?result:{};"
                + "payload.operation_id=operationId;"
                + "try{window.KioskNative.reportFaceRefreshResultForOperation("
                + "JSON.stringify(payload),String(operationId));}"
                + "catch(ignore){}"
                + "};"
                + "if(!window.KioskRefreshOfflineFaces){"
                + "report({ok:false,error:'Atualizacao dos cadastros faciais indisponivel neste APK.'});"
                + "return;"
                + "}"
                + "Promise.resolve(window.KioskRefreshOfflineFaces(operationId))"
                + ".then(function(result){"
                + "if(Number(result&&result.operation_id)!==operationId){"
                + "throw new Error('Resposta de uma verificacao facial anterior foi descartada.');"
                + "}"
                + "if(!result||result.updatedFromServer!==true){"
                + "throw new Error('O servidor nao confirmou a atualizacao dos cadastros faciais.');"
                + "}"
                + "var refs=result&&result.bundle&&result.bundle.referencias;"
                + "report({ok:true,total:Array.isArray(refs)?refs.length:0});"
                + "})"
                + ".catch(function(error){"
                + "var message=String(error&&error.message||error);"
                + "report({ok:false,error:message});"
                + "});"
                + "})();";
        try {
            webView.evaluateJavascript(script, null);
        } catch (RuntimeException error) {
            finishOfflineFaceRefresh(
                    operationId,
                    false,
                    "Nao foi possivel iniciar a atualizacao nesta tela.",
                    0
            );
        }
    }

    private void armFaceRefreshTimeout(long operationId) {
        clearFaceRefreshTimeout();
        Runnable timeout = () -> timeoutOfflineFaceRefresh(operationId);
        activeFaceRefreshTimeout = timeout;
        handler.postDelayed(timeout, FACE_REFRESH_TIMEOUT_MS);
    }

    private void timeoutOfflineFaceRefresh(long operationId) {
        if (!isFaceRefreshOperationActive(operationId)) return;
        cancelOfflineFaceRefreshInJavascript(operationId, () -> {
            if (!isFaceRefreshOperationActive(operationId)) return;
            disconnectFaceRefreshConnections();
            recycleFaceRefreshExecutor();
            finishOfflineFaceRefresh(
                    operationId,
                    false,
                    "Tempo total esgotado. A tentativa foi cancelada; verifique a conexao e tente novamente.",
                    0
            );
        });
    }

    private void cancelOfflineFaceRefreshInJavascript(long operationId) {
        cancelOfflineFaceRefreshInJavascript(operationId, null);
    }

    private void cancelOfflineFaceRefreshInJavascript(long operationId, Runnable completion) {
        if (operationId <= 0L || activityDestroyed.get() || webView == null) {
            if (completion != null) completion.run();
            return;
        }
        String script = "(function(){"
                + "if(typeof window.KioskCancelOfflineFaceRefresh==='function'){"
                + "window.KioskCancelOfflineFaceRefresh(" + operationId + ");"
                + "}"
                + "})();";
        AtomicBoolean completionDelivered = new AtomicBoolean(false);
        Runnable deliverCompletion = () -> {
            if (completion != null && completionDelivered.compareAndSet(false, true)) {
                completion.run();
            }
        };
        if (completion != null) handler.postDelayed(deliverCompletion, 750L);
        try {
            webView.evaluateJavascript(script, ignored -> deliverCompletion.run());
        } catch (RuntimeException ignored) {
            // A geracao nativa ainda sera invalidada mesmo se a pagina ja tiver encerrado.
            deliverCompletion.run();
        }
    }

    private ExecutorService currentFaceRefreshExecutor() {
        synchronized (faceRefreshExecutorLock) {
            if (activityDestroyed.get()) return null;
            if (faceRefreshExecutor == null || faceRefreshExecutor.isShutdown()) {
                faceRefreshExecutor = Executors.newSingleThreadExecutor();
            }
            return faceRefreshExecutor;
        }
    }

    private void recycleFaceRefreshExecutor() {
        ExecutorService previous;
        synchronized (faceRefreshExecutorLock) {
            if (activityDestroyed.get()) return;
            previous = faceRefreshExecutor;
            faceRefreshExecutor = Executors.newSingleThreadExecutor();
        }
        if (previous != null) previous.shutdownNow();
    }

    private void shutdownFaceRefreshExecutor() {
        ExecutorService executor;
        synchronized (faceRefreshExecutorLock) {
            executor = faceRefreshExecutor;
            faceRefreshExecutor = null;
        }
        if (executor != null) executor.shutdownNow();
    }

    private void disconnectFaceRefreshConnections() {
        for (HttpURLConnection connection : faceRefreshConnections) {
            try {
                connection.disconnect();
            } catch (RuntimeException ignored) {
                // O fechamento e idempotente e serve apenas para liberar a fila facial.
            }
        }
        faceRefreshConnections.clear();
    }

    private void clearFaceRefreshTimeout() {
        Runnable timeout = activeFaceRefreshTimeout;
        activeFaceRefreshTimeout = null;
        if (timeout != null) handler.removeCallbacks(timeout);
    }

    private boolean isFaceRefreshOperationActive(long operationId) {
        return operationId > 0L
                && faceRefreshRunning.get()
                && activeFaceRefreshOperationId == operationId;
    }

    private void finishOfflineFaceRefresh(String resultJson) {
        try {
            JSONObject result = new JSONObject(resultJson == null ? "{}" : resultJson);
            long operationId = result.optLong("operation_id", 0L);
            finishOfflineFaceRefresh(resultJson, operationId);
        } catch (Exception error) {
            // Compatibilidade com APKs anteriores: sem ID externo nao e seguro
            // atribuir uma resposta malformada a uma geracao mais nova.
        }
    }

    private void finishOfflineFaceRefresh(String resultJson, long reportedOperationId) {
        if (!isFaceRefreshOperationActive(reportedOperationId)) return;
        try {
            JSONObject result = new JSONObject(resultJson == null ? "{}" : resultJson);
            long payloadOperationId = result.optLong("operation_id", 0L);
            if (payloadOperationId != reportedOperationId) {
                finishOfflineFaceRefresh(
                        reportedOperationId,
                        false,
                        "A resposta da atualizacao possui identificador invalido.",
                        0
                );
                return;
            }
            boolean ok = result.optBoolean("ok", false);
            int total = Math.max(0, result.optInt("total", 0));
            String error = result.optString("error", "").trim();
            finishOfflineFaceRefresh(reportedOperationId, ok, error, total);
        } catch (Exception error) {
            finishOfflineFaceRefresh(
                    reportedOperationId,
                    false,
                    "Resposta invalida ao atualizar os cadastros faciais.",
                    0
            );
        }
    }

    private void finishOfflineFaceRefresh(long operationId, boolean ok, String detail, int total) {
        if (!isFaceRefreshOperationActive(operationId)) return;
        if (!faceRefreshRunning.compareAndSet(true, false)) return;
        clearFaceRefreshTimeout();
        activeFaceRefreshOperationId = 0L;
        showOfflineFaceRefreshResult(ok, detail, total);
    }

    private void showOfflineFaceRefreshResult(boolean ok, String detail, int total) {
        String message;
        if (ok) {
            message = "OK - Atualizacao concluida e conferida: " + total
                    + " cadastro(s) facial(is) disponivel(is) neste aparelho.";
        } else {
            String safeDetail = detail == null ? "" : detail.trim();
            if (safeDetail.length() > 180) safeDetail = safeDetail.substring(0, 180);
            message = safeDetail.isEmpty()
                    ? "ERRO - Nao foi possivel atualizar os cadastros faciais."
                    : "ERRO - Nao foi possivel atualizar os cadastros faciais: " + safeDetail;
        }
        showStatus(message);
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
        handler.postDelayed(hideConnectionStatus, 10_000L);
    }

    private final Runnable manualSyncTimeout = () -> {
        if (!manualSyncRunning.compareAndSet(true, false)) return;
        syncButton.setEnabled(true);
        showStatus("A sincronizacao demorou demais. As pendencias continuam salvas; tente novamente.");
    };

    private void finishManualSync(String resultJson) {
        handler.removeCallbacks(manualSyncTimeout);
        manualSyncRunning.set(false);
        syncButton.setEnabled(true);
        String message = "Sincronizacao finalizada.";
        try {
            JSONObject result = new JSONObject(resultJson == null ? "{}" : resultJson);
            boolean ok = result.optBoolean("ok", false);
            int pending = Math.max(0, result.optInt("pending", 0));
            int synced = Math.max(0, result.optInt("synced", 0));
            if (ok && synced > 0) {
                message = "Sincronizacao concluida: " + synced
                        + " batida(s) enviada(s), nenhuma pendencia.";
            } else if (ok) {
                message = "Sincronizacao concluida. Nenhuma batida pendente.";
            } else if (pending > 0) {
                message = pending + " batida(s) continuam pendentes e salvas no aparelho.";
            } else {
                message = "Nao foi possivel sincronizar agora. Tente novamente mais tarde.";
            }
        } catch (Exception error) {
            message = "Falha ao ler o resultado da sincronizacao.";
        }
        showStatus(message);
        handler.postDelayed(hideConnectionStatus, 10_000L);
    }

    private boolean isLocalMode() {
        return !activeBaseUrl.isEmpty() && activeBaseUrl.equals(getLocalUrl());
    }

    private boolean probe(String baseUrl) {
        return probe(baseUrl, false);
    }

    private boolean probe(String baseUrl, boolean bypassCircuit) {
        return probe(baseUrl, bypassCircuit, false);
    }

    private boolean probe(String baseUrl, boolean bypassCircuit, boolean faceRefreshRequest) {
        if (!bypassCircuit && !canAttemptEndpoint(baseUrl)) return false;
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(baseUrl + HEALTH_PATH).openConnection();
            if (faceRefreshRequest) faceRefreshConnections.add(connection);
            connection.setRequestMethod("GET");
            connection.setConnectTimeout(2500);
            connection.setReadTimeout(2500);
            connection.setUseCaches(false);
            connection.setInstanceFollowRedirects(true);
            int status = connection.getResponseCode();
            boolean available = status >= 200 && status < 400;
            if (available) recordEndpointSuccess(baseUrl);
            else recordEndpointFailure(baseUrl);
            return available;
        } catch (Exception ignored) {
            recordEndpointFailure(baseUrl);
            return false;
        } finally {
            if (connection != null) {
                faceRefreshConnections.remove(connection);
                connection.disconnect();
            }
        }
    }

    private boolean canAttemptEndpoint(String endpoint) {
        if (endpoint == null || endpoint.isEmpty()) return false;
        EndpointCircuit circuit = endpointCircuits.get(endpoint);
        return circuit == null || SystemClock.elapsedRealtime() >= circuit.openUntilElapsedMs;
    }

    private void recordEndpointSuccess(String endpoint) {
        if (endpoint != null) {
            synchronized (endpointCircuits) {
                endpointCircuits.remove(endpoint);
            }
        }
    }

    private void recordEndpointFailure(String endpoint) {
        if (endpoint == null || endpoint.isEmpty()) return;
        synchronized (endpointCircuits) {
            EndpointCircuit circuit = endpointCircuits.get(endpoint);
            if (circuit == null) circuit = new EndpointCircuit();
            circuit.consecutiveFailures += 1;
            if (circuit.consecutiveFailures >= CIRCUIT_FAILURE_THRESHOLD) {
                circuit.consecutiveFailures = 0;
                circuit.openCount = Math.min(circuit.openCount + 1, 3);
                long multiplier = 1L << Math.max(0, circuit.openCount - 1);
                long cooldown = Math.min(CIRCUIT_MAX_OPEN_MS, CIRCUIT_BASE_OPEN_MS * multiplier);
                circuit.openUntilElapsedMs = SystemClock.elapsedRealtime() + cooldown;
            }
            endpointCircuits.put(endpoint, circuit);
        }
    }

    private void resetEndpointCircuits() {
        endpointCircuits.clear();
    }

    private WebResourceResponse packagedResource(Uri uri) {
        try {
            if (uri == null || !SHELL_HOST.equalsIgnoreCase(uri.getHost())) return null;
            String path = uri.getPath();
            if (path == null || path.isEmpty() || TABLET_PATH.equals(path)) {
                path = "/index.html";
            }
            if (!(path.equals("/index.html") || path.startsWith("/static/"))
                    || path.contains("..")) {
                return null;
            }
            String assetPath = "kiosk" + path;
            String mimeType = mimeTypeFor(path);
            String encoding = mimeType.startsWith("text/")
                    || mimeType.contains("javascript")
                    || mimeType.contains("json")
                    ? "UTF-8"
                    : null;
            Map<String, String> responseHeaders = new HashMap<>();
            responseHeaders.put("Cache-Control", "no-store, max-age=0");
            responseHeaders.put("Pragma", "no-cache");
            responseHeaders.put("X-Content-Type-Options", "nosniff");
            return new WebResourceResponse(
                    mimeType,
                    encoding,
                    200,
                    "OK",
                    responseHeaders,
                    getAssets().open(assetPath)
            );
        } catch (Exception ignored) {
            return null;
        }
    }

    private boolean isGoogleMapsResource(Uri uri) {
        if (uri == null || !"https".equalsIgnoreCase(uri.getScheme())) return false;
        String host = uri.getHost();
        if (host == null) return false;
        host = host.toLowerCase(Locale.ROOT);
        return host.equals("google.com")
                || host.endsWith(".google.com")
                || host.equals("gstatic.com")
                || host.endsWith(".gstatic.com")
                || host.equals("googleapis.com")
                || host.endsWith(".googleapis.com")
                || host.equals("googleusercontent.com")
                || host.endsWith(".googleusercontent.com")
                || host.equals("ggpht.com")
                || host.endsWith(".ggpht.com");
    }

    private String mimeTypeFor(String path) {
        if (path.endsWith(".wasm")) return "application/wasm";
        if (path.endsWith(".mjs") || path.endsWith(".js")) return "text/javascript";
        if (path.endsWith(".onnx")) return "application/octet-stream";
        if (path.endsWith(".json") || path.endsWith(".webmanifest")) return "application/json";
        String extension = MimeTypeMap.getFileExtensionFromUrl(path);
        String detected = MimeTypeMap.getSingleton().getMimeTypeFromExtension(extension);
        return detected == null ? "application/octet-stream" : detected;
    }

    private List<String> endpointCandidates() {
        Set<String> candidates = new LinkedHashSet<>();
        if (!activeBaseUrl.isEmpty() && isEndpointEnabled(activeBaseUrl)) {
            candidates.add(activeBaseUrl);
        }
        if (isLocalEnabled()) candidates.add(getLocalUrl());
        if (isPublicEnabled()) candidates.add(getPublicUrl());
        List<String> available = new ArrayList<>();
        for (String endpoint : candidates) {
            if (canAttemptEndpoint(endpoint)) available.add(endpoint);
        }
        return available;
    }

    private List<String> requestCandidates(String method) {
        List<String> candidates = endpointCandidates();
        if (!"POST".equals(method) || !activeBaseUrl.isEmpty()) return candidates;
        List<String> selected = new ArrayList<>();
        String localUrl = getLocalUrl();
        String publicUrl = getPublicUrl();
        if (candidates.contains(localUrl) && probe(localUrl)) {
            selected.add(localUrl);
        } else if (candidates.contains(publicUrl) && probe(publicUrl)) {
            selected.add(publicUrl);
        }
        return selected;
    }

    private String proxyApiRequest(String requestJson) {
        String inFlightPostKey = null;
        try {
            JSONObject requestPayload = new JSONObject(requestJson);
            String method = requestPayload.optString("method", "GET").toUpperCase();
            if (!("GET".equals(method) || "POST".equals(method) || "PUT".equals(method)
                    || "PATCH".equals(method) || "DELETE".equals(method))) {
                throw new IllegalArgumentException("Metodo nao permitido na bridge do quiosque.");
            }
            Uri original = Uri.parse(requestPayload.optString("url"));
            if (!SHELL_HOST.equalsIgnoreCase(original.getHost())
                    || original.getPath() == null
                    || !original.getPath().startsWith("/api/v1/")) {
                throw new IllegalArgumentException("Destino fora da API do quiosque.");
            }
            boolean faceProvisionRequest = FACE_PROVISION_PATH.equals(original.getPath());
            String path = original.getEncodedPath();
            if (original.getEncodedQuery() != null) {
                path += "?" + original.getEncodedQuery();
            }
            if ("POST".equals(method)) {
                inFlightPostKey = postRequestKey(path, requestPayload.optString("body", ""));
                if (!inFlightPostRequests.add(inFlightPostKey)) {
                    inFlightPostKey = null;
                    return safeNetworkError("Uma solicitacao de envio identica ja esta em andamento.");
                }
            }
            Exception lastError = null;
            for (String endpoint : requestCandidates(method)) {
                try {
                    JSONObject response = executeApiRequest(
                            endpoint,
                            path,
                            method,
                            requestPayload,
                            faceProvisionRequest
                    );
                    int status = response.optInt("status", 500);
                    if (status == 502 || status == 503 || status == 504) {
                        recordEndpointFailure(endpoint);
                        lastError = new IllegalStateException("Servidor temporariamente indisponivel.");
                        if ("POST".equals(method)) break;
                        continue;
                    }
                    recordEndpointSuccess(endpoint);
                    if (!faceProvisionRequest) activateEndpoint(endpoint);
                    return response.toString();
                } catch (Exception error) {
                    recordEndpointFailure(endpoint);
                    lastError = error;
                    // Nao repete POST em outro endpoint: a fila confirma por UUID antes de reenviar.
                    if ("POST".equals(method)) break;
                }
            }
            if (faceProvisionRequest) {
                scheduleHeartbeat(HEARTBEAT_MIN_INTERVAL_MS);
            } else {
                deactivateEndpoint();
                handler.post(LauncherActivity.this::selectAndLoad);
            }
            throw lastError == null
                    ? new IllegalStateException("Nenhum servidor configurado esta disponivel.")
                    : lastError;
        } catch (Exception error) {
            return safeNetworkError("Servidor indisponivel. O registro permanece salvo no aparelho.");
        } finally {
            if (inFlightPostKey != null) inFlightPostRequests.remove(inFlightPostKey);
        }
    }

    private boolean isFaceProvisionRequest(String requestJson) {
        if (!faceRefreshRunning.get()) return false;
        try {
            JSONObject request = new JSONObject(requestJson == null ? "{}" : requestJson);
            if (!"POST".equalsIgnoreCase(request.optString("method", "GET"))) return false;
            Uri uri = Uri.parse(request.optString("url", ""));
            return SHELL_HOST.equalsIgnoreCase(uri.getHost())
                    && FACE_PROVISION_PATH.equals(uri.getPath());
        } catch (Exception ignored) {
            return false;
        }
    }

    private void selectAndLoad() {
        selectAndLoad(false);
    }

    private String safeNetworkError(String message) {
        JSONObject response = new JSONObject();
        try {
            response.put("error", message);
            return response.toString();
        } catch (Exception ignored) {
            return "{\"error\":\"Servidor indisponivel.\"}";
        }
    }

    private String postRequestKey(String path, String body) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        digest.update((path == null ? "" : path).getBytes(StandardCharsets.UTF_8));
        digest.update((byte) 0);
        digest.update((body == null ? "" : body).getBytes(StandardCharsets.UTF_8));
        return android.util.Base64.encodeToString(
                digest.digest(),
                android.util.Base64.NO_WRAP | android.util.Base64.NO_PADDING
        );
    }

    private JSONObject executeApiRequest(
            String endpoint,
            String path,
            String method,
            JSONObject requestPayload,
            boolean faceProvisionRequest
    ) throws Exception {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(endpoint + path).openConnection();
            if (faceProvisionRequest) faceRefreshConnections.add(connection);
            connection.setRequestMethod(method);
            connection.setConnectTimeout(3000);
            connection.setReadTimeout(10_000);
            connection.setUseCaches(false);
            connection.setInstanceFollowRedirects(true);
            connection.setRequestProperty("Accept-Encoding", "identity");
            JSONObject requestHeaders = requestPayload.optJSONObject("headers");
            if (requestHeaders != null) {
                Iterator<String> keys = requestHeaders.keys();
                while (keys.hasNext()) {
                    String name = keys.next();
                    if ("Content-Type".equalsIgnoreCase(name)
                            || "Accept".equalsIgnoreCase(name)
                            || "X-CSRFToken".equalsIgnoreCase(name)
                            || "X-Device-Id".equalsIgnoreCase(name)
                            || "X-Device-Credential".equalsIgnoreCase(name)) {
                        connection.setRequestProperty(name, requestHeaders.optString(name));
                    }
                }
            }
            if (!"GET".equals(method)) {
                byte[] requestBody = requestPayload.optString("body", "")
                        .getBytes(StandardCharsets.UTF_8);
                connection.setDoOutput(true);
                connection.setFixedLengthStreamingMode(requestBody.length);
                try (OutputStream output = connection.getOutputStream()) {
                    output.write(requestBody);
                }
            }
            int status = connection.getResponseCode();
            byte[] body = readAll(
                    status >= 400 ? connection.getErrorStream() : connection.getInputStream()
            );
            JSONObject response = new JSONObject();
            response.put("status", status);
            response.put("status_text", String.valueOf(connection.getResponseMessage()));
            response.put(
                    "body_base64",
                    android.util.Base64.encodeToString(body, android.util.Base64.NO_WRAP)
            );
            JSONObject responseHeaders = new JSONObject();
            String contentType = connection.getContentType();
            if (contentType != null) responseHeaders.put("content-type", contentType);
            response.put("headers", responseHeaders);
            return response;
        } finally {
            if (connection != null) {
                faceRefreshConnections.remove(connection);
                connection.disconnect();
            }
        }
    }

    private void activateEndpoint(String endpoint) {
        if (activityDestroyed.get() || faceRefreshRunning.get()
                || endpoint == null || endpoint.isEmpty()
                || endpoint.equals(activeBaseUrl)) return;
        activeBaseUrl = endpoint;
        consecutiveProbeFailures = 0;
        preferences.edit().putString(PREF_LAST_URL, endpoint).apply();
        runOnUiThread(() -> {
            if (activityDestroyed.get()) return;
            showStatus(
                    endpoint.equals(getLocalUrl())
                            ? "Conectado pela rede local"
                            : "Conectado pela internet"
            );
            notifyConnectionChanged();
        });
    }

    private void deactivateEndpoint() {
        if (activityDestroyed.get() || faceRefreshRunning.get() || activeBaseUrl.isEmpty()) return;
        activeBaseUrl = "";
        consecutiveProbeFailures = 0;
        runOnUiThread(() -> {
            if (activityDestroyed.get()) return;
            showStatus("Modo offline: batidas salvas neste aparelho.");
            notifyConnectionChanged();
        });
    }

    private void notifyConnectionChanged() {
        if (activityDestroyed.get() || faceRefreshRunning.get() || webView == null
                || isFinishing() || isDestroyed()) return;
        String mode = activeBaseUrl.isEmpty()
                ? "offline"
                : (isLocalMode() ? "local" : "public");
        String script = "window.dispatchEvent(new CustomEvent('kiosk-native-connection',"
                + "{detail:{mode:" + JSONObject.quote(mode)
                + ",online:" + (!activeBaseUrl.isEmpty()) + "}}));";
        webView.evaluateJavascript(script, null);
    }

    private void checkForUpdates() {
        checkForUpdates(false);
    }

    private void checkForUpdates(boolean userInitiated) {
        if (isOperationalFlowBusy()) {
            if (userInitiated) {
                showUpdateMessage("Aguarde a operacao atual do quiosque terminar.");
            }
            return;
        }
        if (webView == null || !updateGateRunning.compareAndSet(false, true)) {
            if (userInitiated) showUpdateMessage("Aguarde a verificacao atual terminar.");
            return;
        }
        webView.evaluateJavascript(updateSafetyScript(), result -> {
            updateGateRunning.set(false);
            if (!"true".equals(result)) {
                if (userInitiated) showPendingPunchesBeforeUpdateMessage();
                return;
            }
            checkForUpdatesAfterJsGate(userInitiated);
        });
    }

    private void checkForUpdatesAfterJsGate(boolean userInitiated) {
        if (isOperationalFlowBusy()) {
            if (userInitiated) showUpdateMessage("Aguarde a operacao atual do quiosque terminar.");
            return;
        }
        if (!updateCheckRunning.compareAndSet(false, true)) {
            if (userInitiated) showUpdateMessage("A verificacao de atualizacao ja esta em andamento.");
            return;
        }
        // Atualizacoes do APK usam sempre o host publico fixo. A escolha entre
        // rede local e internet continua valendo apenas para a operacao do ponto.
        final String endpoint = PUBLIC_DEFAULT;
        final JSONObject auth = deviceAuthPayload();
        if (auth == null) {
            updateCheckRunning.set(false);
            if (userInitiated) showUpdateMessage("Pareie este quiosque antes de verificar atualizacoes.");
            return;
        }
        networkExecutor.execute(() -> {
            try {
                auth.put("app_version", currentVersionName());
                auth.put("app_version_code", currentVersionCode());
                JSONObject response = postJson(endpoint + UPDATE_PATH, auth);
                JSONObject payload = response.optJSONObject("data");
                if (payload == null) payload = response;
                JSONObject update = payload.optJSONObject("atualizacao");
                if (update == null || !update.optBoolean("disponivel")) {
                    if (userInitiated) runOnUiThread(this::showCurrentVersionMessage);
                    return;
                }
                String version = update.optString("version");
                int expectedVersionCode = update.optInt("version_code");
                String expectedSha256 = update.optString("sha256");
                if (version.isEmpty() || expectedVersionCode <= currentVersionCode()) {
                    if (userInitiated) runOnUiThread(this::showCurrentVersionMessage);
                    return;
                }
                if (expectedSha256.isEmpty()) {
                    throw new IllegalStateException("Servidor nao informou o SHA-256 do APK.");
                }
                runOnUiThread(() -> showStatus("Baixando atualizacao " + version + "..."));
                File apk = downloadUpdate(endpoint, auth, version);
                if (!expectedSha256.equalsIgnoreCase(fileSha256(apk))) {
                    if (!apk.delete()) apk.deleteOnExit();
                    throw new IllegalStateException("SHA-256 do APK nao confere.");
                }
                validateDownloadedApk(apk, expectedVersionCode);
                runOnUiThread(() -> installApk(apk));
            } catch (Exception error) {
                runOnUiThread(() -> Toast.makeText(
                        LauncherActivity.this,
                        userInitiated
                                ? "Nao foi possivel verificar a atualizacao agora."
                                : "Atualizacao automatica indisponivel no momento.",
                        Toast.LENGTH_LONG
                ).show());
            } finally {
                updateCheckRunning.set(false);
            }
        });
    }

    private String updateSafetyScript() {
        return "(function(){try{return typeof window.KioskCanInstallUpdate==='function'"
                + "&&window.KioskCanInstallUpdate()===true;}catch(ignore){return false;}})();";
    }

    private void showPendingPunchesBeforeUpdateMessage() {
        showUpdateMessage("Sincronize as batidas pendentes antes de atualizar.");
    }

    private void showCurrentVersionMessage() {
        showUpdateMessage("Kiosque Fixo ja esta atualizado (" + currentVersionName() + ").");
    }

    private void showUpdateMessage(String message) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }

    private JSONObject deviceAuthPayload() {
        try {
            JSONObject device = new JSONObject(preferences.getString(PREF_DEVICE, ""));
            String identifier = device.optString("identificador_unico");
            String key = device.optString("chave");
            if (identifier.isEmpty() || key.isEmpty()) return null;
            JSONObject payload = new JSONObject();
            payload.put("identificador_unico", identifier);
            payload.put("chave", key);
            return payload;
        } catch (Exception ignored) {
            return null;
        }
    }

    private String currentVersionName() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (PackageManager.NameNotFoundException ignored) {
            return "";
        }
    }

    private long currentVersionCode() {
        try {
            android.content.pm.PackageInfo info = getPackageManager().getPackageInfo(getPackageName(), 0);
            return Build.VERSION.SDK_INT >= Build.VERSION_CODES.P
                    ? info.getLongVersionCode() : info.versionCode;
        } catch (PackageManager.NameNotFoundException ignored) {
            return 0;
        }
    }

    private void validateDownloadedApk(File apk, int expectedVersionCode) {
        android.content.pm.PackageInfo info = getPackageManager().getPackageArchiveInfo(apk.getAbsolutePath(), 0);
        if (info == null || !getPackageName().equals(info.packageName)) {
            throw new IllegalStateException("Pacote de atualizacao invalido.");
        }
        long downloadedVersionCode = Build.VERSION.SDK_INT >= Build.VERSION_CODES.P
                ? info.getLongVersionCode() : info.versionCode;
        if (downloadedVersionCode != expectedVersionCode
                || downloadedVersionCode <= currentVersionCode()) {
            throw new IllegalStateException("VersionCode da atualizacao invalido.");
        }
    }

    private JSONObject postJson(String target, JSONObject payload) throws Exception {
        HttpURLConnection connection = openJsonPost(target, payload);
        try {
            int status = connection.getResponseCode();
            byte[] body = readAll(status >= 400 ? connection.getErrorStream() : connection.getInputStream());
            if (status < 200 || status >= 300) {
                throw new IllegalStateException("Servidor respondeu " + status + ".");
            }
            return new JSONObject(new String(body, StandardCharsets.UTF_8));
        } finally {
            connection.disconnect();
        }
    }

    private File downloadUpdate(String endpoint, JSONObject auth, String version) throws Exception {
        HttpURLConnection connection = openJsonPost(endpoint + UPDATE_DOWNLOAD_PATH, auth);
        try {
            int status = connection.getResponseCode();
            if (status < 200 || status >= 300) {
                throw new IllegalStateException("Download respondeu " + status + ".");
            }
            File directory = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
            if (directory == null) directory = getCacheDir();
            File apk = new File(directory, "Kiosque-Fixo-" + version + ".apk");
            try (InputStream input = connection.getInputStream(); OutputStream output = new FileOutputStream(apk)) {
                copy(input, output);
            }
            return apk;
        } finally {
            connection.disconnect();
        }
    }

    private HttpURLConnection openJsonPost(String target, JSONObject payload) throws Exception {
        HttpURLConnection connection = (HttpURLConnection) new URL(target).openConnection();
        connection.setRequestMethod("POST");
        connection.setConnectTimeout(5000);
        connection.setReadTimeout(30_000);
        connection.setDoOutput(true);
        connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        byte[] body = payload.toString().getBytes(StandardCharsets.UTF_8);
        connection.setFixedLengthStreamingMode(body.length);
        try (OutputStream output = connection.getOutputStream()) {
            output.write(body);
        }
        return connection;
    }

    private byte[] readAll(InputStream input) throws Exception {
        if (input == null) return new byte[0];
        try (InputStream stream = input; ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            copy(stream, output);
            return output.toByteArray();
        }
    }

    private void copy(InputStream input, OutputStream output) throws Exception {
        byte[] buffer = new byte[64 * 1024];
        int read;
        while ((read = input.read(buffer)) != -1) output.write(buffer, 0, read);
    }

    private String fileSha256(File file) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream input = new FileInputStream(file)) {
            byte[] buffer = new byte[64 * 1024];
            int read;
            while ((read = input.read(buffer)) != -1) digest.update(buffer, 0, read);
        }
        StringBuilder hex = new StringBuilder();
        for (byte value : digest.digest()) hex.append(String.format("%02X", value));
        return hex.toString();
    }

    private void installApk(File apk) {
        if (apk == null || !apk.exists()) return;
        if (isOperationalFlowBusy()) {
            pendingInstallFile = apk;
            showStatus("Atualizacao pronta. A instalacao aguardara a sincronizacao terminar.");
            handler.postDelayed(this::resumePendingInstallWhenIdle, 5_000L);
            return;
        }
        if (!installGateRunning.compareAndSet(false, true)) {
            pendingInstallFile = apk;
            return;
        }
        pendingInstallFile = apk;
        webView.evaluateJavascript(updateSafetyScript(), result -> {
            installGateRunning.set(false);
            if (!"true".equals(result)) {
                showPendingPunchesBeforeUpdateMessage();
                handler.postDelayed(this::resumePendingInstallWhenIdle, HEARTBEAT_MIN_INTERVAL_MS);
                return;
            }
            if (isOperationalFlowBusy()) {
                handler.postDelayed(this::resumePendingInstallWhenIdle, 5_000L);
                return;
            }
            File allowedApk = pendingInstallFile;
            pendingInstallFile = null;
            installApkAfterJsGate(allowedApk);
        });
    }

    private void installApkAfterJsGate(File apk) {
        if (apk == null || !apk.exists()) return;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                && !getPackageManager().canRequestPackageInstalls()) {
            pendingInstallFile = apk;
            leaveLockTaskForSystemPrompt();
            Intent permissionIntent = new Intent(
                    android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + getPackageName())
            );
            startActivityForResult(permissionIntent, REQUEST_INSTALL_PERMISSION);
            return;
        }
        PackageInstaller installer = getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(
                PackageInstaller.SessionParams.MODE_FULL_INSTALL
        );
        params.setAppPackageName(getPackageName());
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            DevicePolicyManager policy = (DevicePolicyManager) getSystemService(DEVICE_POLICY_SERVICE);
            if (policy != null && policy.isDeviceOwnerApp(getPackageName())) {
                params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
            }
        }
        int sessionId = -1;
        try {
            sessionId = installer.createSession(params);
            activeInstallSessionId = sessionId;
            activeInstallNonce = UUID.randomUUID().toString();
            try (PackageInstaller.Session session = installer.openSession(sessionId)) {
                try (InputStream input = new FileInputStream(apk);
                     OutputStream output = session.openWrite("base.apk", 0, apk.length())) {
                    copy(input, output);
                    session.fsync(output);
                }
                int flags = PendingIntent.FLAG_UPDATE_CURRENT;
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) flags |= PendingIntent.FLAG_MUTABLE;
                PendingIntent callback = PendingIntent.getBroadcast(
                        this,
                        sessionId,
                        new Intent(INSTALL_STATUS_ACTION)
                                .setPackage(getPackageName())
                                .putExtra(
                                        INSTALL_STATUS_NONCE_EXTRA,
                                        activeInstallNonce
                                )
                                .putExtra(PackageInstaller.EXTRA_SESSION_ID, sessionId),
                        flags
                );
                session.commit(callback.getIntentSender());
            }
        } catch (Exception error) {
            activeInstallSessionId = -1;
            activeInstallNonce = "";
            if (sessionId >= 0) installer.abandonSession(sessionId);
            Toast.makeText(this, "Falha ao iniciar a instalacao.", Toast.LENGTH_LONG).show();
        }
    }

    private void resumePendingInstallWhenIdle() {
        File apk = pendingInstallFile;
        if (apk == null || !apk.exists()) {
            pendingInstallFile = null;
            return;
        }
        if (isOperationalFlowBusy()) {
            handler.postDelayed(this::resumePendingInstallWhenIdle, 5_000L);
            return;
        }
        pendingInstallFile = null;
        installApk(apk);
    }

    private boolean isOperationalFlowBusy() {
        return manualSyncRunning.get()
                || faceRefreshRunning.get()
                || connectionSelectionRunning.get()
                || punchConfirmationActive.get()
                || !inFlightPostRequests.isEmpty();
    }

    private void leaveLockTaskForSystemPrompt() {
        try {
            stopLockTask();
        } catch (Exception ignored) {
            // O aparelho pode nao estar em Lock Task Mode.
        }
    }

    @SuppressLint("UnspecifiedRegisterReceiverFlag")
    private void registerInstallStatusReceiver() {
        IntentFilter filter = new IntentFilter(INSTALL_STATUS_ACTION);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            registerReceiver(installStatusReceiver, filter, Context.RECEIVER_NOT_EXPORTED);
        } else {
            registerReceiver(installStatusReceiver, filter, INSTALL_STATUS_PERMISSION, null);
        }
    }

    private boolean isTrustedInstallStatusIntent(Intent intent) {
        if (intent == null || !getPackageName().equals(intent.getPackage())) return false;
        ComponentName component = intent.getComponent();
        if (component != null && !getPackageName().equals(component.getPackageName())) {
            return false;
        }
        int sessionId = intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1);
        String nonce = intent.getStringExtra(INSTALL_STATUS_NONCE_EXTRA);
        return sessionId >= 0
                && sessionId == activeInstallSessionId
                && activeInstallNonce.equals(nonce);
    }

    private boolean isTrustedInstallerIntent(Intent confirmation) {
        ComponentName component = confirmation.resolveActivity(getPackageManager());
        if (component == null) return false;
        try {
            ApplicationInfo info = getPackageManager().getApplicationInfo(
                    component.getPackageName(),
                    0
            );
            return (info.flags & ApplicationInfo.FLAG_SYSTEM) != 0;
        } catch (PackageManager.NameNotFoundException error) {
            return false;
        }
    }

    private void requestSettingsAccess() {
        KeyguardManager keyguard = (KeyguardManager) getSystemService(KEYGUARD_SERVICE);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP
                && keyguard != null && keyguard.isKeyguardSecure()) {
            Intent intent = keyguard.createConfirmDeviceCredentialIntent(
                    "Configuracao do quiosque",
                    "Confirme o bloqueio do aparelho para alterar as conexoes."
            );
            if (intent != null) {
                startActivityForResult(intent, REQUEST_SETTINGS_ACCESS);
                return;
            }
        }
        showConnectionSettings();
    }

    private void showConnectionSettings() {
        LinearLayout content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(dp(20), dp(8), dp(20), 0);
        CheckBox publicEnabled = connectionToggle(
                content,
                "Usar serviço pela internet",
                isPublicEnabled()
        );
        EditText publicInput = connectionInput(content, "Servico pela internet", getPublicUrl());
        CheckBox localEnabled = connectionToggle(
                content,
                "Usar servidor da rede local",
                isLocalEnabled()
        );
        EditText localInput = connectionInput(content, "Servidor da rede local", getLocalUrl());
        publicInput.setEnabled(publicEnabled.isChecked());
        localInput.setEnabled(localEnabled.isChecked());
        publicEnabled.setOnCheckedChangeListener(
                (button, checked) -> publicInput.setEnabled(checked)
        );
        localEnabled.setOnCheckedChangeListener(
                (button, checked) -> localInput.setEnabled(checked)
        );
        TextView hint = new TextView(this);
        hint.setText(
                "Ative somente as conexoes que deseja usar. Pelo menos uma deve "
                        + "permanecer ativa. O endereco publico exige HTTPS; HTTP local "
                        + "e aceito somente para IP privado."
        );
        hint.setTextColor(Color.DKGRAY);
        hint.setTextSize(12);
        hint.setPadding(0, dp(10), 0, 0);
        content.addView(hint);
        TextView version = new TextView(this);
        version.setText("Versao instalada: " + currentVersionName());
        version.setTextColor(Color.DKGRAY);
        version.setTextSize(12);
        version.setPadding(0, dp(14), 0, dp(4));
        content.addView(version);
        Button updateButton = new Button(this);
        updateButton.setAllCaps(false);
        updateButton.setText("Verificar atualizacao do APK");
        updateButton.setOnClickListener(view -> checkForUpdates(true));
        content.addView(updateButton);
        Button refreshFacesButton = new Button(this);
        refreshFacesButton.setAllCaps(false);
        refreshFacesButton.setText("Atualizar faciais locais");
        refreshFacesButton.setOnClickListener(view -> refreshOfflineFaces());
        content.addView(refreshFacesButton);
        final AlertDialog[] settingsDialogRef = new AlertDialog[1];
        Button enrollFaceButton = new Button(this);
        enrollFaceButton.setAllCaps(false);
        enrollFaceButton.setText("Cadastrar/recadastrar facial");
        enrollFaceButton.setOnClickListener(view -> {
            dialogDismissAndOpenBiometricEnrollment(settingsDialogRef[0]);
        });
        content.addView(enrollFaceButton);

        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("Conexoes do quiosque")
                .setView(content)
                .setNegativeButton("Cancelar", null)
                .setNeutralButton("Testar", null)
                .setPositiveButton("Salvar e conectar", null)
                .create();
        settingsDialogRef[0] = dialog;
        dialog.setOnShowListener(ignored -> {
            dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(view -> {
                if (faceRefreshRunning.get()) {
                    Toast.makeText(
                            this,
                            "Aguarde a atualizacao dos cadastros faciais terminar.",
                            Toast.LENGTH_LONG
                    ).show();
                    return;
                }
                if (!publicEnabled.isChecked() && !localEnabled.isChecked()) {
                    Toast.makeText(this, "Ative ao menos uma conexao.", Toast.LENGTH_LONG).show();
                    return;
                }
                String publicUrl = publicEnabled.isChecked()
                        ? validatePublicUrl(publicInput) : getPublicUrl();
                String localUrl = localEnabled.isChecked()
                        ? validateLocalUrl(localInput) : getLocalUrl();
                if (publicUrl == null || localUrl == null) return;
                testConfiguredConnections(
                        publicUrl,
                        localUrl,
                        publicEnabled.isChecked(),
                        localEnabled.isChecked()
                );
            });
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
                if (faceRefreshRunning.get()) {
                    Toast.makeText(
                            this,
                            "Aguarde a atualizacao dos cadastros faciais terminar.",
                            Toast.LENGTH_LONG
                    ).show();
                    return;
                }
                if (!publicEnabled.isChecked() && !localEnabled.isChecked()) {
                    Toast.makeText(this, "Ative ao menos uma conexao.", Toast.LENGTH_LONG).show();
                    return;
                }
                String publicUrl = publicEnabled.isChecked()
                        ? validatePublicUrl(publicInput) : getPublicUrl();
                String localUrl = localEnabled.isChecked()
                        ? validateLocalUrl(localInput) : getLocalUrl();
                if (publicUrl == null || localUrl == null) return;
                preferences.edit()
                        .putString(PREF_PUBLIC_URL, publicUrl)
                        .putString(PREF_LOCAL_URL, localUrl)
                        .putBoolean(PREF_PUBLIC_ENABLED, publicEnabled.isChecked())
                        .putBoolean(PREF_LOCAL_ENABLED, localEnabled.isChecked())
                        .apply();
                resetEndpointCircuits();
                dialog.dismiss();
                activeBaseUrl = "";
                selectAndLoad(true);
            });
        });
        dialog.show();
    }

    private void dialogDismissAndOpenBiometricEnrollment(AlertDialog dialog) {
        if (webView == null || isFinishing() || isDestroyed()) return;
        // O botao e instalado dentro do dialog de configuracao; fecha-lo antes
        // de abrir a selecao/camera evita manter controles nativos sobre a WebView.
        runOnUiThread(() -> {
            if (dialog != null) dialog.dismiss();
            handler.postDelayed(() -> {
                if (webView != null && !isFinishing() && !isDestroyed()) {
                    webView.evaluateJavascript(
                            "window.KioskOpenBiometricEnrollment&&window.KioskOpenBiometricEnrollment();",
                            null
                    );
                }
            }, 250L);
        });
    }

    private CheckBox connectionToggle(LinearLayout parent, String label, boolean enabled) {
        CheckBox toggle = new CheckBox(this);
        toggle.setText(label);
        toggle.setTextColor(Color.BLACK);
        toggle.setTextSize(14);
        toggle.setChecked(enabled);
        toggle.setPadding(0, dp(10), 0, 0);
        parent.addView(toggle);
        return toggle;
    }

    private EditText connectionInput(LinearLayout parent, String label, String value) {
        TextView textLabel = new TextView(this);
        textLabel.setText(label);
        textLabel.setTextColor(Color.BLACK);
        textLabel.setTextSize(14);
        textLabel.setPadding(0, dp(10), 0, dp(4));
        parent.addView(textLabel);
        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setText(value);
        input.setSelectAllOnFocus(true);
        input.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        parent.addView(input, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
        ));
        return input;
    }

    private String validatePublicUrl(EditText input) {
        String value = normalizeBaseUrl(input.getText().toString());
        if (value == null || !value.toLowerCase().startsWith("https://")) {
            input.setError("Informe um endereco HTTPS valido.");
            return null;
        }
        return value;
    }

    private String validateLocalUrl(EditText input) {
        String value = normalizeBaseUrl(input.getText().toString());
        if (value == null) {
            input.setError("Informe um endereco HTTP ou HTTPS valido.");
            return null;
        }
        try {
            URI uri = URI.create(value);
            if ("http".equalsIgnoreCase(uri.getScheme()) && !isPrivateHost(uri.getHost())) {
                input.setError("HTTP e permitido somente para IP de rede privada.");
                return null;
            }
        } catch (Exception error) {
            input.setError("Endereco local invalido.");
            return null;
        }
        return value;
    }

    private String normalizeBaseUrl(String rawValue) {
        String value = rawValue == null ? "" : rawValue.trim();
        while (value.endsWith("/")) value = value.substring(0, value.length() - 1);
        try {
            URI uri = URI.create(value);
            String scheme = uri.getScheme();
            if (scheme == null || uri.getHost() == null) return null;
            if (!"http".equalsIgnoreCase(scheme) && !"https".equalsIgnoreCase(scheme)) return null;
            if (uri.getPath() != null && !uri.getPath().isEmpty()) return null;
            return value;
        } catch (Exception ignored) {
            return null;
        }
    }

    private boolean isPrivateHost(String host) {
        if (host == null) return false;
        if ("localhost".equalsIgnoreCase(host)) return true;
        String[] parts = host.split("\\.");
        if (parts.length != 4) return false;
        try {
            int a = Integer.parseInt(parts[0]);
            int b = Integer.parseInt(parts[1]);
            return a == 10 || a == 127 || (a == 192 && b == 168)
                    || (a == 172 && b >= 16 && b <= 31)
                    || (a == 169 && b == 254);
        } catch (NumberFormatException ignored) {
            return false;
        }
    }

    private void testConfiguredConnections(
            String publicUrl,
            String localUrl,
            boolean publicEnabled,
            boolean localEnabled
    ) {
        Toast.makeText(this, "Testando conexoes...", Toast.LENGTH_SHORT).show();
        networkExecutor.execute(() -> {
            boolean publicOk = publicEnabled && probe(publicUrl, true);
            boolean localOk = localEnabled && probe(localUrl, true);
            runOnUiThread(() -> Toast.makeText(
                    this,
                    "Internet: " + (publicEnabled ? (publicOk ? "OK" : "indisponivel") : "desativada")
                            + " | Rede local: "
                            + (localEnabled ? (localOk ? "OK" : "indisponivel") : "desativada"),
                    Toast.LENGTH_LONG
            ).show());
        });
    }

    private String getPublicUrl() {
        return preferences.getString(PREF_PUBLIC_URL, PUBLIC_DEFAULT);
    }

    private String getLocalUrl() {
        return preferences.getString(PREF_LOCAL_URL, LOCAL_DEFAULT);
    }

    private boolean isPublicEnabled() {
        return preferences.getBoolean(PREF_PUBLIC_ENABLED, true);
    }

    private boolean isLocalEnabled() {
        return preferences.getBoolean(PREF_LOCAL_ENABLED, true);
    }

    private boolean isEndpointEnabled(String endpoint) {
        if (endpoint == null || endpoint.isEmpty()) return false;
        return (isLocalEnabled() && endpoint.equals(getLocalUrl()))
                || (isPublicEnabled() && endpoint.equals(getPublicUrl()));
    }

    private void showStatus(String message) {
        connectionStatus.setText(message);
        connectionStatus.setVisibility(View.VISIBLE);
        handler.removeCallbacks(hideConnectionStatus);
        if (message.startsWith("Conectado")) handler.postDelayed(hideConnectionStatus, 3500);
    }

    private final Runnable hideConnectionStatus = () -> connectionStatus.setVisibility(View.GONE);

    private GradientDrawable roundedBackground(int color, int radiusDp) {
        GradientDrawable drawable = new GradientDrawable();
        drawable.setColor(color);
        drawable.setCornerRadius(dp(radiusDp));
        drawable.setStroke(dp(1), Color.argb(160, 90, 99, 112));
        return drawable;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void enterImmersiveMode() {
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                        | View.SYSTEM_UI_FLAG_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
        );
    }

    private void maybeStartLockTask() {
        try {
            DevicePolicyManager policy = (DevicePolicyManager) getSystemService(DEVICE_POLICY_SERVICE);
            if (policy == null || !policy.isLockTaskPermitted(getPackageName())) return;
            ActivityManager manager = (ActivityManager) getSystemService(Context.ACTIVITY_SERVICE);
            if (manager == null) return;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M
                    && manager.getLockTaskModeState() != ActivityManager.LOCK_TASK_MODE_NONE) return;
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M && manager.isInLockTaskMode()) return;
            startLockTask();
        } catch (Exception ignored) {
            // Lock Task so e ativado quando autorizado pela politica do aparelho.
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        enterImmersiveMode();
        maybeStartLockTask();
        selectAndLoad(false);
    }

    @Override
    public void onBackPressed() {
        // O terminal fixo nao navega para fora do fluxo de ponto.
    }

    @Override
    protected void onDestroy() {
        long operationId = activeFaceRefreshOperationId;
        if (isFaceRefreshOperationActive(operationId)) {
            cancelOfflineFaceRefreshInJavascript(operationId);
        }
        activityDestroyed.set(true);
        faceRefreshGeneration.incrementAndGet();
        activeFaceRefreshOperationId = 0L;
        faceRefreshRunning.set(false);
        clearFaceRefreshTimeout();
        handler.removeCallbacksAndMessages(null);
        if (networkCallbackRegistered && connectivityManager != null && networkCallback != null) {
            try {
                connectivityManager.unregisterNetworkCallback(networkCallback);
            } catch (RuntimeException ignored) {
                // Callback ja removido ou servico de conectividade encerrado.
            }
            networkCallbackRegistered = false;
        }
        networkExecutor.shutdownNow();
        disconnectFaceRefreshConnections();
        shutdownFaceRefreshExecutor();
        trustedWebViewUrl = "";
        if (webView != null) webView.destroy();
        try {
            unregisterReceiver(installStatusReceiver);
        } catch (IllegalArgumentException ignored) {
            // Receiver ja removido pelo Android durante a atualizacao.
        }
        super.onDestroy();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQUEST_WEB_PERMISSIONS && pendingWebPermission != null) {
            boolean cameraGranted = checkSelfPermissionCompat(Manifest.permission.CAMERA)
                    == PackageManager.PERMISSION_GRANTED;
            if (cameraGranted) {
                pendingWebPermission.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
            }
            else pendingWebPermission.deny();
            pendingWebPermission = null;
        } else if (requestCode == REQUEST_GEOLOCATION && pendingGeolocationCallback != null) {
            boolean locationGranted = checkSelfPermissionCompat(Manifest.permission.ACCESS_FINE_LOCATION)
                    == PackageManager.PERMISSION_GRANTED
                    || checkSelfPermissionCompat(Manifest.permission.ACCESS_COARSE_LOCATION)
                    == PackageManager.PERMISSION_GRANTED;
            pendingGeolocationCallback.invoke(pendingGeolocationOrigin, locationGranted, false);
            pendingGeolocationCallback = null;
            pendingGeolocationOrigin = null;
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQUEST_SETTINGS_ACCESS && resultCode == RESULT_OK) {
            showConnectionSettings();
        } else if (requestCode == REQUEST_INSTALL_PERMISSION && pendingInstallFile != null
                && (Build.VERSION.SDK_INT < Build.VERSION_CODES.O
                || getPackageManager().canRequestPackageInstalls())) {
            resumePendingInstallWhenIdle();
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        Uri deepLink = intent == null ? null : intent.getData();
        if (deepLink != null && !isTrustedTabletUri(deepLink)) {
            if (webView != null) {
                trustedWebViewUrl = "";
                webView.loadUrl(INTERNAL_START_URL);
            }
            return;
        }
        setIntent(intent);
    }

    private class KioskWebViewClient extends WebViewClient {
        @Override
        public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
            super.onPageStarted(view, url, favicon);
            trustedWebViewUrl = isTrustedTabletUri(Uri.parse(url)) ? url : "";
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            WebResourceResponse packaged = packagedResource(request.getUrl());
            if (packaged != null) return packaged;
            Uri uri = request.getUrl();
            if (isGoogleMapsResource(uri)) {
                return super.shouldInterceptRequest(view, request);
            }
            if (uri != null && ("http".equalsIgnoreCase(uri.getScheme())
                    || "https".equalsIgnoreCase(uri.getScheme()))) {
                return new WebResourceResponse(
                        "text/plain",
                        "UTF-8",
                        new java.io.ByteArrayInputStream(new byte[0])
                );
            }
            return super.shouldInterceptRequest(view, request);
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            boolean internalShell = isTrustedTabletUri(uri);
            if (internalShell) return false;
            return request.isForMainFrame() || !isGoogleMapsResource(uri);
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, String url) {
            Uri uri = Uri.parse(url);
            boolean internalShell = isTrustedTabletUri(uri);
            return !internalShell && !isGoogleMapsResource(uri);
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            super.onPageFinished(view, url);
            if (!isTrustedTabletUri(Uri.parse(url))) {
                trustedWebViewUrl = "";
                view.stopLoading();
                view.loadUrl(INTERNAL_START_URL);
                return;
            }
            trustedWebViewUrl = url;
            consecutiveProbeFailures = 0;
            settingsButton.setVisibility(View.VISIBLE);
            settingsButton.bringToFront();
            syncButton.setVisibility(View.VISIBLE);
            syncButton.bringToFront();
            notifyConnectionChanged();
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            super.onReceivedError(view, request, error);
            if (request.isForMainFrame()) {
                settingsButton.setVisibility(View.VISIBLE);
                syncButton.setVisibility(View.VISIBLE);
                showStatus("Falha ao abrir os arquivos internos do quiosque.");
            }
        }

        @Override
        public void onReceivedError(WebView view, int errorCode, String description, String failingUrl) {
            super.onReceivedError(view, errorCode, description, failingUrl);
            settingsButton.setVisibility(View.VISIBLE);
            syncButton.setVisibility(View.VISIBLE);
            showStatus("Falha ao abrir os arquivos internos do quiosque.");
        }

        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse errorResponse) {
            super.onReceivedHttpError(view, request, errorResponse);
            if (request.isForMainFrame() && errorResponse.getStatusCode() >= 500) {
                settingsButton.setVisibility(View.VISIBLE);
                syncButton.setVisibility(View.VISIBLE);
                showStatus("Falha ao abrir os arquivos internos do quiosque.");
            }
        }
    }

    private boolean isTrustedTabletUri(Uri uri) {
        if (uri == null || uri.getHost() == null) return false;
        String path = uri.getPath() == null ? "" : uri.getPath();
        if (!TABLET_PATH.equals(path) && !path.startsWith("/tablet/")) return false;
        String host = uri.getHost();
        if (SHELL_HOST.equalsIgnoreCase(host)
                && "https".equalsIgnoreCase(uri.getScheme())) return true;
        try {
            Uri active = Uri.parse(activeBaseUrl);
            return active.getHost() != null
                    && active.getHost().equalsIgnoreCase(host)
                    && active.getScheme() != null
                    && active.getScheme().equalsIgnoreCase(uri.getScheme())
                    && (active.getPort() < 0 || active.getPort() == uri.getPort());
        } catch (RuntimeException ignored) {
            return false;
        }
    }

    private boolean isTrustedWebViewContext() {
        return !trustedWebViewUrl.isEmpty()
                && isTrustedTabletUri(Uri.parse(trustedWebViewUrl));
    }

    private boolean isTrustedOrigin(String origin) {
        try {
            Uri uri = Uri.parse(origin == null ? "" : origin);
            if (uri.getHost() == null) return false;
            if (SHELL_HOST.equalsIgnoreCase(uri.getHost())
                    && "https".equalsIgnoreCase(uri.getScheme())) return true;
            Uri active = Uri.parse(activeBaseUrl);
            return active.getHost() != null
                    && active.getHost().equalsIgnoreCase(uri.getHost())
                    && active.getScheme() != null
                    && active.getScheme().equalsIgnoreCase(uri.getScheme())
                    && (active.getPort() < 0 || active.getPort() == uri.getPort());
        } catch (RuntimeException ignored) {
            return false;
        }
    }

    private class KioskWebChromeClient extends WebChromeClient {
        @Override
        public void onPermissionRequest(PermissionRequest request) {
            runOnUiThread(() -> {
                if (!isTrustedOrigin(request.getOrigin() == null ? "" : request.getOrigin().toString())
                        || !isTrustedWebViewContext()) {
                    request.deny();
                    return;
                }
                List<String> missing = new ArrayList<>();
                for (String resource : request.getResources()) {
                    if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(resource)
                            && checkSelfPermissionCompat(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
                        missing.add(Manifest.permission.CAMERA);
                    }
                }
                if (missing.isEmpty() || Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
                    boolean videoRequested = false;
                    for (String resource : request.getResources()) {
                        videoRequested = videoRequested
                                || PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(resource);
                    }
                    if (videoRequested) {
                        request.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
                    } else {
                        request.deny();
                    }
                } else {
                    pendingWebPermission = request;
                    requestPermissions(missing.toArray(new String[0]), REQUEST_WEB_PERMISSIONS);
                }
            });
        }

        @Override
        public void onGeolocationPermissionsShowPrompt(
                String origin,
                GeolocationPermissions.Callback callback
        ) {
            if (!isTrustedOrigin(origin) || !isTrustedWebViewContext()) {
                callback.invoke(origin, false, false);
                return;
            }
            if (checkSelfPermissionCompat(Manifest.permission.ACCESS_FINE_LOCATION)
                    == PackageManager.PERMISSION_GRANTED || Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
                callback.invoke(origin, true, false);
                return;
            }
            pendingGeolocationOrigin = origin;
            pendingGeolocationCallback = callback;
            requestPermissions(
                    new String[]{Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION},
                    REQUEST_GEOLOCATION
            );
        }
    }

    private int checkSelfPermissionCompat(String permission) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return PackageManager.PERMISSION_GRANTED;
        return checkSelfPermission(permission);
    }

    private class KioskNativeBridge {
        @JavascriptInterface
        public void saveDeviceConfig(String value) {
            if (!isTrustedWebViewContext()) return;
            try {
                JSONObject device = new JSONObject(value == null ? "" : value);
                if (device.optString("identificador_unico").isEmpty()
                        || device.optString("chave").length() < 16) return;
                preferences.edit().putString(PREF_DEVICE, device.toString()).apply();
                handler.postDelayed(LauncherActivity.this::checkForUpdates, 10_000L);
            } catch (Exception ignored) {
                // Ignora dados que nao correspondem ao pareamento do terminal.
            }
        }

        @JavascriptInterface
        public boolean isLocalMode() {
            return LauncherActivity.this.isLocalMode();
        }

        @JavascriptInterface
        public boolean isStandaloneShell() {
            return true;
        }

        @JavascriptInterface
        public boolean hasServerConnection() {
            return !activeBaseUrl.isEmpty();
        }

        @JavascriptInterface
        public String connectionMode() {
            if (activeBaseUrl.isEmpty()) return "offline";
            return isLocalMode() ? "local" : "public";
        }

        @JavascriptInterface
        public void refreshFacesAfterEnrollment() {
            if (!isTrustedWebViewContext()) return;
            runOnUiThread(LauncherActivity.this::refreshOfflineFaces);
        }

        @JavascriptInterface
        public String getDeviceConfig() {
            if (!isTrustedWebViewContext()) return "";
            return preferences.getString(PREF_DEVICE, "");
        }

        @JavascriptInterface
        public String networkRequest(String requestJson) {
            if (!isTrustedWebViewContext()) return safeNetworkError("Origem WebView nao autorizada.");
            return proxyApiRequest(requestJson);
        }

        @JavascriptInterface
        public void networkRequestAsync(String requestJson, String requestId) {
            if (!isTrustedWebViewContext()) return;
            final String safeRequestJson = requestJson == null ? "" : requestJson;
            final String safeRequestId = requestId == null ? "" : requestId;
            ExecutorService requestExecutor = isFaceProvisionRequest(safeRequestJson)
                    ? currentFaceRefreshExecutor()
                    : networkExecutor;
            if (requestExecutor == null || activityDestroyed.get()) return;
            try {
                requestExecutor.execute(() -> {
                    String responseJson = proxyApiRequest(safeRequestJson);
                    runOnUiThread(() -> dispatchNetworkResponse(safeRequestId, responseJson));
                });
            } catch (RuntimeException error) {
                if (!activityDestroyed.get()) {
                    String responseJson = safeNetworkError(
                            "A fila de rede foi reiniciada. Tente novamente."
                    );
                    runOnUiThread(() -> dispatchNetworkResponse(safeRequestId, responseJson));
                }
            }
        }

        @JavascriptInterface
        public void reportSyncResult(String resultJson) {
            if (!isTrustedWebViewContext()) return;
            runOnUiThread(() -> finishManualSync(resultJson));
        }

        @JavascriptInterface
        public void reportFaceRefreshResult(String resultJson) {
            if (!isTrustedWebViewContext()) return;
            runOnUiThread(() -> finishOfflineFaceRefresh(resultJson));
        }

        @JavascriptInterface
        public void reportFaceRefreshResultForOperation(String resultJson, String operationId) {
            if (!isTrustedWebViewContext()) return;
            long parsedOperationId;
            try {
                parsedOperationId = Long.parseLong(operationId == null ? "" : operationId);
            } catch (NumberFormatException ignored) {
                parsedOperationId = 0L;
            }
            final long reportedOperationId = parsedOperationId;
            runOnUiThread(() -> finishOfflineFaceRefresh(resultJson, reportedOperationId));
        }

        @JavascriptInterface
        public void onPunchConfirmationShown(String uuidBatida) {
            if (!isTrustedWebViewContext()) return;
            runOnUiThread(() -> {
                punchConfirmationActive.set(true);
                handler.removeCallbacks(punchReturnFallback);
                handler.postDelayed(punchReturnFallback, PUNCH_RETURN_FALLBACK_MS);
            });
        }

        @JavascriptInterface
        public void onPunchHomeRestored() {
            if (!isTrustedWebViewContext()) return;
            punchConfirmationActive.set(false);
            handler.removeCallbacks(punchReturnFallback);
        }

        @JavascriptInterface
        public void openConnectionSettings() {
            if (!isTrustedWebViewContext()) return;
            runOnUiThread(LauncherActivity.this::requestSettingsAccess);
        }
    }

    private void dispatchNetworkResponse(String requestId, String responseJson) {
        if (webView == null || isFinishing() || isDestroyed()) return;
        String script = "(function(){"
                + "var callback=window.KioskNativeNetworkResponse;"
                + "if(typeof callback==='function'){callback("
                + JSONObject.quote(requestId) + ","
                + JSONObject.quote(responseJson) + ");}"
                + "})();";
        webView.evaluateJavascript(script, null);
    }
}
