package br.pessoal.hope;

import android.app.Activity;
import android.app.KeyguardManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.text.Normalizer;
import java.util.Locale;

/**
 * "Ei Hope" com o celular bloqueado.
 *
 * Aparece por cima da tela de bloqueio e pede a senha falada. Com a senha certa (e a voz já
 * conferida pelo detector), a Hope faz o que é dela: agenda, tarefas, lembretes, gastos, perguntas.
 * Para mexer em outros apps ela NÃO passa por cima do bloqueio do Android: pede que você
 * desbloqueie (digital, rosto ou PIN, pelo próprio sistema) e continua a tarefa logo depois.
 * Sem a senha, não faz nada.
 *
 * A senha fica guardada só como resumo criptográfico (SHA-256 com sal), nunca o texto.
 */
public class HopeBloqueio extends Activity {
    static final String PREFS = "hope_bloqueio";
    private final Handler main = new Handler(Looper.getMainLooper());
    private HopeVoz.Ouvinte anterior;
    private TextView titulo, fala, resposta;
    private HopeOverlay.Orbe orbe;
    private String etapa = "senha";      // senha | pedido | pensando | fim
    private int erros = 0, silencios = 0;
    private boolean ativa = true;
    private String parcial = "";

    // ------------------------------------------------------------ senha
    static SharedPreferences prefs(Context c) {
        return c.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static String norm(String s) {
        String n = Normalizer.normalize(s == null ? "" : s, Normalizer.Form.NFD).replaceAll("\\p{M}", "");
        return n.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9 ]", " ").replaceAll("\\s+", " ").trim();
    }

    static String resumo(String sal, String texto) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] h = md.digest((sal + "|" + texto).getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            for (byte b : h) sb.append(String.format("%02x", b));
            return sb.toString();
        } catch (Throwable e) {
            return "";
        }
    }

    /** Define (ou apaga, com texto vazio) a senha falada. Devolve false se for curta demais. */
    public static boolean definirSenha(Context c, String senha) {
        String n = norm(senha);
        SharedPreferences.Editor e = prefs(c).edit();
        if (n.isEmpty()) {
            e.remove("hash").remove("sal").remove("palavras").apply();
            return true;
        }
        if (n.replace(" ", "").length() < 4) return false;
        byte[] r = new byte[16];
        new SecureRandom().nextBytes(r);
        StringBuilder sal = new StringBuilder();
        for (byte b : r) sal.append(String.format("%02x", b));
        e.putString("sal", sal.toString()).putString("hash", resumo(sal.toString(), n))
                .putInt("palavras", n.split(" ").length).apply();
        return true;
    }

    public static boolean temSenha(Context c) {
        return !prefs(c).getString("hash", "").isEmpty();
    }

    public static void ligado(Context c, boolean sim) {
        prefs(c).edit().putBoolean("ligado", sim).apply();
    }

    public static boolean ligado(Context c) {
        return prefs(c).getBoolean("ligado", true);
    }

    /** A fala contém a senha? Testa cada trecho com o mesmo número de palavras ("a senha é girassol azul"). */
    static boolean confere(Context c, String falado) {
        SharedPreferences p = prefs(c);
        String sal = p.getString("sal", ""), hash = p.getString("hash", "");
        int k = p.getInt("palavras", 1);
        if (hash.isEmpty()) return false;
        String[] w = norm(falado).split(" ");
        for (int i = 0; i + k <= w.length; i++) {
            StringBuilder sb = new StringBuilder();
            for (int j = i; j < i + k; j++) {
                if (sb.length() > 0) sb.append(' ');
                sb.append(w[j]);
            }
            if (MessageDigest.isEqual(resumo(sal, sb.toString()).getBytes(), hash.getBytes())) return true;
        }
        return false;
    }

    public static boolean telaBloqueada(Context c) {
        KeyguardManager km = (KeyguardManager) c.getSystemService(Context.KEYGUARD_SERVICE);
        return km != null && km.isKeyguardLocked();
    }

    // ------------------------------------------------------------ tela
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        if (Build.VERSION.SDK_INT >= 27) {
            setShowWhenLocked(true);
            setTurnScreenOn(true);
        } else {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED
                    | WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON);
        }
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        LinearLayout raiz = new LinearLayout(this);
        raiz.setOrientation(LinearLayout.VERTICAL);
        raiz.setGravity(Gravity.CENTER);
        raiz.setBackgroundColor(Color.parseColor("#F0101218"));
        int pad = dp(28);
        raiz.setPadding(pad, pad, pad, pad);
        orbe = new HopeOverlay.Orbe(this);
        raiz.addView(orbe, new LinearLayout.LayoutParams(dp(140), dp(140)));
        titulo = texto(22, Color.WHITE);
        fala = texto(15, Color.parseColor("#A79BFF"));
        resposta = texto(17, Color.parseColor("#E8E8F0"));
        raiz.addView(titulo);
        raiz.addView(fala);
        raiz.addView(resposta);
        TextView sair = texto(14, Color.parseColor("#8A8FA3"));
        sair.setText("Toque aqui para fechar");
        sair.setOnClickListener(v -> fechar());
        raiz.addView(sair);
        setContentView(raiz);
        anterior = HopeVoz.trocarOuvinte(this, (tipo, t) -> main.post(() -> evento(tipo, t)));
        SharedPreferences w = getSharedPreferences("hope_wake", MODE_PRIVATE);
        if (w.getString("voz", "supertonic:4").startsWith("supertonic:") && HopeTts.instalado(this)) {
            HopeTts.preparar(this);
        }
        new Thread(() -> HopeOverlay.Cerebro.preaquecer(getApplicationContext())).start();
        if (!temSenha(this)) {
            estado("sem senha", "");
            dizer("Com o celular bloqueado eu só ajudo com uma senha falada, e você ainda não cadastrou "
                    + "uma. Vou pedir para você desbloquear.");
            etapa = "desbloquear";
            return;
        }
        etapa = "senha";
        dizer("Oi! Qual é a senha?");
    }

    private TextView texto(int sp, int cor) {
        TextView t = new TextView(this);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(cor);
        t.setGravity(Gravity.CENTER);
        t.setPadding(0, dp(10), 0, dp(10));
        return t;
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private void estado(String t, String sub) {
        titulo.setText(t);
        fala.setText(sub);
    }

    private void dizer(String t) {
        resposta.setText(t);
        orbe.cor = Color.parseColor("#35C98A");
        orbe.pulsar(true, false);
        SharedPreferences w = getSharedPreferences("hope_wake", MODE_PRIVATE);
        HopeVoz.falar(t, w.getString("voz", "supertonic:4"), w.getFloat("vel", 1f), w.getFloat("tom", 1f));
    }

    private void ouvir() {
        if (!ativa) return;
        parcial = "";
        orbe.cor = Color.parseColor("#7C6CF2");
        orbe.pulsar(true, false);
        titulo.setText("senha".equals(etapa) ? "Diga a senha" : "Pode falar");
        HopeVoz.ouvir();
    }

    private void evento(String tipo, String t) {
        if (!ativa) return;
        switch (tipo) {
            case "parcial":
                if (!t.trim().isEmpty()) {
                    parcial = t;
                    // a senha nunca aparece escrita na tela
                    fala.setText("senha".equals(etapa) ? "•••" : t);
                }
                break;
            case "final": {
                String s = !t.trim().isEmpty() ? t.trim() : parcial.trim();
                if (s.isEmpty()) semFala();
                else recebeu(s);
                break;
            }
            case "erro":
                if (!parcial.trim().isEmpty()) recebeu(parcial.trim());
                else semFala();
                break;
            case "fim_fala":
                if ("desbloquear".equals(etapa)) pedirDesbloqueio(null);
                else if ("fim".equals(etapa)) fechar();
                else if (!"pensando".equals(etapa)) main.postDelayed(this::ouvir, 250);
                break;
            default:
                break;
        }
    }

    private void semFala() {
        if (++silencios >= 2) {
            fechar();
            return;
        }
        main.postDelayed(this::ouvir, 300);
    }

    private void recebeu(String t) {
        silencios = 0;
        if ("senha".equals(etapa)) {
            fala.setText("");
            if (confere(this, t)) {
                etapa = "pedido";
                Log.i("HopeBloqueio", "senha certa");
                estado("Liberado", "");
                dizer("Senha certa. Pode falar.");
            } else if (++erros >= 2) {
                Log.i("HopeBloqueio", "senha errada 2 vezes");
                etapa = "fim";
                dizer("Senha errada. Com o celular bloqueado eu não posso fazer nada.");
            } else {
                dizer("Não é essa. Tenta de novo.");
            }
            return;
        }
        if ("pedido".equals(etapa)) {
            fala.setText("“" + t + "”");
            if (HopeOverlay.FIM.matcher(t).find()) {
                etapa = "fim";
                dizer("Até mais!");
                return;
            }
            pensar(t);
        }
    }

    private void pensar(String t) {
        etapa = "pensando";
        titulo.setText("Pensando...");
        orbe.cor = Color.parseColor("#F5C04A");
        orbe.pulsar(true, true);
        new Thread(() -> {
            JSONObject r;
            try {
                r = HopeOverlay.Cerebro.conversar(this, t, true);
            } catch (Throwable e) {
                r = null;
            }
            final JSONObject fr = r;
            main.post(() -> {
                if (!ativa) return;
                if (fr == null) {
                    etapa = "pedido";
                    dizer("Não consegui pensar agora. Tenta de novo.");
                    return;
                }
                String txt = fr.optString("resposta", fr.optString("erro", ""));
                if (fr.optBoolean("precisa_desbloquear", false)) {
                    etapa = "desbloquear";
                    pendente = t;
                    dizer(txt.isEmpty() ? "Para isso preciso que você desbloqueie o celular." : txt);
                    return;
                }
                etapa = "pedido";
                dizer(txt.isEmpty() ? "Feito." : txt);
            });
        }).start();
    }

    private String pendente;

    /** Pede o desbloqueio do próprio Android (digital/rosto/PIN). Depois continua a tarefa no pop-up. */
    private void pedirDesbloqueio(String ignorado) {
        KeyguardManager km = (KeyguardManager) getSystemService(KEYGUARD_SERVICE);
        if (km == null || Build.VERSION.SDK_INT < 26) {
            fechar();
            return;
        }
        titulo.setText("Desbloqueie o celular");
        km.requestDismissKeyguard(this, new KeyguardManager.KeyguardDismissCallback() {
            @Override
            public void onDismissSucceeded() {
                String p = pendente;
                ativa = false;
                restaurarVoz();
                if (p != null) HopeOverlay.textoInicial = p;
                HopeWakeService.abrirPopup(getApplicationContext());
                finish();
            }

            @Override
            public void onDismissCancelled() {
                fechar();
            }

            @Override
            public void onDismissError() {
                fechar();
            }
        });
    }

    private void restaurarVoz() {
        HopeVoz.pararOuvir();
        HopeVoz.trocarOuvinte(this, anterior);
    }

    private void fechar() {
        if (!ativa) return;
        ativa = false;
        HopeVoz.pararOuvir();
        HopeVoz.calar();
        restaurarVoz();
        HopeWakeService.comando(getApplicationContext(), HopeWakeService.RETOMAR);
        finish();
    }

    @Override
    protected void onDestroy() {
        if (ativa) {
            ativa = false;
            restaurarVoz();
            HopeWakeService.comando(getApplicationContext(), HopeWakeService.RETOMAR);
        }
        super.onDestroy();
    }
}
