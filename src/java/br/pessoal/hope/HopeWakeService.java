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

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

import ai.picovoice.porcupine.Porcupine;
import ai.picovoice.porcupine.PorcupineException;
import ai.picovoice.porcupine.PorcupineManager;

/**
 * "Ei Hope": serviço em primeiro plano que escuta a palavra de ativação com o Porcupine
 * (roda no aparelho, o áudio não sai do celular). Ao ouvir, abre a Hope por cima do que
 * estiver na tela, já com o assistente ouvindo.
 *
 * Ações (Intent action): LIGAR (com extras chave/frase/sensibilidade), DESLIGAR, PAUSAR, RETOMAR.
 * Estado em SharedPreferences "hope_wake": estado = desligado | preparando | ouvindo | pausado | erro; msg.
 */
public class HopeWakeService extends Service {
    public static final String LIGAR = "br.pessoal.hope.LIGAR";
    public static final String DESLIGAR = "br.pessoal.hope.DESLIGAR";
    public static final String PAUSAR = "br.pessoal.hope.PAUSAR";
    public static final String RETOMAR = "br.pessoal.hope.RETOMAR";
    static final String PREFS = "hope_wake";
    static final int ID = 1717;
    // modelo de português da mesma versão (4.x) da biblioteca, fixado num commit
    static final String URL_MODELO_PT = "https://raw.githubusercontent.com/Picovoice/porcupine/"
            + "97b6ee6f353fc27132ab126497033eea91df416b/lib/common/porcupine_params_pt.pv";

    private PorcupineManager porcupine;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Runnable retomarSozinho = this::retomar;
    private boolean preparando = false;

    // ------------------------------------------------------------ API para o Python
    public static void ligar(Context ctx, String chave, String frase, float sensibilidade) {
        prefs(ctx).edit().putString("chave", chave).putString("frase", frase)
                .putFloat("sens", sensibilidade).putBoolean("ativo", true).apply();
        Intent i = new Intent(ctx, HopeWakeService.class).setAction(LIGAR);
        if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i);
        else ctx.startService(i);
    }

    public static void comando(Context ctx, String acao) {
        if (DESLIGAR.equals(acao)) prefs(ctx).edit().putBoolean("ativo", false).apply();
        if (!prefs(ctx).getBoolean("ativo", false)) {
            if (DESLIGAR.equals(acao)) ctx.stopService(new Intent(ctx, HopeWakeService.class));
            return;
        }
        Intent i = new Intent(ctx, HopeWakeService.class).setAction(acao);
        try {
            ctx.startService(i);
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
        if (DESLIGAR.equals(acao) || !prefs(this).getBoolean("ativo", false)) {
            parar();
            status("desligado", "");
            stopForeground(true);
            stopSelf();
            return START_NOT_STICKY;
        }
        if (PAUSAR.equals(acao)) {
            pausar();
            main.removeCallbacks(retomarSozinho);
            main.postDelayed(retomarSozinho, 60_000);  // se a Hope esquecer de retomar
        } else if (RETOMAR.equals(acao)) {
            main.removeCallbacks(retomarSozinho);
            retomar();
        } else {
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
            // Android 14 não deixa ligar o microfone com o app em segundo plano
            status("erro", "Abra a Hope para religar o \"Ei Hope\".");
        }
    }

    private Notification montarNotificacao(String estado, String msg) {
        String frase = prefs(this).getString("frase", "ei hope");
        String texto;
        switch (estado) {
            case "ouvindo": texto = "Diga \"" + frase + "\" a qualquer momento"; break;
            case "pausado": texto = "Pausado enquanto você fala com a Hope"; break;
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

    // ------------------------------------------------------------ Porcupine
    private void preparar() {
        if (porcupine != null || preparando) {
            retomar();
            return;
        }
        preparando = true;
        status("preparando", "");
        new Thread(() -> {
            try {
                SharedPreferences p = prefs(this);
                String chave = p.getString("chave", "");
                String frase = p.getString("frase", "ei hope").trim().toLowerCase();
                float sens = p.getFloat("sens", 0.6f);
                if (chave.isEmpty()) throw new Exception("Falta a AccessKey do Picovoice (Ajustes da Hope).");

                File modelo = new File(getFilesDir(), "porcupine_params_pt.pv");
                if (!modelo.exists() || modelo.length() < 1000) {
                    status("preparando", "baixando o modelo em português");
                    baixar(URL_MODELO_PT, modelo);
                }
                // a palavra é treinada uma vez por frase e guardada
                File palavra = new File(getFilesDir(), "ei_hope_" + frase.hashCode() + ".ppn");
                if (!palavra.exists()) {
                    status("preparando", "treinando \"" + frase + "\"");
                    Porcupine.trainWakeWordFromPhrase(chave, palavra.getAbsolutePath(), "pt", frase);
                }
                PorcupineManager m = new PorcupineManager.Builder()
                        .setAccessKey(chave)
                        .setKeywordPath(palavra.getAbsolutePath())
                        .setModelPath(modelo.getAbsolutePath())
                        .setSensitivity(sens)
                        .setErrorCallback(e -> status("erro", "Erro no Ei Hope: " + e.getMessage()))
                        .build(getApplicationContext(), i -> main.post(this::ouviu));
                main.post(() -> {
                    porcupine = m;
                    preparando = false;
                    retomar();
                });
            } catch (Throwable e) {
                preparando = false;
                String msg = e.getMessage() == null ? e.toString() : e.getMessage();
                String tipo = e.getClass().getSimpleName();
                if (tipo.startsWith("PorcupineActivation") || tipo.equals("PorcupineKeyException")) {
                    msg = "O Picovoice recusou a AccessKey (ou o limite do plano grátis acabou). Confira em Ajustes.";
                } else if (tipo.equals("PorcupineIOException")) {
                    msg = "Sem internet para preparar o Ei Hope. Tente de novo.";
                }
                status("erro", msg);
            }
        }).start();
    }

    private static void baixar(String url, File destino) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(20000);
        c.setReadTimeout(60000);
        if (c.getResponseCode() != 200) throw new Exception("não consegui baixar o modelo (" + c.getResponseCode() + ")");
        File tmp = new File(destino.getPath() + ".tmp");
        try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(tmp)) {
            byte[] buf = new byte[16384];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        }
        if (!tmp.renameTo(destino)) throw new Exception("não consegui salvar o modelo");
    }

    private void retomar() {
        if (porcupine == null) return;
        try {
            porcupine.start();
            status("ouvindo", "");
        } catch (PorcupineException e) {
            status("erro", "Não consegui usar o microfone: " + e.getMessage());
        }
    }

    private void pausar() {
        if (porcupine == null) return;
        try {
            porcupine.stop();
            status("pausado", "");
        } catch (PorcupineException ignored) {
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
    }

    /** Ouviu "Ei Hope": libera o microfone e abre a Hope por cima, já ouvindo. */
    private void ouviu() {
        pausar();
        main.removeCallbacks(retomarSozinho);
        main.postDelayed(retomarSozinho, 60_000);
        Intent i = new Intent(this, org.kivy.android.PythonActivity.class);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP
                | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
        i.putExtra("hope_ouvir", true);
        i.putExtra("hope_origem", "ei_hope");
        try {
            // abrir por cima de outro app exige "Sobrepor a outros apps" liberado
            startActivity(i);
        } catch (Throwable e) {
            Avisos.notificar(this, "Ei Hope", "Toque aqui para falar com a Hope");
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
