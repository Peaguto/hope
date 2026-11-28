package br.pessoal.hope;

import android.app.Notification;
import android.os.Bundle;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.FileReader;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Set;

/**
 * Recebe as notificações do celular (com a permissão "Acesso a notificações").
 * Guarda numa fila SÓ as dos apps de banco/Carteira listados em hope_pacotes.txt
 * (escrito pela Hope) e acorda o serviço Python que transforma o aviso em lançamento.
 * Notificações de outros apps (WhatsApp etc.) nunca são gravadas.
 */
public class HopeNotificationListener extends NotificationListenerService {
    public static final String FILA = "hope_notificacoes.jsonl";
    public static final String PACOTES = "hope_pacotes.txt";

    private Set<String> pacotes = new HashSet<>();
    private long pacotesLidoEm = -1;

    private Set<String> pacotes() {
        File f = new File(getFilesDir(), PACOTES);
        if (f.exists() && f.lastModified() != pacotesLidoEm) {
            Set<String> novo = new HashSet<>();
            try (BufferedReader r = new BufferedReader(new FileReader(f))) {
                String l;
                while ((l = r.readLine()) != null) {
                    l = l.trim();
                    if (!l.isEmpty()) novo.add(l);
                }
                pacotes = novo;
                pacotesLidoEm = f.lastModified();
            } catch (Exception ignored) {
            }
        }
        if (pacotes.isEmpty()) {  // antes da Hope abrir pela 1a vez
            pacotes.add("com.google.android.apps.walletnfcrel");
            pacotes.add("com.nu.production");
        }
        return pacotes;
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        try {
            String pkg = sbn.getPackageName();
            Set<String> ok = pacotes();
            if (!ok.contains(pkg) && !ok.contains("*")) return;
            Notification n = sbn.getNotification();
            if (n == null || sbn.isOngoing()) return;
            if ((n.flags & Notification.FLAG_GROUP_SUMMARY) != 0) return;
            Bundle ex = n.extras;
            CharSequence titulo = ex.getCharSequence(Notification.EXTRA_TITLE);
            CharSequence texto = ex.getCharSequence(Notification.EXTRA_BIG_TEXT);
            if (texto == null) texto = ex.getCharSequence(Notification.EXTRA_TEXT);
            if (titulo == null && texto == null) return;

            JSONObject o = new JSONObject();
            o.put("pacote", pkg);
            o.put("titulo", titulo == null ? "" : titulo.toString());
            o.put("texto", texto == null ? "" : texto.toString());
            o.put("quando", sbn.getPostTime());
            synchronized (HopeNotificationListener.class) {
                File f = new File(getFilesDir(), FILA);
                try (OutputStreamWriter w = new OutputStreamWriter(
                        new FileOutputStream(f, true), StandardCharsets.UTF_8)) {
                    w.write(o.toString());
                    w.write("\n");
                }
            }
            // acorda o serviço Python (servico_captura.py) para anotar na hora
            try {
                ServiceCaptura.start(this, "");
            } catch (Throwable ignored) {
                // se o Android não deixar agora, a fila é lida quando a Hope abrir
            }
        } catch (Throwable ignored) {
        }
    }
}
