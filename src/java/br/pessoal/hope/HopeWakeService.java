package br.pessoal.hope;

import android.app.Notification;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.Settings;

import org.json.JSONObject;
import org.vosk.Model;
import org.vosk.Recognizer;
import org.vosk.android.RecognitionListener;
import org.vosk.android.SpeechService;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

import ai.picovoice.porcupine.Porcupine;
import ai.picovoice.porcupine.PorcupineException;
import ai.picovoice.porcupine.PorcupineManager;

/**
 * "Ei Hope": serviço em primeiro plano que escuta a frase de ativação, no próprio celular.
 *
 * Motores:
 *  - HopeOuvido (padrão, livre, sem conta): detector de palavra-chave + impressão da sua voz,
 *    calibrado com o cadastro de 3 frases.
 *  - Porcupine (se houver AccessKey do Picovoice).
 *  - Vosk (reserva antiga): só se o detector novo não puder ser baixado e o Vosk já estiver instalado.
 *
 * Ações (Intent action): LIGAR, DESLIGAR, PAUSAR, RETOMAR.
 * Estado em SharedPreferences "hope_wake": estado = desligado | preparando | ouvindo | pausado | erro; msg.
 */
public class HopeWakeService extends Service {
    public static final String LIGAR = "br.pessoal.hope.LIGAR";
    public static final String DESLIGAR = "br.pessoal.hope.DESLIGAR";
    public static final String PAUSAR = "br.pessoal.hope.PAUSAR";
    public static final String RETOMAR = "br.pessoal.hope.RETOMAR";
    public static final String POPUP = "br.pessoal.hope.POPUP";
    static final String PREFS = "hope_wake";
    static final int ID = 1717;
    static final String URL_MODELO_PT = "https://raw.githubusercontent.com/Picovoice/porcupine/"
            + "97b6ee6f353fc27132ab126497033eea91df416b/lib/common/porcupine_params_pt.pv";
    static final String URL_VOSK_PT = "https://alphacephei.com/vosk/models/vosk-model-small-pt-0.3.zip";
    static final String PASTA_VOSK = "vosk-model-small-pt-0.3";

    private final Handler main = new Handler(Looper.getMainLooper());
    private final Runnable retomarSozinho = this::retomar;
    private boolean preparando = false;
    private String motor = "";

    // Porcupine
    private PorcupineManager porcupine;
    // Vosk
    private Model voskModelo;
    private SpeechService voskEscuta;
    private long ultimaDeteccao = 0;

    // ------------------------------------------------------------ API para o Python
    /** chave vazia = motor Vosk (livre, sem conta). */
    public static void ligar(Context ctx, String chave, String frase, float sensibilidade) {
        prefs(ctx).edit().putString("chave", chave == null ? "" : chave.trim()).putString("frase", frase)
                .putFloat("sens", sensibilidade).putBoolean("ativo", true).apply();
        Intent i = new Intent(ctx, HopeWakeService.class).setAction(LIGAR);
        if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i);
        else ctx.startService(i);
    }

    /** Abre o pop-up da Hope por cima do app atual (também funciona com o "Ei Hope" desligado). */
    public static void abrirPopup(Context ctx) {
        Intent i = new Intent(ctx, HopeWakeService.class).setAction(POPUP);
        if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i);
        else ctx.startService(i);
    }

    public static void comando(Context ctx, String acao) {
        if (DESLIGAR.equals(acao)) prefs(ctx).edit().putBoolean("ativo", false).apply();
        if (!prefs(ctx).getBoolean("ativo", false)) {
            if (DESLIGAR.equals(acao)) ctx.stopService(new Intent(ctx, HopeWakeService.class));
            return;
        }
        try {
            ctx.startService(new Intent(ctx, HopeWakeService.class).setAction(acao));
        } catch (Throwable ignored) {
        }
    }

    public static String estado(Context ctx) {
        SharedPreferences p = prefs(ctx);
        return p.getString("estado", "desligado") + "|" + p.getString("msg", "");
    }

    public static boolean podeSobrepor(Context ctx) {
        return Build.VERSION.SDK_INT < 23 || Settings.canDrawOverlays(ctx);
    }

    /** Gatilhos do Vosk (um por linha), aprendidos na calibração. */
    public static void definirGatilhos(Context ctx, String gatilhos) {
        prefs(ctx).edit().putString("gatilhos", gatilhos == null ? "" : gatilhos).apply();
    }

    public static String gatilhos(Context ctx) {
        return prefs(ctx).getString("gatilhos", "");
    }

    /** Calibração: enquanto ligada, o Vosk só anota o que ouve (não abre a Hope). */
    public static void calibrar(Context ctx, boolean ligada) {
        SharedPreferences.Editor e = prefs(ctx).edit().putBoolean("calibrando", ligada);
        if (ligada) e.putString("calibracao", "");
        e.apply();
    }

    public static String calibracao(Context ctx) {
        return prefs(ctx).getString("calibracao", "");
    }

    /** O que o Vosk ouviu por último (para mostrar ao vivo na calibração). */
    public static String ouvidoAgora(Context ctx) {
        return prefs(ctx).getString("ouvido", "");
    }

    static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private void status(String estado, String msg) {
        prefs(this).edit().putString("estado", estado).putString("msg", msg == null ? "" : msg).apply();
        atualizarNotificacao(estado, msg);
    }

    // ------------------------------------------------------------ ciclo de vida
    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String acao = intent != null && intent.getAction() != null ? intent.getAction() : LIGAR;
        entrarEmPrimeiroPlano();
        if (POPUP.equals(acao)) {
            mostrarPopup();
            return prefs(this).getBoolean("ativo", false) ? START_STICKY : START_NOT_STICKY;
        }
        if (DESLIGAR.equals(acao) || !prefs(this).getBoolean("ativo", false)) {
            if (HopeOverlay.aberto() && !DESLIGAR.equals(acao)) return START_NOT_STICKY;
            parar();
            status("desligado", "");
            stopForeground(true);
            stopSelf();
            return START_NOT_STICKY;
        }
        if (PAUSAR.equals(acao)) {
            pausar();
            main.removeCallbacks(retomarSozinho);
            main.postDelayed(retomarSozinho, 90_000);  // se a Hope esquecer de retomar
        } else if (RETOMAR.equals(acao)) {
            main.removeCallbacks(retomarSozinho);
            retomar();
        } else {
            // LIGAR: se trocou de motor (colocou/tirou a chave), recomeça do zero
            String desejado = prefs(this).getString("chave", "").isEmpty() ? "vosk" : "porcupine";
            if (!desejado.equals(motor)) parar();
            preparar();
        }
        return START_STICKY;
    }

    private void entrarEmPrimeiroPlano() {
        Notification n = montarNotificacao("preparando", "");
        try {
            if (Build.VERSION.SDK_INT >= 30) {
                startForeground(ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            } else {
                startForeground(ID, n);
            }
        } catch (Throwable e) {
            status("erro", "Abra a Hope para religar o \"Ei Hope\".");
        }
    }

    private Notification montarNotificacao(String estado, String msg) {
        String frase = prefs(this).getString("frase", "ei hope");
        String texto;
        switch (estado) {
            case "ouvindo": texto = "Diga \"" + frase + "\" a qualquer momento"; break;
            case "pausado": texto = "Pausado enquanto você fala com a Hope"; break;
            case "conversando": texto = "Conversando com você"; break;
            case "erro": texto = msg; break;
            default: texto = "Preparando... " + (msg == null ? "" : msg);
        }
        Intent parar = new Intent(this, HopeWakeService.class).setAction(DESLIGAR);
        PendingIntent pParar = PendingIntent.getService(this, 3, parar,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        return Avisos.builder(this, Avisos.CANAL_OUVINDO)
                .setContentTitle("Hope")
                .setContentText(texto)
                .setOngoing(true)
                .setContentIntent(Avisos.abrirApp(this, true))
                .addAction(new Notification.Action.Builder((android.graphics.drawable.Icon) null,
                        "Desligar", pParar).build())
                .build();
    }

    private void atualizarNotificacao(String estado, String msg) {
        try {
            android.app.NotificationManager nm =
                    (android.app.NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            nm.notify(ID, montarNotificacao(estado, msg));
        } catch (Throwable ignored) {
        }
    }

    // ------------------------------------------------------------ preparo
    private void preparar() {
        if ((porcupine != null || voskModelo != null || "kws".equals(motor)) || preparando) {
            retomar();
            return;
        }
        preparando = true;
        status("preparando", "");
        // deixa o cérebro (IA do pop-up) já ligado, para a 1ª resposta não esperar ele iniciar
        new Thread(() -> HopeOverlay.Cerebro.preaquecer(getApplicationContext())).start();
        final boolean usarPorcupine = !prefs(this).getString("chave", "").isEmpty();
        new Thread(() -> {
            try {
                if (usarPorcupine) {
                    prepararPorcupine();
                } else {
                    try {
                        HopeOuvido.preparar(this, m -> status("preparando", m));
                        motor = "kws";
                    } catch (Throwable e) {
                        // sem internet para baixar o detector novo: usa o Vosk se ele já estiver no celular
                        if (new File(new File(new File(getFilesDir(), "vosk"), PASTA_VOSK), "am").exists()) {
                            prepararVosk();
                        } else {
                            throw e;
                        }
                    }
                }
                main.post(() -> {
                    preparando = false;
                    retomar();
                });
            } catch (Throwable e) {
                preparando = false;
                status("erro", mensagemErro(e));
            }
        }).start();
    }

    private String mensagemErro(Throwable e) {
        String msg = e.getMessage() == null ? e.toString() : e.getMessage();
        String tipo = e.getClass().getSimpleName();
        if (tipo.startsWith("PorcupineActivation") || tipo.equals("PorcupineKeyException")) {
            return "O Picovoice recusou a AccessKey. Apague a chave em Ajustes para usar o motor livre.";
        }
        if (tipo.contains("IOException") || tipo.contains("UnknownHost") || tipo.contains("Timeout")) {
            return "Sem internet para baixar o modelo de voz. Tente de novo com internet.";
        }
        return msg;
    }

    private void prepararPorcupine() throws Exception {
        SharedPreferences p = prefs(this);
        String chave = p.getString("chave", "");
        String frase = p.getString("frase", "ei hope").trim().toLowerCase();
        float sens = p.getFloat("sens", 0.6f);
        File modelo = new File(getFilesDir(), "porcupine_params_pt.pv");
        if (!modelo.exists() || modelo.length() < 1000) {
            status("preparando", "baixando o modelo em português");
            baixar(URL_MODELO_PT, modelo);
        }
        File palavra = new File(getFilesDir(), "ei_hope_" + frase.hashCode() + ".ppn");
        if (!palavra.exists()) {
            status("preparando", "treinando \"" + frase + "\"");
            Porcupine.trainWakeWordFromPhrase(chave, palavra.getAbsolutePath(), "pt", frase);
        }
        porcupine = new PorcupineManager.Builder()
                .setAccessKey(chave)
                .setKeywordPath(palavra.getAbsolutePath())
                .setModelPath(modelo.getAbsolutePath())
                .setSensitivity(sens)
                .setErrorCallback(e -> status("erro", "Erro no Ei Hope: " + e.getMessage()))
                .build(getApplicationContext(), i -> main.post(this::ouviu));
        motor = "porcupine";
    }

    private void prepararVosk() throws Exception {
        File pasta = new File(new File(getFilesDir(), "vosk"), PASTA_VOSK);
        if (!new File(pasta, "am").exists()) {
            status("preparando", "baixando o modelo de voz (31 MB, só na 1ª vez)");
            File zip = new File(getFilesDir(), "vosk_pt.zip");
            baixar(URL_VOSK_PT, zip);
            status("preparando", "instalando o modelo de voz");
            descompactar(zip, new File(getFilesDir(), "vosk"));
            zip.delete();
        }
        voskModelo = new Model(pasta.getAbsolutePath());
        motor = "vosk";
    }

    private static void baixar(String url, File destino) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(20000);
        c.setReadTimeout(60000);
        c.setInstanceFollowRedirects(true);
        if (c.getResponseCode() != 200) throw new java.io.IOException("download falhou (" + c.getResponseCode() + ")");
        File tmp = new File(destino.getPath() + ".tmp");
        try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(tmp)) {
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        }
        if (!tmp.renameTo(destino)) throw new java.io.IOException("não consegui salvar o download");
    }

    private static void descompactar(File zip, File destino) throws Exception {
        String base = destino.getCanonicalPath() + File.separator;
        try (ZipInputStream z = new ZipInputStream(new java.io.FileInputStream(zip))) {
            ZipEntry e;
            byte[] buf = new byte[65536];
            while ((e = z.getNextEntry()) != null) {
                File f = new File(destino, e.getName());
                if (!f.getCanonicalPath().startsWith(base)) continue;  // segurança: nada fora da pasta
                if (e.isDirectory()) {
                    f.mkdirs();
                    continue;
                }
                f.getParentFile().mkdirs();
                try (OutputStream out = new FileOutputStream(f)) {
                    int n;
                    while ((n = z.read(buf)) > 0) out.write(buf, 0, n);
                }
            }
        }
    }

    // ------------------------------------------------------------ ouvir / pausar
    private void retomar() {
        if (HopeOverlay.aberto()) return;
        if ("kws".equals(motor)) {
            if (HopeOuvido.escutando()) {
                status("ouvindo", "");
                return;
            }
            if (HopeOuvido.iniciar(this, () -> main.post(this::ouviu))) {
                status("ouvindo", "");
            } else {
                status("erro", "Microfone ocupado; tento de novo em instantes.");
                main.removeCallbacks(retomarSozinho);
                main.postDelayed(retomarSozinho, 10_000);
            }
        } else if ("porcupine".equals(motor) && porcupine != null) {
            try {
                porcupine.start();
                status("ouvindo", "");
            } catch (PorcupineException e) {
                status("erro", "Não consegui usar o microfone: " + e.getMessage());
            }
        } else if ("vosk".equals(motor) && voskModelo != null) {
            if (voskEscuta != null) return;
            try {
                Recognizer r = new Recognizer(voskModelo, 16000.0f);
                voskEscuta = new SpeechService(r, 16000.0f);
                voskEscuta.startListening(ouvinteVosk);
                status("ouvindo", "");
            } catch (Throwable e) {
                voskEscuta = null;
                status("erro", "Microfone ocupado; tento de novo em instantes.");
                main.removeCallbacks(retomarSozinho);
                main.postDelayed(retomarSozinho, 10_000);
            }
        }
    }

    private void pausar() {
        if ("porcupine".equals(motor) && porcupine != null) {
            try {
                porcupine.stop();
            } catch (PorcupineException ignored) {
            }
        }
        pararVosk();
        HopeOuvido.parar();
        if (porcupine != null || voskModelo != null || "kws".equals(motor)) status("pausado", "");
    }

    private void pararVosk() {
        if (voskEscuta != null) {
            try {
                voskEscuta.stop();
                voskEscuta.shutdown();
            } catch (Throwable ignored) {
            }
            voskEscuta = null;  // solta o microfone para a conversa usar
        }
    }

    private void parar() {
        main.removeCallbacks(retomarSozinho);
        if (porcupine != null) {
            try {
                porcupine.stop();
            } catch (PorcupineException ignored) {
            }
            porcupine.delete();
            porcupine = null;
        }
        pararVosk();
        HopeOuvido.parar();
        if (voskModelo != null) {
            voskModelo.close();
            voskModelo = null;
        }
        motor = "";
    }

    // ------------------------------------------------------------ Vosk: confere a frase
    private final RecognitionListener ouvinteVosk = new RecognitionListener() {
        @Override public void onPartialResult(String hyp) { analisar(campo(hyp, "partial"), false); }
        @Override public void onResult(String hyp) { analisar(campo(hyp, "text"), true); }
        @Override public void onFinalResult(String hyp) { analisar(campo(hyp, "text"), true); }
        @Override public void onError(Exception e) {
            pararVosk();
            status("erro", "Erro no reconhecimento: " + e.getMessage());
            main.postDelayed(retomarSozinho, 5_000);
        }
        @Override public void onTimeout() { }
    };

    private static String campo(String json, String nome) {
        try {
            return new JSONObject(json).optString(nome, "");
        } catch (Throwable e) {
            return "";
        }
    }

    static String normalizar(String s) {
        String n = Normalizer.normalize(s == null ? "" : s.toLowerCase(), Normalizer.Form.NFD);
        n = n.replaceAll("\\p{M}", "").replaceAll("[^a-z0-9 ]", " ").replaceAll("\\s+", " ").trim();
        return n;
    }

    /** Jeitos comuns de o reconhecedor em português escrever "hope" (dito "rôupi"). */
    static final String[] VARIANTES_HOPE = {"hope", "rope", "roupa", "roupe", "roup", "rop", "hop", "hopi",
            "ropi", "roupi", "ope", "houpe", "hupe", "rupe", "robe", "rofe"};
    static final String[] CHAMADAS = {"", "ei ", "hey ", "e ", "ai ", "oi "};

    private List<String> listaGatilhos() {
        SharedPreferences p = prefs(this);
        List<String> l = new ArrayList<>();
        String frase = normalizar(p.getString("frase", "ei hope"));
        boolean fraseComChamada = frase.contains(" ");
        for (String g : (p.getString("gatilhos", "") + "\n" + p.getString("frase", "ei hope")).split("\n")) {
            String n = normalizar(g);
            if (n.length() < 3) continue;
            if (fraseComChamada && !n.contains(" ")) {
                // frase "ei hope": palavra aprendida sozinha ("roupa") só vale com a chamada antes
                for (String c : CHAMADAS) {
                    if (!c.isEmpty() && !l.contains(c + n)) l.add(c + n);
                }
            } else if (!l.contains(n)) {
                l.add(n);
            }
        }
        // a frase fala "hope"? inclui sempre as variações comuns (com ou sem "ei" na frente)
        if (frase.endsWith("hope") || frase.contains("rope") || frase.contains("roup")) {
            boolean comEi = frase.contains(" ");
            for (String v : VARIANTES_HOPE) {
                for (String c : CHAMADAS) {
                    if (comEi && c.isEmpty()) continue;  // frase "ei hope": exige a chamada antes
                    String g = (c + v).trim();
                    if (!l.contains(g)) l.add(g);
                }
            }
        }
        return l;
    }

    static int distancia(String a, String b) {
        int[] ant = new int[b.length() + 1], cur = new int[b.length() + 1];
        for (int j = 0; j <= b.length(); j++) ant[j] = j;
        for (int i = 1; i <= a.length(); i++) {
            cur[0] = i;
            for (int j = 1; j <= b.length(); j++) {
                int custo = a.charAt(i - 1) == b.charAt(j - 1) ? 0 : 1;
                cur[j] = Math.min(Math.min(cur[j - 1] + 1, ant[j] + 1), ant[j - 1] + custo);
            }
            int[] t = ant; ant = cur; cur = t;
        }
        return ant[b.length()];
    }

    /** O trecho ouvido "bate" com o gatilho? Exato ou muito parecido (1 letra de diferença em 5+). */
    static boolean parecido(String trecho, String gatilho) {
        if (trecho.equals(gatilho)) return true;
        String[] a = trecho.split(" "), b = gatilho.split(" ");
        if (a.length != b.length) return false;
        if (b.length > 1) {
            // "ei hope": a chamada ("ei", "hey", "oi"...) tem que ser exata; só o "hope" pode variar
            for (int i = 0; i < b.length - 1; i++) {
                if (!a[i].equals(b[i])) return false;
            }
            return parecido(a[a.length - 1], b[b.length - 1]);
        }
        int maior = Math.max(trecho.length(), gatilho.length());
        if (maior < 5) return false;  // palavras curtas: só exata, senão dispara à toa
        return distancia(trecho, gatilho) <= (maior >= 9 ? 2 : 1);
    }

    private void analisar(String texto, boolean fim) {
        String t = normalizar(texto);
        if (t.isEmpty()) return;
        SharedPreferences p = prefs(this);
        p.edit().putString("ouvido", t).apply();
        if (p.getBoolean("calibrando", false)) {
            if (fim) {
                String atual = p.getString("calibracao", "");
                p.edit().putString("calibracao", atual.isEmpty() ? t : atual + "\n" + t).apply();
            }
            return;
        }
        // olha só as últimas palavras ditas (a chamada costuma estar no fim do que foi ouvido)
        String[] palavras = t.split(" ");
        int de = Math.max(0, palavras.length - 4);
        List<String> gatilhos = listaGatilhos();
        for (int i = de; i < palavras.length; i++) {
            StringBuilder trecho = new StringBuilder();
            for (int j = i; j < Math.min(palavras.length, i + 3); j++) {
                if (trecho.length() > 0) trecho.append(' ');
                trecho.append(palavras[j]);
                String tr = trecho.toString();
                for (String g : gatilhos) {
                    if (parecido(tr, g)) {
                        long agora = System.currentTimeMillis();
                        if (agora - ultimaDeteccao < 4000) return;
                        ultimaDeteccao = agora;
                        main.post(this::ouviu);
                        return;
                    }
                }
            }
        }
    }

    /** Ouviu "Ei Hope": libera o microfone e abre a Hope por cima, já ouvindo. */
    private void ouviu() {
        // celular bloqueado: o pop-up não aparece por cima do bloqueio; abre a tela da senha falada
        if (HopeBloqueio.telaBloqueada(this) && HopeBloqueio.ligado(this)) {
            pausar();
            main.removeCallbacks(retomarSozinho);
            main.postDelayed(retomarSozinho, 120_000);
            try {
                Intent b = new Intent(this, HopeBloqueio.class);
                b.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
                startActivity(b);
                return;
            } catch (Throwable e) {
                retomar();
            }
        }
        if (podeSobrepor(this)) {
            mostrarPopup();
            return;
        }
        pausar();
        main.removeCallbacks(retomarSozinho);
        main.postDelayed(retomarSozinho, 90_000);
        Intent i = new Intent(this, org.kivy.android.PythonActivity.class);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP
                | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
        i.putExtra("hope_ouvir", true);
        i.putExtra("hope_origem", "ei_hope");
        try {
            startActivity(i);
        } catch (Throwable e) {
            Avisos.notificar(this, "Ei Hope", "Toque aqui para falar com a Hope");
        }
    }

    private void mostrarPopup() {
        pausar();
        main.removeCallbacks(retomarSozinho);
        if (!prefs(this).getBoolean("ativo", false)) status("conversando", "");
        HopeOverlay.mostrar(this, this::aoFecharPopup);
    }

    /** Pop-up fechou: volta a escutar o "Ei Hope" (ou desliga o serviço se ele estiver desligado). */
    private void aoFecharPopup() {
        if (prefs(this).getBoolean("ativo", false)) {
            if (motor.isEmpty()) preparar();
            else retomar();
        } else {
            status("desligado", "");
            stopForeground(true);
            stopSelf();
        }
    }

    @Override
    public void onDestroy() {
        parar();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
