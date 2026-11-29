package br.pessoal.hope;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Set;

/**
 * Lembretes de tarefas e compromissos e falas da Hope por conta própria.
 *
 * O Python (lembretes.py) grava files/lembretes.json com os próximos avisos:
 *   [{"id": 123, "quando": ms, "titulo": "...", "texto": "frase completa", "discreto": "frase sem detalhes"}]
 * e chama sincronizar(). Aqui cada um vira um alarme do Android; na hora, mostra a notificação
 * e fala (se o HopeContexto deixar). Também refaz os alarmes quando o celular liga.
 */
public class HopeLembretes extends BroadcastReceiver {
    public static final String ALARME = "br.pessoal.hope.LEMBRETE";
    public static final String FALAR = "br.pessoal.hope.FALAR_SOZINHA";
    static final String PREFS = "hope_lembretes";

    @Override
    public void onReceive(Context ctx, Intent intent) {
        final Context c = ctx.getApplicationContext();
        String acao = intent.getAction() == null ? "" : intent.getAction();
        if (ALARME.equals(acao) || FALAR.equals(acao)) {
            final String titulo = texto(intent, "titulo", "Hope");
            final String completo = texto(intent, "texto", "");
            final String discreto = texto(intent, "discreto", "");
            final boolean notificar = intent.getBooleanExtra("notificar", ALARME.equals(acao));
            final PendingResult pr = goAsync();
            new Thread(() -> {
                try {
                    if (notificar) Avisos.notificar(c, titulo, completo);
                    if (!completo.isEmpty()) HopeFala.falar(c, completo, discreto);
                } catch (Throwable e) {
                    Log.w("HopeLembretes", "erro no lembrete: " + e);
                } finally {
                    pr.finish();
                }
            }).start();
            return;
        }
    }

    private static String texto(Intent i, String k, String padrao) {
        String s = i.getStringExtra(k);
        return s == null ? padrao : s;
    }

    /** Fala uma frase por conta própria (de qualquer processo da Hope, ex.: serviço de captura). */
    public static void falarSozinha(Context ctx, String completo, String discreto) {
        Intent i = new Intent(ctx, HopeLembretes.class).setAction(FALAR);
        i.putExtra("texto", completo);
        i.putExtra("discreto", discreto);
        i.putExtra("notificar", false);
        ctx.sendBroadcast(i);
    }

    private static PendingIntent pendente(Context c, int id, JSONObject l) {
        Intent i = new Intent(c, HopeLembretes.class).setAction(ALARME);
        if (l != null) {
            i.putExtra("titulo", l.optString("titulo", "Hope"));
            i.putExtra("texto", l.optString("texto", ""));
            i.putExtra("discreto", l.optString("discreto", ""));
        }
        int flags = PendingIntent.FLAG_IMMUTABLE | (l == null ? PendingIntent.FLAG_NO_CREATE : PendingIntent.FLAG_UPDATE_CURRENT);
        return PendingIntent.getBroadcast(c, id, i, flags);
    }

    /** Lê files/lembretes.json e (re)agenda os alarmes. Seguro chamar de qualquer processo. */
    public static synchronized int sincronizar(Context ctx) {
        Context c = ctx.getApplicationContext();
        AlarmManager am = (AlarmManager) c.getSystemService(Context.ALARM_SERVICE);
        SharedPreferences p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        // cancela os anteriores
        for (String s : p.getStringSet("ids", new HashSet<>())) {
            try {
                PendingIntent pi = pendente(c, Integer.parseInt(s), null);
                if (pi != null) {
                    am.cancel(pi);
                    pi.cancel();
                }
            } catch (Throwable ignored) {
            }
        }
        Set<String> novos = new HashSet<>();
        int n = 0;
        try {
            File f = new File(c.getFilesDir(), "lembretes.json");
            if (f.exists()) {
                byte[] b = new byte[(int) f.length()];
                try (FileInputStream in = new FileInputStream(f)) {
                    int lido = 0;
                    while (lido < b.length) {
                        int r = in.read(b, lido, b.length - lido);
                        if (r < 0) break;
                        lido += r;
                    }
                }
                JSONArray lista = new JSONArray(new String(b, StandardCharsets.UTF_8));
                long agora = System.currentTimeMillis();
                boolean exato = Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms();
                for (int i = 0; i < lista.length() && n < 40; i++) {
                    JSONObject l = lista.getJSONObject(i);
                    long quando = l.getLong("quando");
                    if (quando <= agora) continue;
                    int id = l.getInt("id");
                    PendingIntent pi = pendente(c, id, l);
                    if (exato) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, quando, pi);
                    else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, quando, pi);
                    novos.add(Integer.toString(id));
                    n++;
                }
            }
        } catch (Throwable e) {
            Log.w("HopeLembretes", "erro ao agendar: " + e);
        }
        p.edit().putStringSet("ids", novos).apply();
        Log.i("HopeLembretes", n + " lembretes agendados");
        return n;
    }
}
