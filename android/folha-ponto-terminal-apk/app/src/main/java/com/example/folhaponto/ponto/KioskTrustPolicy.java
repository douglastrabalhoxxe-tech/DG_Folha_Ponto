package com.example.folhaponto.ponto;

import java.net.URI;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * Política de confiança da ponte nativa do kiosque (KioskNative).
 *
 * J-01 do plano de auditoria: a ponte não pode confiar em origem HTTP. Em vez
 * de aceitar `activeBaseUrl` (que pode ser `http://10.0.0.199:5000`), a
 * política classifica a origem em três níveis:
 *
 *   HTTPS      — host = SHELL_HOST ou mesma origem da base ativa (ponte completa)
 *   LAN_HTTP   — http com allowLanHttp, IPv4 privado literal, mesma origem da
 *                base ativa (ponte BÁSICA; métodos sensíveis exigem HTTPS)
 *   NONE       — qualquer outra coisa (user@host, sufixo de domínio, outra
 *                porta, `javascript:`, `null`) — nenhuma ponte
 *
 * Java puro: testável sem Android (KioskTrustPolicyTest).
 */
final class KioskTrustPolicy {
    enum Level { NONE, LAN_HTTP, HTTPS }

    private static final Pattern IPV4 =
            Pattern.compile("^(25[0-5]|2[0-4]\\d|1?\\d?\\d)(\\.(25[0-5]|2[0-4]\\d|1?\\d?\\d)){3}$");

    private final String shellHost;        // ex.: host público HTTPS do portal
    private final URI activeBase;          // base ativa (pública ou local) configurada no pareamento
    private final boolean allowLanHttp;    // BuildConfig.DEBUG (false em release)

    KioskTrustPolicy(String shellHost, String activeBaseUrl, boolean allowLanHttp) {
        this.shellHost = shellHost == null ? "" : shellHost.toLowerCase(Locale.ROOT);
        this.activeBase = parse(activeBaseUrl);
        this.allowLanHttp = allowLanHttp;
    }

    Level levelFor(String url) {
        URI u = parse(url);
        if (u == null || u.getHost() == null || u.getRawUserInfo() != null) return Level.NONE;
        String scheme = u.getScheme() == null ? "" : u.getScheme().toLowerCase(Locale.ROOT);
        String host = u.getHost().toLowerCase(Locale.ROOT);

        if (scheme.equals("https")) {
            if (host.equals(shellHost) || sameOrigin(u, activeBase)) return Level.HTTPS;
            return Level.NONE;
        }
        if (scheme.equals("http") && allowLanHttp && isPrivateLanIpv4(host) && sameOrigin(u, activeBase)) {
            return Level.LAN_HTTP;   // ponte LIMITADA: métodos sensíveis exigem HTTPS
        }
        return Level.NONE;
    }

    /** Exige HTTPS para métodos sensíveis (credenciais, proxy de rede, atualização de APK). */
    boolean allowsSensitiveBridge(String url) { return levelFor(url) == Level.HTTPS; }
    boolean allowsBasicBridge(String url)     { return levelFor(url) != Level.NONE; }

    static boolean isPrivateLanIpv4(String host) {          // só literal IPv4: nunca faz DNS
        if (host == null || !IPV4.matcher(host).matches()) return false;
        String[] p = host.split("\\.");
        int a = Integer.parseInt(p[0]), b = Integer.parseInt(p[1]);
        return a == 10 || (a == 172 && b >= 16 && b <= 31) || (a == 192 && b == 168);
    }

    private static boolean sameOrigin(URI a, URI b) {
        if (a == null || b == null || a.getHost() == null || b.getHost() == null) return false;
        return norm(a.getScheme()).equals(norm(b.getScheme()))
                && a.getHost().equalsIgnoreCase(b.getHost())
                && port(a) == port(b);
    }
    private static String norm(String s) { return s == null ? "" : s.toLowerCase(Locale.ROOT); }
    private static int port(URI u) {
        if (u.getPort() != -1) return u.getPort();
        return "https".equalsIgnoreCase(u.getScheme()) ? 443 : 80;
    }
    private static URI parse(String s) {
        try { return s == null || s.isEmpty() ? null : new URI(s.trim()); } catch (Exception e) { return null; }
    }
}
