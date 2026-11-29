package br.pessoal.hope;

import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.location.Location;
import android.location.LocationManager;
import android.os.Build;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/**
 * Lembretes por lugar ("quando eu chegar no mercado, me lembra do pão"), sem Google Play Services:
 * usa o alerta de proximidade do próprio Android (LocationManager.addProximityAlert, raio de 150 m).
 * Os lugares são salvos por você ("salva aqui como mercado") e ficam só no celular.
 *
 * O Python grava files/lugares.json: [{"id", "lugar", "lat", "lon", "texto", "ao": "chegar"|"sair"}]
 * e chama sincronizar(). Quando dispara, mostra a notificação e fala (se o momento deixar).
 */
public class HopeLugares extends BroadcastReceiver {
    static final String ACAO = "br.pessoal.hope.LUGAR";
    static final String PREFS = "hope_lugares";
    static final float RAIO = 150f;

    public static boolean liberado(Context c) {
        return c.checkSelfPermission(android.Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }

    public static boolean liberadoSempre(Context c) {
        return Build.VERSION.SDK_INT < 29 || c.checkSelfPermission(
                android.Manifest.permission.ACCESS_BACKGROUND_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }

    /** Onde você está agora: "lat|lon" (ou "" se não deu). Bloqueia até ~15 s. */
    public static String ondeEstou(Context ctx) {
        Context c = ctx.getApplicationContext();
        if (!liberado(c)) return "";
        LocationManager lm = (LocationManager) c.getSystemService(Context.LOCATION_SERVICE);
        final Location[] achou = {null};
        try {
            if (Build.VERSION.SDK_INT >= 30) {
                CountDownLatch fim = new CountDownLatch(1);
                String prov = lm.isProviderEnabled(LocationManager.GPS_PROVIDER) ? LocationManager.GPS_PROVIDER
                        : LocationManager.NETWORK_PROVIDER;
                lm.getCurrentLocation(prov, null, c.getMainExecutor(), l -> {
                    achou[0] = l;
                    fim.countDown();
                });
                fim.await(15, TimeUnit.SECONDS);
            }
            if (achou[0] == null) {
                long melhor = 0;
                for (String p : lm.getProviders(true)) {
                    Location l = lm.getLastKnownLocation(p);
                    if (l != null && l.getTime() > melhor) {
                        melhor = l.getTime();
                        achou[0] = l;
                    }
                }
            }
        } catch (Throwable e) {
            Log.w("HopeLugares", "sem localização: " + e);
        }
        Location l = achou[0];
        return l == null ? "" : String.format(Locale.ROOT, "%.6f|%.6f", l.getLatitude(), l.getLongitude());
    }

    private static PendingIntent pendente(Context c, int id, JSONObject l) {
        Intent i = new Intent(c, HopeLugares.class).setAction(ACAO);
        if (l != null) {
            i.putExtra("id", l.optInt("id"));
            i.putExtra("lugar", l.optString("lugar"));
            i.putExtra("texto", l.optString("texto"));
            i.putExtra("ao", l.optString("ao", "chegar"));
        }
        // MUTABLE: o Android acrescenta o extra "entrando/saindo" no aviso de proximidade
        int flags = (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0)
                | (l == null ? PendingIntent.FLAG_NO_CREATE : PendingIntent.FLAG_UPDATE_CURRENT);
        return PendingIntent.getBroadcast(c, 50000 + id, i, flags);
    }

    /** Lê files/lugares.json e (re)cria os alertas de proximidade. */
    public static synchronized int sincronizar(Context ctx) {
        Context c = ctx.getApplicationContext();
        SharedPreferences p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        LocationManager lm = (LocationManager) c.getSystemService(Context.LOCATION_SERVICE);
        for (String s : p.getStringSet("ids", new HashSet<>())) {
            try {
                PendingIntent pi = pendente(c, Integer.parseInt(s), null);
                if (pi != null) {
                    lm.removeProximityAlert(pi);
                    pi.cancel();
                }
            } catch (Throwable ignored) {
            }
        }
        Set<String> novos = new HashSet<>();
        if (!liberado(c)) {
            p.edit().putStringSet("ids", novos).apply();
            return 0;
        }
        try {
            File f = new File(c.getFilesDir(), "lugares.json");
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
                for (int i = 0; i < lista.length() && i < 50; i++) {
                    JSONObject l = lista.getJSONObject(i);
                    int id = l.getInt("id");
                    lm.addProximityAlert(l.getDouble("lat"), l.getDouble("lon"), RAIO, -1, pendente(c, id, l));
                    novos.add(Integer.toString(id));
                }
            }
        } catch (Throwable e) {
            Log.w("HopeLugares", "erro ao criar alertas: " + e);
        }
        p.edit().putStringSet("ids", novos).apply();
        Log.i("HopeLugares", novos.size() + " lembretes por lugar ativos");
        return novos.size();
    }

    /** Ids que já dispararam (o Python marca como feitos e para de vigiar). Lê e limpa. */
    public static String disparados(Context c) {
        SharedPreferences p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        String s = p.getString("disparados", "");
        p.edit().putString("disparados", "").apply();
        return s;
    }

    @Override
    public void onReceive(Context ctx, Intent intent) {
        if (!ACAO.equals(intent.getAction())) return;
        Context c = ctx.getApplicationContext();
        boolean entrando = intent.getBooleanExtra(LocationManager.KEY_PROXIMITY_ENTERING, true);
        String ao = intent.getStringExtra("ao");
        if (("sair".equals(ao)) == entrando) return;  // esperava a outra direção
        String lugar = intent.getStringExtra("lugar");
        String texto = intent.getStringExtra("texto");
        int id = intent.getIntExtra("id", 0);
        String frase = (entrando ? "Você chegou em " : "Você saiu de ") + lugar + ": " + texto;
        Avisos.notificar(c, "Hope: " + lugar, frase);
        HopeLembretes.falarSozinha(c, frase, "Você tem um lembrete para " + (entrando ? "este lugar." : "agora."));
        // dispara uma vez só
        SharedPreferences p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        p.edit().putString("disparados", p.getString("disparados", "") + id + ",").apply();
        try {
            PendingIntent pi = pendente(c, id, null);
            if (pi != null) {
                ((LocationManager) c.getSystemService(Context.LOCATION_SERVICE)).removeProximityAlert(pi);
                pi.cancel();
            }
        } catch (Throwable ignored) {
        }
        Log.i("HopeLugares", "lembrete por lugar disparou: " + id);
    }
}
