package com.example.folhaponto.ponto;

/** Teste unitário da KioskTrustPolicy (Java puro, sem Android). */
public class KioskTrustPolicyTest {
    static int fails = 0;

    static void eq(Object exp, Object got, String name) {
        boolean ok = exp.equals(got);
        if (!ok) fails++;
        System.out.println((ok ? "ok   " : "FALHA") + " " + name + " -> " + got);
    }

    public static void main(String[] a) {
        KioskTrustPolicy rel = new KioskTrustPolicy("example.com", "https://example.com", false);
        KioskTrustPolicy lan = new KioskTrustPolicy("example.com", "http://10.0.0.199:5000", true);

        eq(KioskTrustPolicy.Level.HTTPS, rel.levelFor("https://example.com/tablet/ponto"), "https público");
        eq(KioskTrustPolicy.Level.NONE,  rel.levelFor("http://10.0.0.199:5000/tablet/ponto"), "release recusa http LAN");
        eq(KioskTrustPolicy.Level.LAN_HTTP, lan.levelFor("http://10.0.0.199:5000/tablet/ponto"), "debug/LAN aceita http na base ativa");
        eq(KioskTrustPolicy.Level.NONE,  lan.levelFor("http://10.0.0.200:5000/x"), "outro IP da LAN recusado");
        eq(KioskTrustPolicy.Level.NONE,  lan.levelFor("http://10.0.0.199:8080/x"), "outra porta recusada");
        eq(KioskTrustPolicy.Level.NONE,  lan.levelFor("http://10.0.0.199@evil.com/"), "truque user@host");
        eq(KioskTrustPolicy.Level.NONE,  lan.levelFor("http://10.0.0.199.evil.com:5000/"), "sufixo de domínio");
        eq(KioskTrustPolicy.Level.NONE,  rel.levelFor("https://example.com.evil.com/"), "https host parecido");
        eq(KioskTrustPolicy.Level.NONE,  rel.levelFor("javascript:alert(1)"), "esquema javascript");
        eq(KioskTrustPolicy.Level.NONE,  rel.levelFor(null), "null");
        eq(false, lan.allowsSensitiveBridge("http://10.0.0.199:5000/x"), "LAN http NÃO libera métodos sensíveis");
        eq(true,  lan.allowsBasicBridge("http://10.0.0.199:5000/x"), "LAN http libera métodos básicos");
        eq(true,  KioskTrustPolicy.isPrivateLanIpv4("172.16.5.4"), "172.16/12");
        eq(false, KioskTrustPolicy.isPrivateLanIpv4("172.32.0.1"), "172.32 fora");
        eq(true,  KioskTrustPolicy.isPrivateLanIpv4("192.168.1.10"), "192.168/16");
        eq(false, KioskTrustPolicy.isPrivateLanIpv4("300.1.1.1"), "octeto inválido");
        eq(false, KioskTrustPolicy.isPrivateLanIpv4("meu-servidor.local"), "hostname não é literal");

        System.out.println(fails == 0 ? "TODOS OK" : (fails + " FALHAS"));
        System.exit(fails == 0 ? 0 : 1);
    }
}
