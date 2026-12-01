package br.pessoal.hope;

import android.animation.ValueAnimator;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.text.method.ScrollingMovementMethod;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.regex.Pattern;

/**
 * Pop-up da Hope por cima de qualquer app (estilo assistente): aparece embaixo sem tirar você do
 * app em que está. Dois modos:
 *  - popup: painel com a fala ao vivo, resposta, campo de texto, "Conversa contínua", "Abrir a Hope";
 *  - conversa: pílula pequena que escuta, responde e volta a escutar sozinha, com legenda opcional.
 * A IA (mesma memória e ferramentas do app) roda no serviço Python "Cerebro" (servico_cerebro.py).
 */
public class HopeOverlay {
    static final String PREFS = "hope_cfg";

    /** Ritmo da fala conforme o humor da Hope (cansada/triste = mais devagar, alegre = mais rápida). */
    static float fatorHumor(Context c) {
        try (BufferedReader r = new BufferedReader(new InputStreamReader(
                new FileInputStream(new File(c.getFilesDir(), "voz_humor"))))) {
            float f = Float.parseFloat(r.readLine().trim());
            return Math.max(0.85f, Math.min(1.1f, f));
        } catch (Exception e) {
            return 1f;
        }
    }
    static final int FUNDO = Color.parseColor("#1A1D24"), CARD2 = Color.parseColor("#232733"),
            TEXTO = Color.parseColor("#ECEEF2"), SUB = Color.parseColor("#9AA1AE"), PRI = Color.parseColor("#7C6CFF"),
            VERDE = Color.parseColor("#35C98A"), AMARELO = Color.parseColor("#FFC34D"),
            VERMELHO = Color.parseColor("#FF5D6C"), FRACO = Color.parseColor("#626A79");
    static final Pattern FIM = Pattern.compile("^\\s*(tchau|até mais|ate mais|pode parar|encerrar|encerra|"
            + "parar a conversa|obrigad[oa],? (é|e) só isso|era só isso|só isso,? obrigad[oa]|desligar)\\b",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    private static HopeOverlay atual;
    private static final Handler main = new Handler(Looper.getMainLooper());

    // ------------------------------------------------------------ API
    /** Chamado pelo Python quando você muda a voz em Ajustes. */
    public static void config(Context c, String voz, float vel, float tom, String nome) {
        c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString("voz", voz).putFloat("vel", vel)
                .putFloat("tom", tom).putString("nome", nome == null ? "" : nome).apply();
    }

    /** Pedido para já mandar ao abrir (ex.: tarefa começada com o celular bloqueado). */
    static volatile String textoInicial;

    public static boolean aberto() {
        return atual != null;
    }

    public static void mostrar(Context servico, Runnable aoFechar) {
        main.post(() -> {
            if (atual != null) {
                atual.ouvir();
                return;
            }
            atual = new HopeOverlay(servico, aoFechar);
            atual.abrir();
        });
    }

    // ------------------------------------------------------------ estado
    private final Context ctx;
    private final Runnable aoFechar;
    private final WindowManager wm;
    private final SharedPreferences prefs;
    private Raiz raiz;
    private WindowManager.LayoutParams lp;
    private String modo = "popup";
    private String estado = "parado";
    private String parcial = "";
    private int silencios = 0;
    private int tentativas = 0;  // nova tentativa após erro passageiro do reconhecedor
    private boolean encerrando = false;
    private boolean ativo = true;
    private boolean digitando = false;
    private HopeVoz.Ouvinte ouvinteAnterior;

    // views
    private Orbe orbe;
    private TextView status, eu, resposta, acoes, legenda, cc;
    private EditText entrada;

    private final Runnable planoB = this::enviarParcial;
    /** Silêncio que encerra a sua fala: o reconhecedor do Google corta em ~1 s, então juntamos os pedaços. */
    static final int SILENCIO_MS = 4000;
    private String juntado = "";          // o que você já falou nesta vez (pedaços finalizados)
    private long ultimaFala = 0;          // quando você falou por último
    private int conversa = 0;             // muda a cada pergunta/interrupção: respostas antigas são ignoradas
    private final Runnable enviarJuntado = this::enviarJuntado;
    private final Runnable autoFechar = this::fechar;

    private HopeOverlay(Context c, Runnable aoFechar) {
        this.ctx = c;
        this.aoFechar = aoFechar;
        this.wm = (WindowManager) c.getSystemService(Context.WINDOW_SERVICE);
        this.prefs = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private int dp(float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, ctx.getResources().getDisplayMetrics());
    }

    // ------------------------------------------------------------ abrir / fechar
    private void abrir() {
        ouvinteAnterior = HopeVoz.trocarOuvinte(ctx, (tipo, texto) -> main.post(() -> evento(tipo, texto)));
        if (prefs.getString("voz", "supertonic:4").startsWith("supertonic:") && HopeTts.instalado(ctx)) {
            HopeTts.preparar(ctx);
        }
        new Thread(() -> Cerebro.preaquecer(ctx)).start();
        HopeEscuta.preaquecer(ctx);
        final String inicial = textoInicial;
        textoInicial = null;
        if (inicial != null && !inicial.trim().isEmpty()) main.postDelayed(() -> processar(inicial), 700);
        raiz = new Raiz(ctx);
        lp = new WindowManager.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY, 0, PixelFormat.TRANSLUCENT);
        lp.gravity = Gravity.BOTTOM;
        montarPopup();
        try {
            wm.addView(raiz, lp);
        } catch (Throwable e) {
            // sem permissão de sobrepor (ou o Android recusou): abre a Hope normal, como antes
            HopeVoz.trocarOuvinte(ctx, ouvinteAnterior);
            atual = null;
            ativo = false;
            Intent i = new Intent(ctx, org.kivy.android.PythonActivity.class);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
            i.putExtra("hope_ouvir", true);
            i.putExtra("hope_origem", "ei_hope");
            try {
                ctx.startActivity(i);
            } catch (Throwable ignored) {
            }
            if (aoFechar != null) aoFechar.run();
            return;
        }
        raiz.setTranslationY(dp(300));
        raiz.animate().translationY(0).setDuration(220).start();
        ouvir();
    }

    public void fechar() {
        if (!ativo) return;
        ativo = false;
        main.removeCallbacks(planoB);
        main.removeCallbacks(autoFechar);
        HopeVoz.pararOuvir();
        HopeVoz.calar();
        HopeVoz.trocarOuvinte(ctx, ouvinteAnterior);
        if (orbe != null) orbe.pulsar(false, false);
        try {
            esconderTeclado();
            wm.removeView(raiz);
        } catch (Throwable ignored) {
        }
        atual = null;
        if (aoFechar != null) aoFechar.run();
    }

    private void abrirApp() {
        Intent i = new Intent(ctx, org.kivy.android.PythonActivity.class);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
        try {
            ctx.startActivity(i);
        } catch (Throwable ignored) {
        }
        fechar();
    }

    // ------------------------------------------------------------ telas
    private GradientDrawable fundo(int cor, float raio) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(cor);
        g.setCornerRadius(dp(raio));
        return g;
    }

    private TextView texto(String t, float sp, int cor, boolean negrito) {
        TextView v = new TextView(ctx);
        v.setText(t);
        v.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        v.setTextColor(cor);
        if (negrito) v.setTypeface(Typeface.DEFAULT_BOLD);
        return v;
    }

    private TextView botao(String t, int cor, View.OnClickListener ao) {
        TextView b = texto(t, 14, TEXTO, true);
        b.setGravity(Gravity.CENTER);
        b.setSingleLine(true);
        b.setBackground(fundo(cor, 14));
        b.setPadding(dp(14), dp(10), dp(14), dp(10));
        b.setOnClickListener(ao);
        return b;
    }

    private LinearLayout.LayoutParams lpLinha(int largura, int altura, float peso) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(largura, altura, peso);
        p.setMargins(dp(4), dp(4), dp(4), dp(4));
        return p;
    }

    private void montarPopup() {
        modo = "popup";
        raiz.removeAllViews();
        LinearLayout col = new LinearLayout(ctx);
        col.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable g = fundo(FUNDO, 26);
        g.setCornerRadii(new float[]{dp(26), dp(26), dp(26), dp(26), 0, 0, 0, 0});
        col.setBackground(g);
        col.setPadding(dp(18), dp(10), dp(18), dp(20));
        col.setElevation(dp(12));

        // puxador: arraste para cima para abrir a Hope completa
        View puxador = new View(ctx);
        puxador.setBackground(fundo(FRACO, 3));
        LinearLayout.LayoutParams pp = new LinearLayout.LayoutParams(dp(42), dp(5));
        pp.gravity = Gravity.CENTER_HORIZONTAL;
        pp.setMargins(0, dp(2), 0, dp(10));
        col.addView(puxador, pp);

        LinearLayout topo = new LinearLayout(ctx);
        topo.setGravity(Gravity.CENTER_VERTICAL);
        orbe = new Orbe(ctx);
        orbe.setOnClickListener(v -> tocouOrbe());
        topo.addView(orbe, new LinearLayout.LayoutParams(dp(56), dp(56)));
        LinearLayout tx = new LinearLayout(ctx);
        tx.setOrientation(LinearLayout.VERTICAL);
        tx.setPadding(dp(12), 0, 0, 0);
        String nome = prefs.getString("nome", "");
        status = texto(nome.isEmpty() ? "Oi! Tô ouvindo." : "Oi, " + nome + "! Tô ouvindo.", 17, TEXTO, true);
        eu = texto("", 14, SUB, false);
        tx.addView(status);
        tx.addView(eu);
        topo.addView(tx, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        col.addView(topo);
        ligarArrasto(topo);
        ligarArrasto(puxador);

        resposta = texto("", 16, TEXTO, false);
        resposta.setMaxLines(9);
        resposta.setVerticalScrollBarEnabled(true);
        resposta.setMovementMethod(new ScrollingMovementMethod());
        resposta.setPadding(0, dp(10), 0, 0);
        col.addView(resposta);
        acoes = texto("", 12, SUB, false);
        col.addView(acoes);

        LinearLayout barra = new LinearLayout(ctx);
        barra.setGravity(Gravity.CENTER_VERTICAL);
        barra.setPadding(0, dp(10), 0, 0);
        entrada = new EditText(ctx);
        entrada.setHint("Digite para a Hope...");
        entrada.setHintTextColor(FRACO);
        entrada.setTextColor(TEXTO);
        entrada.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        entrada.setSingleLine(true);
        entrada.setImeOptions(EditorInfo.IME_ACTION_SEND);
        entrada.setBackground(fundo(CARD2, 14));
        entrada.setPadding(dp(14), dp(10), dp(14), dp(10));
        entrada.setOnFocusChangeListener((v, f) -> {
            digitando = f;
            if (f) {
                main.removeCallbacks(autoFechar);
                if ("ouvindo".equals(estado)) {
                    HopeVoz.pararOuvir();
                    definirEstado("parado");
                }
            }
        });
        entrada.setOnEditorActionListener((v, acao, ev) -> {
            enviarDigitado();
            return true;
        });
        barra.addView(entrada, new LinearLayout.LayoutParams(0, dp(46), 1));
        barra.addView(botao("🎤", CARD2, v -> {
            esconderTeclado();
            ouvir();
        }), lpLinha(dp(46), dp(46), 0));
        barra.addView(botao("➤", PRI, v -> enviarDigitado()), lpLinha(dp(46), dp(46), 0));
        col.addView(barra);

        LinearLayout rodape = new LinearLayout(ctx);
        rodape.setPadding(0, dp(8), 0, 0);
        rodape.addView(botao("🎧 Conversa", CARD2, v -> modoConversa()), lpLinha(0, dp(44), 1.3f));
        rodape.addView(botao("Abrir a Hope", CARD2, v -> abrirApp()), lpLinha(0, dp(44), 1f));
        rodape.addView(botao("✕", CARD2, v -> fechar()), lpLinha(dp(44), dp(44), 0));
        col.addView(rodape);

        raiz.addView(col, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT));
        legenda = null;
        cc = null;
        lp.flags = WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH;
        lp.softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
                | WindowManager.LayoutParams.SOFT_INPUT_STATE_HIDDEN;
        lp.y = 0;
        definirEstado(estado);
    }

    private void montarPilula() {
        modo = "conversa";
        esconderTeclado();
        raiz.removeAllViews();
        LinearLayout lin = new LinearLayout(ctx);
        lin.setGravity(Gravity.CENTER_VERTICAL);
        lin.setBackground(fundo(FUNDO, 30));
        lin.setPadding(dp(10), dp(8), dp(8), dp(8));
        lin.setElevation(dp(12));
        orbe = new Orbe(ctx);
        orbe.setOnClickListener(v -> tocouOrbe());
        lin.addView(orbe, new LinearLayout.LayoutParams(dp(44), dp(44)));
        legenda = texto("", 14, TEXTO, false);
        legenda.setMaxLines(3);
        legenda.setPadding(dp(10), 0, dp(6), 0);
        lin.addView(legenda, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        cc = botao("CC", prefs.getBoolean("legenda", true) ? PRI : CARD2, v -> alternarLegenda());
        cc.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        cc.setPadding(0, 0, 0, 0);
        lin.addView(cc, lpLinha(dp(40), dp(40), 0));
        TextView expandir = botao("⤢", CARD2, v -> {
            montarPopup();
            atualizarJanela();
        });
        expandir.setPadding(0, 0, 0, 0);
        lin.addView(expandir, lpLinha(dp(40), dp(40), 0));
        TextView sair = botao("✕", CARD2, v -> fechar());
        sair.setPadding(0, 0, 0, 0);
        lin.addView(sair, lpLinha(dp(40), dp(40), 0));
        FrameLayout.LayoutParams fp = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT);
        fp.setMargins(dp(12), 0, dp(12), dp(14));
        raiz.addView(lin, fp);
        status = null;
        eu = null;
        resposta = null;
        acoes = null;
        entrada = null;
        // a pílula não rouba o teclado nem os toques: dá para continuar usando o app de baixo
        lp.flags = WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL;
        definirEstado(estado);
    }

    private void atualizarJanela() {
        try {
            wm.updateViewLayout(raiz, lp);
        } catch (Throwable ignored) {
        }
    }

    private void modoConversa() {
        main.removeCallbacks(autoFechar);
        montarPilula();
        atualizarJanela();
        if ("parado".equals(estado)) ouvir();
    }

    private void alternarLegenda() {
        boolean nova = !prefs.getBoolean("legenda", true);
        prefs.edit().putBoolean("legenda", nova).apply();
        if (cc != null) cc.setBackground(fundo(nova ? PRI : CARD2, 14));
        definirEstado(estado);
    }

    private void ligarArrasto(View v) {
        final float[] inicio = {0};
        v.setOnTouchListener((view, ev) -> {
            if (ev.getAction() == MotionEvent.ACTION_DOWN) {
                inicio[0] = ev.getRawY();
                return true;
            }
            if (ev.getAction() == MotionEvent.ACTION_MOVE) {
                float d = inicio[0] - ev.getRawY();
                raiz.setTranslationY(Math.min(0, -d / 3));
                if (d > dp(90)) {
                    raiz.setTranslationY(0);
                    abrirApp();
                }
                return true;
            }
            if (ev.getAction() == MotionEvent.ACTION_UP || ev.getAction() == MotionEvent.ACTION_CANCEL) {
                float d = ev.getRawY() - inicio[0];
                raiz.animate().translationY(0).setDuration(150).start();
                if (d > dp(80)) fechar();  // arrastou para baixo: fecha
                else if (Math.abs(d) < dp(6) && view == orbe) tocouOrbe();
                return true;
            }
            return false;
        });
    }

    private void esconderTeclado() {
        try {
            if (entrada != null) {
                InputMethodManager imm = (InputMethodManager) ctx.getSystemService(Context.INPUT_METHOD_SERVICE);
                imm.hideSoftInputFromWindow(entrada.getWindowToken(), 0);
                entrada.clearFocus();
            }
        } catch (Throwable ignored) {
        }
        digitando = false;
    }

    // ------------------------------------------------------------ estados
    private void definirEstado(String e) {
        estado = e;
        int cor;
        String msg;
        switch (e) {
            case "ouvindo": cor = VERDE; msg = "Pode falar, tô ouvindo"; break;
            case "pensando": cor = AMARELO; msg = "Pensando..."; break;
            case "falando": cor = PRI; msg = "conversa".equals(modo) ? "Toque na bolinha para interromper" : ""; break;
            default: cor = FRACO; msg = "Toque na bolinha para falar";
        }
        if (orbe != null) {
            orbe.cor = cor;
            orbe.pulsar(!"parado".equals(e), "pensando".equals(e));
        }
        if ("popup".equals(modo) && status != null) {
            if (!msg.isEmpty() || !"falando".equals(e)) status.setText(msg.isEmpty() ? status.getText() : msg);
        }
        if ("conversa".equals(modo) && legenda != null) {
            boolean comLegenda = prefs.getBoolean("legenda", true);
            if (!"falando".equals(e) || !comLegenda) {
                legenda.setTextColor("parado".equals(e) ? SUB : TEXTO);
                legenda.setText("falando".equals(e) ? "Hope está falando..." : msg);
            }
        }
    }

    private void ouvir() {
        if (!ativo) return;
        juntado = "";
        main.removeCallbacks(enviarJuntado);
        main.removeCallbacks(autoFechar);
        main.removeCallbacks(planoB);
        parcial = "";
        if (eu != null) eu.setText("");
        definirEstado("ouvindo");
        HopeVoz.ouvir();
    }

    /** Religa o reconhecedor sem perder o que você já falou (ele cortou antes dos 4 s de silêncio). */
    private void continuarOuvindo() {
        if (!ativo || !"ouvindo".equals(estado)) return;
        parcial = "";
        HopeVoz.ouvir();
    }

    /** Passaram 4 s sem você falar: manda tudo o que foi juntado. */
    private void enviarJuntado() {
        if (!ativo || !"ouvindo".equals(estado)) return;
        String t = (juntado + " " + parcial).trim();
        if (t.isEmpty()) return;
        long falta = SILENCIO_MS - (System.currentTimeMillis() - ultimaFala);
        if (falta > 150) {  // você voltou a falar no meio: espera de novo
            main.postDelayed(enviarJuntado, falta);
            return;
        }
        juntado = "";
        parcial = "";
        HopeVoz.pararOuvir();
        processar(t);
    }

    private void mostrarOuvido(String extra) {
        String t = (juntado + " " + extra).trim();
        if (eu != null) eu.setText(t);
        if (legenda != null) {
            legenda.setTextColor(SUB);
            legenda.setText(t);
        }
    }

    private void tocouOrbe() {
        switch (estado) {
            case "falando":
            case "pensando":
                // interrompe: para de falar, ignora o resto da resposta que ainda vinha e escuta você
                conversa++;
                HopeVoz.calar();
                ouvir();
                break;
            case "ouvindo":
                HopeVoz.pararOuvir();
                definirEstado("parado");
                break;
            case "parado":
                ouvir();
                break;
            default:
                break;
        }
    }

    private void evento(String tipo, String txt) {
        if (!ativo) return;
        switch (tipo) {
            case "nivel":
                try {
                    if (orbe != null) orbe.nivel = Math.max(0f, (Float.parseFloat(txt) + 2f) / 12f);
                } catch (Throwable ignored) {
                }
                break;
            case "comecou":
                if ("ouvindo".equals(estado)) {
                    ultimaFala = System.currentTimeMillis();
                    main.removeCallbacks(enviarJuntado);
                }
                break;
            case "parcial":
                if ("ouvindo".equals(estado)) {
                    if (txt.trim().isEmpty()) break;  // parcial vazio não apaga a mensagem
                    parcial = txt;
                    ultimaFala = System.currentTimeMillis();
                    main.removeCallbacks(enviarJuntado);
                    mostrarOuvido(txt);
                }
                break;
            case "fim_voz":
                if ("ouvindo".equals(estado)) {
                    ultimaFala = System.currentTimeMillis();
                    main.removeCallbacks(planoB);
                    if (HopeVoz.escutaPropria()) {
                        // já esperou o silêncio; agora está transcrevendo
                        if (status != null) status.setText("Entendendo...");
                    } else {
                        main.postDelayed(planoB, SILENCIO_MS + 500);
                    }
                }
                break;
            case "final":
                tentativas = 0;
                if ("ouvindo".equals(estado)) {
                    main.removeCallbacks(planoB);
                    String t = !txt.trim().isEmpty() ? txt.trim() : parcial.trim();
                    if (!t.isEmpty() && HopeVoz.escutaPropria()) {
                        // escuta própria: o "final" já vem depois dos 4 s de silêncio, com a frase inteira
                        juntado = "";
                        processar(t);
                    } else if (!t.isEmpty()) {
                        // guarda o pedaço e continua ouvindo: só envia depois de 4 s de silêncio
                        juntado = (juntado + " " + t).trim();
                        parcial = "";
                        ultimaFala = System.currentTimeMillis();
                        mostrarOuvido("");
                        main.removeCallbacks(enviarJuntado);
                        main.postDelayed(enviarJuntado, SILENCIO_MS);
                        main.postDelayed(this::continuarOuvindo, 150);
                    } else if (!juntado.isEmpty()) {
                        main.removeCallbacks(enviarJuntado);
                        main.postDelayed(enviarJuntado, 100);
                    } else {
                        silencio();
                    }
                }
                break;
            case "erro":
                if ("ouvindo".equals(estado)) {
                    main.removeCallbacks(planoB);
                    boolean semFala = "6".equals(txt) || "7".equals(txt);
                    if (semFala && !parcial.trim().isEmpty()) {
                        juntado = (juntado + " " + parcial.trim()).trim();
                        parcial = "";
                    }
                    if (semFala && !juntado.isEmpty()) {
                        // ainda dentro dos 4 s: continua ouvindo; senão, envia
                        if (System.currentTimeMillis() - ultimaFala < SILENCIO_MS - 300) {
                            main.postDelayed(this::continuarOuvindo, 150);
                            main.removeCallbacks(enviarJuntado);
                            main.postDelayed(enviarJuntado, SILENCIO_MS - (System.currentTimeMillis() - ultimaFala));
                        } else {
                            enviarJuntado();
                        }
                    } else if (semFala) silencio();
                    else if ("8".equals(txt)) main.postDelayed(this::ouvir, 600);
                    else if (!"9".equals(txt) && tentativas++ < 1) main.postDelayed(this::ouvir, 600);
                    else {
                        definirEstado("parado");
                        String m = "9".equals(txt) ? "A Hope precisa da permissão do microfone"
                                : "Não consegui ouvir agora. Toque para tentar de novo";
                        if (status != null) status.setText(m);
                        if (legenda != null) legenda.setText(m);
                    }
                }
                break;
            case "fim_fala":
                if ("falando".equals(estado) && !txt.startsWith("parte_")) {
                    if (encerrando) fechar();
                    else if ("conversa".equals(modo)) main.postDelayed(this::ouvir, 250);
                    else {
                        definirEstado("parado");
                        if (status != null) status.setText("Quer mais alguma coisa? Toque na bolinha");
                        if (!digitando) main.postDelayed(autoFechar, 20000);
                    }
                }
                break;
            default:
                break;
        }
    }

    private void enviarParcial() {
        if (ativo && "ouvindo".equals(estado) && !(juntado + parcial).trim().isEmpty()) {
            juntado = (juntado + " " + parcial).trim();
            parcial = "";
            enviarJuntado();
        }
    }

    private void silencio() {
        silencios++;
        if ("conversa".equals(modo) && silencios < 2) {
            main.postDelayed(this::ouvir, 300);
            return;
        }
        silencios = 0;
        definirEstado("parado");
        if ("popup".equals(modo) && !digitando) main.postDelayed(autoFechar, 25000);
    }

    private void enviarDigitado() {
        if (entrada == null) return;
        String t = entrada.getText().toString().trim();
        if (t.isEmpty() || "pensando".equals(estado)) return;
        entrada.setText("");
        esconderTeclado();
        if ("ouvindo".equals(estado)) HopeVoz.pararOuvir();
        if ("falando".equals(estado)) HopeVoz.calar();
        processar(t);
    }

    private void processar(String t) {
        silencios = 0;
        main.removeCallbacks(autoFechar);
        if (eu != null) eu.setText("“" + t + "”");
        if (acoes != null) acoes.setText("");
        if (FIM.matcher(t).find()) {
            encerrando = true;
            responder("Até mais!", false);
            return;
        }
        definirEstado("pensando");
        if (resposta != null) resposta.setText("");
        // enquanto a Hope trabalha (tarefas em apps levam vários passos), mostra o passo atual
        final boolean[] pronto = {false};
        new Thread(() -> {
            String ultimo = "";
            while (!pronto[0] && ativo) {
                try {
                    Thread.sleep(900);
                    JSONObject i = Cerebro.info(ctx);
                    if (i == null) continue;
                    String passo = Cerebro.pedir(i, new JSONObject().put("tipo", "progresso"), 1500)
                            .optString("passo", "");
                    if (!passo.isEmpty() && !passo.equals(ultimo) && !pronto[0]) {
                        ultimo = passo;
                        final String p = passo;
                        main.post(() -> {
                            if (!"pensando".equals(estado)) return;
                            if (status != null) status.setText(p);
                            if (legenda != null) legenda.setText(p);
                        });
                    }
                } catch (Throwable ignored) {
                }
            }
        }).start();
        // fala em fluxo: cada frase que chega do cérebro já vai para a voz (as próximas são geradas enquanto ela fala)
        final boolean[] comecou = {false};
        final StringBuilder dito = new StringBuilder();
        final int minha = ++conversa;
        new Thread(() -> {
            String txt;
            boolean erro = false;
            StringBuilder chips = new StringBuilder();
            long inicio = System.currentTimeMillis();
            try {
                JSONObject r = Cerebro.conversarFluxo(ctx, t, trecho -> main.post(() -> {
                    if (!ativo || minha != conversa) return;
                    if (!comecou[0]) {
                        comecou[0] = true;
                        pronto[0] = true;
                        android.util.Log.i("HopeOverlay", "1ª frase em " + (System.currentTimeMillis() - inicio) + " ms");
                        if (resposta != null) {
                            resposta.setTextColor(TEXTO);
                            resposta.setText("");
                        }
                        if (status != null) status.setText("");
                        definirEstado("falando");
                        HopeVoz.fluxoIniciar(prefs.getString("voz", "supertonic:4"), prefs.getFloat("vel", 1f) * fatorHumor(ctx),
                                prefs.getFloat("tom", 1f));
                    }
                    dito.append(trecho).append(' ');
                    if (resposta != null) resposta.setText(dito.toString().trim());
                    if (legenda != null && prefs.getBoolean("legenda", true)) {
                        legenda.setTextColor(TEXTO);
                        legenda.setText(dito.toString().trim());
                    }
                    HopeVoz.fluxoAdicionar(trecho);
                }));
                pronto[0] = true;
                android.util.Log.i("HopeOverlay", "IA respondeu em " + (System.currentTimeMillis() - inicio) + " ms");
                txt = r.optString("resposta", "");
                String e = r.optString("erro", "");
                JSONArray a = r.optJSONArray("acoes");
                if (a != null) {
                    for (int i = 0; i < a.length(); i++) {
                        JSONObject x = a.getJSONObject(i);
                        chips.append(x.optBoolean("ok", true) ? "✓ " : "✗ ").append(x.optString("rotulo"));
                        String d = x.optString("detalhe", "");
                        if (!d.isEmpty()) chips.append(" · ").append(d);
                        chips.append("\n");
                    }
                }
                if (txt.isEmpty() && !e.isEmpty()) {
                    txt = e;
                    erro = true;
                }
            } catch (Throwable ex) {
                txt = "Não consegui falar com o meu cérebro agora. Abra a Hope uma vez e tente de novo.";
                erro = true;
            }
            pronto[0] = true;
            final String fTxt = txt, fChips = chips.toString().trim();
            final boolean fErro = erro;
            main.post(() -> {
                if (minha != conversa) return;  // você interrompeu: ignora esta resposta
                if (acoes != null) acoes.setText(fChips);
                if (comecou[0]) {
                    // já está falando em fluxo: só mostra o texto final e avisa que não vem mais nada
                    if (resposta != null && !fTxt.isEmpty()) resposta.setText(fTxt);
                    HopeVoz.fluxoTerminar();
                } else {
                    responder(fTxt, fErro);
                }
            });
        }).start();
    }

    private void responder(String txt, boolean erro) {
        if (!ativo) return;
        if (resposta != null) {
            resposta.setTextColor(erro ? VERMELHO : TEXTO);
            resposta.setText(txt);
            resposta.scrollTo(0, 0);
        }
        if (status != null) status.setText("");
        definirEstado("falando");
        if (legenda != null && prefs.getBoolean("legenda", true)) {
            legenda.setTextColor(erro ? VERMELHO : TEXTO);
            legenda.setText(txt);
        }
        if (txt == null || txt.trim().isEmpty()) {
            evento("fim_fala", "fim_vazio");
            return;
        }
        HopeVoz.falar(txt, prefs.getString("voz", "supertonic:4"), prefs.getFloat("vel", 1f) * fatorHumor(ctx),
                prefs.getFloat("tom", 1f));
    }

    // ------------------------------------------------------------ peças
    /** Janela raiz: fecha ao tocar fora (no pop-up) e no botão voltar. */
    private class Raiz extends FrameLayout {
        Raiz(Context c) {
            super(c);
        }

        @Override
        public boolean dispatchKeyEvent(KeyEvent ev) {
            if (ev.getKeyCode() == KeyEvent.KEYCODE_BACK && ev.getAction() == KeyEvent.ACTION_UP) {
                if (digitando) esconderTeclado();
                else fechar();
                return true;
            }
            return super.dispatchKeyEvent(ev);
        }

        @Override
        public boolean onTouchEvent(MotionEvent ev) {
            if (ev.getAction() == MotionEvent.ACTION_OUTSIDE && "popup".equals(modo) && !digitando) {
                fechar();
                return true;
            }
            return super.onTouchEvent(ev);
        }
    }

    /** Bolinha da Hope: muda de cor com o estado, pulsa e cresce com o volume da sua voz. */
    static class Orbe extends View {
        int cor = FRACO;
        float escala = 1f;
        float nivel = 0f;
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        private ValueAnimator anim;

        Orbe(Context c) {
            super(c);
        }

        void pulsar(boolean sim, boolean rapido) {
            if (anim != null) anim.cancel();
            anim = null;
            if (sim) {
                anim = ValueAnimator.ofFloat(0.92f, 1.1f);
                anim.setDuration(rapido ? 380 : 820);
                anim.setRepeatMode(ValueAnimator.REVERSE);
                anim.setRepeatCount(ValueAnimator.INFINITE);
                anim.addUpdateListener(a -> {
                    escala = (float) a.getAnimatedValue();
                    invalidate();
                });
                anim.start();
            } else {
                escala = 1f;
                invalidate();
            }
        }

        @Override
        protected void onDraw(Canvas c) {
            float cx = getWidth() / 2f, cy = getHeight() / 2f, r = Math.min(cx, cy) * 0.62f;
            float extra = Math.min(1f, Math.max(0f, nivel)) * 0.3f;
            float[][] aneis = {{1.55f + extra, 0.10f}, {1.3f + extra * 0.7f, 0.18f}, {1.12f, 0.3f}};
            for (float[] a : aneis) {
                p.setColor(cor);
                p.setAlpha((int) (255 * a[1]));
                c.drawCircle(cx, cy, Math.min(cx, r * a[0] * escala), p);
            }
            p.setColor(cor);
            p.setAlpha(255);
            c.drawCircle(cx, cy, r, p);
            p.setColor(Color.WHITE);
            p.setAlpha(64);
            c.drawCircle(cx - r * 0.25f, cy - r * 0.25f, r * 0.28f, p);
        }
    }

    /** Conversa com o cérebro Python (servico_cerebro.py) por socket local + senha. */
    static class Cerebro {
        static JSONObject info(Context c) {
            try (FileInputStream in = new FileInputStream(new File(c.getFilesDir(), "cerebro.json"))) {
                byte[] b = new byte[in.available()];
                int n = in.read(b);
                return new JSONObject(new String(b, 0, Math.max(0, n), StandardCharsets.UTF_8));
            } catch (Throwable e) {
                return null;
            }
        }

        static JSONObject pedir(JSONObject info, JSONObject p, int timeoutMs) throws Exception {
            p.put("token", info.getString("token"));
            try (Socket s = new Socket()) {
                s.connect(new InetSocketAddress("127.0.0.1", info.getInt("porta")), 2000);
                s.setSoTimeout(timeoutMs);
                OutputStream out = s.getOutputStream();
                out.write((p.toString() + "\n").getBytes(StandardCharsets.UTF_8));
                out.flush();
                BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8));
                String linha = in.readLine();
                if (linha == null) throw new java.io.IOException("cérebro não respondeu");
                return new JSONObject(linha);
            }
        }

        static boolean vivo(Context c) {
            JSONObject i = info(c);
            if (i == null) return false;
            try {
                return pedir(i, new JSONObject().put("tipo", "ping"), 1500).optBoolean("ok", false);
            } catch (Throwable e) {
                return false;
            }
        }

        /** Garante o cérebro rodando (sobe o serviço Python se preciso). */
        static synchronized JSONObject garantir(Context c) throws Exception {
            if (vivo(c)) return info(c);
            new File(c.getFilesDir(), "cerebro.json").delete();
            ServiceCerebro.start(c, "");
            long limite = System.currentTimeMillis() + 30000;
            while (System.currentTimeMillis() < limite) {
                Thread.sleep(300);
                if (vivo(c)) return info(c);
            }
            throw new java.io.IOException("o cérebro da Hope não iniciou");
        }

        static void preaquecer(Context c) {
            try {
                garantir(c);
            } catch (Throwable ignored) {
            }
        }

        static JSONObject conversar(Context c, String texto) throws Exception {
            return conversar(c, texto, false);
        }

        /** Conversa recebendo a resposta frase por frase (aoTrecho) antes do resultado final. */
        static JSONObject conversarFluxo(Context c, String texto, java.util.function.Consumer<String> aoTrecho)
                throws Exception {
            JSONObject info = garantir(c);
            JSONObject p = new JSONObject().put("tipo", "conversar").put("texto", texto).put("voz", true)
                    .put("fluxo", true).put("token", info.getString("token"));
            try (Socket s = new Socket()) {
                s.connect(new InetSocketAddress("127.0.0.1", info.getInt("porta")), 2000);
                s.setSoTimeout(330000);
                OutputStream out = s.getOutputStream();
                out.write((p.toString() + "\n").getBytes(StandardCharsets.UTF_8));
                out.flush();
                BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8));
                String linha;
                while ((linha = in.readLine()) != null) {
                    JSONObject j = new JSONObject(linha);
                    if (j.has("trecho")) aoTrecho.accept(j.optString("trecho"));
                    else return j;
                }
                throw new java.io.IOException("cérebro não respondeu");
            }
        }

        /** bloqueado = celular bloqueado: a IA só usa o que é dela e pede desbloqueio para o resto. */
        static JSONObject conversar(Context c, String texto, boolean bloqueado) throws Exception {
            JSONObject i = garantir(c);
            return pedir(i, new JSONObject().put("tipo", "conversar").put("texto", texto).put("voz", true)
                    .put("bloqueado", bloqueado), 330000);
        }
    }
}
