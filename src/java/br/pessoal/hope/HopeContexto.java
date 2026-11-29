package br.pessoal.hope;

import android.app.NotificationManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.media.AudioDeviceInfo;
import android.media.AudioManager;
import android.os.PowerManager;

import java.util.Calendar;
import java.util.HashSet;
import java.util.Set;

/**
 * Decide se a Hope pode falar sozinha agora (lembretes, gastos anotados) e se pode falar
 * coisas pessoais (valores, nomes) ou só a versão discreta.
 *
 * Regras: horário de silêncio, "Não perturbe", ligação em andamento, celular no silencioso,
 * e para onde o som vai: fone com fio = privado; Bluetooth depende do rótulo que você deu ao
 * aparelho (fone = privado, caixa/carro = discreto); alto-falante = discreto.
 */
public final class HopeContexto {
    public static final String PREFS = "hope_ctx";

    private HopeContexto() {
    }

    public static SharedPreferences prefs(Context c) {
        return c.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    public static final class Decisao {
        public boolean pode;
        public boolean privado;
        public String motivo = "";
        public String saida = "alto-falante";
    }

    static boolean noIntervalo(int h, int ini, int fim) {
        if (ini == fim) return false;
        return ini < fim ? (h >= ini && h < fim) : (h >= ini || h < fim);
    }

    /** Para onde o som vai agora. Devolve {"tipo", "nome"}; tipo = fio | bluetooth | alto-falante. */
    static String[] saida(Context c) {
        AudioManager am = (AudioManager) c.getSystemService(Context.AUDIO_SERVICE);
        String bt = null;
        try {
            for (AudioDeviceInfo d : am.getDevices(AudioManager.GET_DEVICES_OUTPUTS)) {
                int t = d.getType();
                if (t == AudioDeviceInfo.TYPE_WIRED_HEADSET || t == AudioDeviceInfo.TYPE_WIRED_HEADPHONES
                        || t == AudioDeviceInfo.TYPE_USB_HEADSET) {
                    return new String[]{"fio", "fone com fio"};
                }
                if (t == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP || t == 26 /* BLE_HEADSET */
                        || t == 27 /* BLE_SPEAKER */ || t == 23 /* HEARING_AID */) {
                    CharSequence n = d.getProductName();
                    bt = n == null ? "Bluetooth" : n.toString().trim();
                }
            }
        } catch (Throwable ignored) {
        }
        if (bt != null) {
            lembrarBluetooth(c, bt);
            return new String[]{"bluetooth", bt};
        }
        return new String[]{"alto-falante", "alto-falante"};
    }

    static void lembrarBluetooth(Context c, String nome) {
        SharedPreferences p = prefs(c);
        Set<String> vistos = new HashSet<>(p.getStringSet("bt_vistos", new HashSet<>()));
        if (vistos.add(nome)) p.edit().putStringSet("bt_vistos", vistos).apply();
    }

    /** Rótulo do aparelho Bluetooth: fone | caixa | carro | "" (não rotulado). */
    public static String rotulo(Context c, String nome) {
        return prefs(c).getString("bt:" + nome, "");
    }

    public static void rotular(Context c, String nome, String rotulo) {
        prefs(c).edit().putString("bt:" + nome, rotulo == null ? "" : rotulo).apply();
    }

    /** Aparelhos Bluetooth já vistos, um por linha: "nome|rótulo". */
    public static String bluetoothVistos(Context c) {
        StringBuilder sb = new StringBuilder();
        for (String n : prefs(c).getStringSet("bt_vistos", new HashSet<>())) {
            sb.append(n).append('|').append(rotulo(c, n)).append('\n');
        }
        return sb.toString();
    }

    public static Decisao decidir(Context ctx) {
        Context c = ctx.getApplicationContext();
        SharedPreferences p = prefs(c);
        Decisao d = new Decisao();
        String[] s = saida(c);
        d.saida = s[1];
        if ("fio".equals(s[0])) {
            d.privado = true;
        } else if ("bluetooth".equals(s[0])) {
            d.privado = "fone".equals(rotulo(c, s[1]));
        }
        if (!p.getBoolean("proativa", true)) {
            d.motivo = "falar sozinha está desligado";
            return d;
        }
        int h = Calendar.getInstance().get(Calendar.HOUR_OF_DAY);
        if (noIntervalo(h, p.getInt("silencio_ini", 23), p.getInt("silencio_fim", 7))) {
            d.motivo = "horário de silêncio";
            return d;
        }
        try {
            NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
            if (p.getBoolean("respeitar_dnd", true)
                    && nm.getCurrentInterruptionFilter() > NotificationManager.INTERRUPTION_FILTER_ALL) {
                d.motivo = "o \"Não perturbe\" está ligado";
                return d;
            }
        } catch (Throwable ignored) {
        }
        AudioManager am = (AudioManager) c.getSystemService(Context.AUDIO_SERVICE);
        int modo = am.getMode();
        if (modo == AudioManager.MODE_IN_CALL || modo == AudioManager.MODE_IN_COMMUNICATION
                || modo == AudioManager.MODE_RINGTONE) {
            d.motivo = "você está numa ligação";
            return d;
        }
        if (!d.privado && "alto-falante".equals(s[0])
                && am.getRingerMode() != AudioManager.RINGER_MODE_NORMAL) {
            d.motivo = "o celular está no silencioso";
            return d;
        }
        if (p.getBoolean("so_fone", false) && !d.privado) {
            d.motivo = "você pediu para eu só falar sozinha no fone";
            return d;
        }
        if (HopeOverlay.aberto() || HopeTts.falando()) {
            d.motivo = "já estamos conversando";
            return d;
        }
        d.pode = true;
        d.motivo = d.privado ? "no fone: falo tudo" : "som aberto: falo só o essencial, sem valores";
        return d;
    }

    /** Uma linha para a tela de Ajustes: "Agora: ... (saída)". */
    public static String resumo(Context c) {
        Decisao d = decidir(c);
        return (d.pode ? "Agora eu falaria" : "Agora eu ficaria quieta") + ": " + d.motivo + " (som: " + d.saida + ")";
    }

    /** Tela acesa e desbloqueada? (para decidir se mostra só notificação) */
    static boolean telaLigada(Context c) {
        try {
            return ((PowerManager) c.getSystemService(Context.POWER_SERVICE)).isInteractive();
        } catch (Throwable e) {
            return true;
        }
    }
}
