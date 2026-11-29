package br.pessoal.hope;

import android.accessibilityservice.AccessibilityService;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.graphics.Rect;
import android.os.Bundle;
import android.util.Log;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * "Olhos e mãos" da Hope: serviço de acessibilidade que lê a tela do app aberto e toca, escreve
 * e rola nele, a pedido seu. Só funciona nos apps permitidos (bancos, carteiras, senhas e a tela
 * de bloqueio ficam bloqueados por padrão), nunca lê nem escreve em campo de senha, e botões que
 * não têm volta (enviar, pagar, excluir...) só são tocados depois que você confirma.
 *
 * O cérebro (outro processo) fala com este serviço por um socket local (127.0.0.1) com senha
 * aleatória gravada em files/olhos.json, como o servico_cerebro.py.
 *   pedido:   {"token", "acao": "ler" | "tocar" | "escrever" | "rolar" | "global", ...}
 */
public class HopeOlhos extends AccessibilityService {
    public static final String PREFS = "hope_olhos";
    private static volatile HopeOlhos ativo;
    private ServerSocket servidor;
    private String token;
    private final List<AccessibilityNodeInfo> marcados = new ArrayList<>();

    /** Palavras de botões que não têm volta: só com confirmação. */
    static final String[] SEM_VOLTA = {"enviar", "send", "pagar", "pague", "pagamento", "pix", "transferir",
            "confirmar", "confirmo", "comprar", "finalizar", "concluir compra", "assinar", "excluir", "apagar",
            "deletar", "remover", "desinstalar", "publicar", "postar", "compartilhar", "aceitar", "ligar",
            "chamar", "sair da conta", "encerrar", "cancelar assinatura", "doar", "reservar", "contratar"};

    /** Bloqueados sempre que o nome do pacote tiver uma destas partes (bancos, pagamento, senhas). */
    static final String[] BLOQUEIO_PADRAO = {"bank", "banco", "bradesco", "itau", "caixa", "santander", "nubank",
            "com.nu.", "intermedium", "bancointer", "c6bank", "picpay", "mercadopago", "pagbank", "pagseguro",
            "sicoob", "sicredi", "bb.android", "btgpactual", "br.com.xp", "binance", "wallet", "paypal", "payments",
            "1password", "bitwarden", "lastpass", "keepass", "dashlane", "authenticator", "authy",
            "com.android.systemui", "com.android.settings", "packageinstaller", "permissioncontroller",
            "br.pessoal.hope"};

    public static boolean ligado() {
        return ativo != null;
    }

    // ------------------------------------------------------------ ciclo de vida
    @Override
    protected void onServiceConnected() {
        ativo = this;
        new Thread(this::servir, "HopeOlhos").start();
        Log.i("HopeOlhos", "acessibilidade ligada");
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent e) {
    }

    @Override
    public void onInterrupt() {
    }

    @Override
    public void onDestroy() {
        ativo = null;
        try {
            if (servidor != null) servidor.close();
        } catch (Throwable ignored) {
        }
        new File(getFilesDir(), "olhos.json").delete();
        super.onDestroy();
    }

    private void servir() {
        try {
            byte[] r = new byte[16];
            new SecureRandom().nextBytes(r);
            StringBuilder sb = new StringBuilder();
            for (byte b : r) sb.append(String.format("%02x", b));
            token = sb.toString();
            servidor = new ServerSocket(0, 4, InetAddress.getByName("127.0.0.1"));
            File arq = new File(getFilesDir(), "olhos.json");
            File tmp = new File(getFilesDir(), "olhos.json.tmp");
            try (OutputStream o = new FileOutputStream(tmp)) {
                o.write(new JSONObject().put("porta", servidor.getLocalPort()).put("token", token).toString()
                        .getBytes(StandardCharsets.UTF_8));
            }
            tmp.renameTo(arq);
            while (!servidor.isClosed()) {
                Socket s = servidor.accept();
                new Thread(() -> atender(s)).start();
            }
        } catch (Throwable e) {
            Log.w("HopeOlhos", "servidor parou: " + e);
        }
    }

    private void atender(Socket s) {
        try (Socket sock = s) {
            sock.setSoTimeout(20000);
            BufferedReader in = new BufferedReader(new InputStreamReader(sock.getInputStream(), StandardCharsets.UTF_8));
            String linha = in.readLine();
            JSONObject res;
            try {
                JSONObject p = new JSONObject(linha == null ? "{}" : linha);
                if (!token.equals(p.optString("token"))) res = erro("proibido");
                else res = executar(p);
            } catch (Throwable e) {
                res = erro("falhou: " + e.getMessage());
            }
            OutputStream o = sock.getOutputStream();
            o.write((res.toString() + "\n").getBytes(StandardCharsets.UTF_8));
            o.flush();
        } catch (Throwable ignored) {
        }
    }

    static JSONObject erro(String m) {
        try {
            return new JSONObject().put("ok", false).put("erro", m);
        } catch (Throwable e) {
            return new JSONObject();
        }
    }

    // ------------------------------------------------------------ permissões por app
    static SharedPreferences prefs(Context c) {
        return c.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static Set<String> lista(Context c, String chave) {
        Set<String> s = new HashSet<>();
        for (String x : prefs(c).getString(chave, "").split(",")) {
            if (!x.trim().isEmpty()) s.add(x.trim());
        }
        return s;
    }

    /** modo: "todos" (menos os bloqueados) ou "so_permitidos". Listas: pacotes separados por vírgula. */
    public static void configurar(Context c, String modo, String permitidos, String bloqueados) {
        prefs(c).edit().putString("modo", modo).putString("permitidos", permitidos)
                .putString("bloqueados", bloqueados).apply();
    }

    public static boolean bloqueadoPorPadrao(String pkg) {
        String p = pkg.toLowerCase(Locale.ROOT);
        for (String b : BLOQUEIO_PADRAO) {
            if (p.contains(b)) return true;
        }
        return false;
    }

    public static boolean permitido(Context c, String pkg) {
        if (pkg == null || pkg.isEmpty()) return false;
        if (pkg.equals(c.getPackageName())) return false;
        if (lista(c, "bloqueados").contains(pkg)) return false;
        Set<String> perm = lista(c, "permitidos");
        if ("so_permitidos".equals(prefs(c).getString("modo", "todos"))) return perm.contains(pkg);
        if (perm.contains(pkg)) return true;  // você liberou de propósito
        return !bloqueadoPorPadrao(pkg);
    }

    String nomeApp(String pkg) {
        try {
            PackageManager pm = getPackageManager();
            ApplicationInfo ai = pm.getApplicationInfo(pkg, 0);
            return pm.getApplicationLabel(ai).toString();
        } catch (Throwable e) {
            return pkg;
        }
    }

    // ------------------------------------------------------------ janela atual (sem o pop-up da Hope)
    private AccessibilityNodeInfo raizDoApp() {
        AccessibilityNodeInfo melhor = null;
        try {
            for (AccessibilityWindowInfo w : getWindows()) {
                if (w.getType() != AccessibilityWindowInfo.TYPE_APPLICATION) continue;
                AccessibilityNodeInfo r = w.getRoot();
                if (r == null || r.getPackageName() == null) continue;
                if (getPackageName().contentEquals(r.getPackageName())) continue;
                if (w.isActive() || w.isFocused() || melhor == null) melhor = r;
                if (w.isActive()) break;
            }
        } catch (Throwable ignored) {
        }
        if (melhor == null) {
            AccessibilityNodeInfo r = getRootInActiveWindow();
            if (r != null && r.getPackageName() != null && !getPackageName().contentEquals(r.getPackageName())) {
                melhor = r;
            }
        }
        return melhor;
    }

    static String norm(CharSequence cs) {
        if (cs == null) return "";
        String s = Normalizer.normalize(cs.toString(), Normalizer.Form.NFD).replaceAll("\\p{M}", "");
        return s.toLowerCase(Locale.ROOT).trim();
    }

    static String rotulo(AccessibilityNodeInfo n) {
        CharSequence t = n.getText();
        CharSequence d = n.getContentDescription();
        String s = t != null && t.length() > 0 ? t.toString() : (d != null ? d.toString() : "");
        if (s.isEmpty() && n.getHintText() != null) s = n.getHintText().toString();
        return s.replace('\n', ' ').trim();
    }

    private static boolean clicavel(AccessibilityNodeInfo n) {
        return n.isClickable() || n.isLongClickable() || n.isCheckable();
    }

    // ------------------------------------------------------------ ler
    private JSONObject ler(int limite) throws Exception {
        AccessibilityNodeInfo raiz = raizDoApp();
        if (raiz == null) return erro("não achei nenhum app aberto na tela");
        String pkg = raiz.getPackageName().toString();
        JSONObject res = new JSONObject().put("ok", true).put("app", nomeApp(pkg)).put("pacote", pkg);
        if (!permitido(this, pkg)) {
            return res.put("ok", false).put("bloqueado", true)
                    .put("erro", "O app " + nomeApp(pkg) + " está bloqueado para a Hope (Ajustes > Ver a tela).");
        }
        synchronized (marcados) {
            marcados.clear();
            StringBuilder sb = new StringBuilder();
            percorrer(raiz, sb, 0, limite);
            res.put("tela", sb.toString());
        }
        return res;
    }

    private void percorrer(AccessibilityNodeInfo n, StringBuilder sb, int prof, int limite) {
        if (n == null || sb.length() > limite || prof > 40) return;
        if (!n.isVisibleToUser()) return;
        String r = rotulo(n);
        boolean campo = n.isEditable();
        boolean botao = clicavel(n);
        if (n.isPassword()) {
            marcados.add(n);
            sb.append('[').append(marcados.size()).append("] (campo de senha: a Hope não mexe)\n");
        } else if (campo || botao) {
            marcados.add(n);
            sb.append('[').append(marcados.size()).append("] ");
            sb.append(campo ? "campo" : (n.isCheckable() ? (n.isChecked() ? "marcado" : "desmarcado") : "botão"));
            if (!r.isEmpty()) sb.append(": ").append(r);
            else if (n.getViewIdResourceName() != null) {
                String id = n.getViewIdResourceName();
                sb.append(" (").append(id.substring(id.indexOf('/') + 1)).append(')');
            }
            sb.append('\n');
        } else if (!r.isEmpty()) {
            sb.append(r).append('\n');
        }
        if (n.isScrollable() && prof < 30) sb.append("(lista que rola)\n");
        for (int i = 0; i < n.getChildCount(); i++) {
            percorrer(n.getChild(i), sb, prof + 1, limite);
        }
    }

    // ------------------------------------------------------------ achar um elemento
    private AccessibilityNodeInfo achar(JSONObject p, AccessibilityNodeInfo raiz, boolean querCampo) {
        int num = p.optInt("numero", 0);
        if (num > 0) {
            synchronized (marcados) {
                if (num <= marcados.size()) return marcados.get(num - 1);
            }
        }
        String alvo = norm(p.optString("texto", ""));
        if (alvo.isEmpty()) {
            if (querCampo) {
                AccessibilityNodeInfo f = raiz.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
                if (f != null && f.isEditable()) return f;
                return primeiroCampo(raiz);
            }
            return null;
        }
        AccessibilityNodeInfo[] melhor = {null};
        int[] nota = {0};
        buscar(raiz, alvo, querCampo, melhor, nota, 0);
        return melhor[0];
    }

    private void buscar(AccessibilityNodeInfo n, String alvo, boolean querCampo, AccessibilityNodeInfo[] melhor,
                        int[] nota, int prof) {
        if (n == null || prof > 40 || !n.isVisibleToUser()) return;
        if (!querCampo || n.isEditable()) {
            String r = norm(rotulo(n));
            int pts = 0;
            if (!r.isEmpty()) {
                if (r.equals(alvo)) pts = 3;
                else if (r.startsWith(alvo)) pts = 2;
                else if (r.contains(alvo)) pts = 1;
            }
            if (pts > nota[0]) {
                nota[0] = pts;
                melhor[0] = n;
            }
        }
        for (int i = 0; i < n.getChildCount(); i++) buscar(n.getChild(i), alvo, querCampo, melhor, nota, prof + 1);
    }

    private AccessibilityNodeInfo primeiroCampo(AccessibilityNodeInfo n) {
        if (n == null) return null;
        if (n.isEditable() && n.isVisibleToUser() && !n.isPassword()) return n;
        for (int i = 0; i < n.getChildCount(); i++) {
            AccessibilityNodeInfo f = primeiroCampo(n.getChild(i));
            if (f != null) return f;
        }
        return null;
    }

    static String semVolta(String rotulo) {
        String r = norm(rotulo);
        for (String s : SEM_VOLTA) {
            if (r.equals(s) || r.startsWith(s + " ") || r.endsWith(" " + s) || r.contains(" " + s + " ")) return s;
        }
        return null;
    }

    // ------------------------------------------------------------ ações
    private JSONObject executar(JSONObject p) throws Exception {
        String acao = p.optString("acao");
        if ("global".equals(acao)) return global(p.optString("qual"));
        AccessibilityNodeInfo raiz = raizDoApp();
        if ("ler".equals(acao)) return ler(p.optInt("limite", 3500));
        if (raiz == null) return erro("não achei nenhum app aberto na tela");
        String pkg = raiz.getPackageName().toString();
        if (!permitido(this, pkg)) {
            return erro("O app " + nomeApp(pkg) + " está bloqueado para a Hope. Libere em Ajustes > Ver a tela.");
        }
        JSONObject res;
        switch (acao) {
            case "tocar": res = tocar(p, raiz); break;
            case "escrever": res = escrever(p, raiz); break;
            case "rolar": res = rolar(p, raiz); break;
            default: return erro("ação desconhecida: " + acao);
        }
        if (res.optBoolean("ok") && p.optBoolean("ver_depois", true)) {
            Thread.sleep(900);
            JSONObject depois = ler(2500);
            res.put("tela_depois", depois.optString("tela", depois.optString("erro")));
            res.put("app_depois", depois.optString("app"));
        }
        return res;
    }

    private JSONObject tocar(JSONObject p, AccessibilityNodeInfo raiz) throws Exception {
        AccessibilityNodeInfo n = achar(p, raiz, false);
        if (n == null) return erro("não achei \"" + p.optString("texto", "#" + p.optInt("numero")) + "\" na tela");
        String r = rotulo(n);
        String perigo = semVolta(r);
        if (perigo != null && !p.optBoolean("confirmado", false)) {
            return new JSONObject().put("ok", false).put("precisa_confirmar", true).put("botao", r)
                    .put("erro", "\"" + r + "\" não tem volta: pergunte ao usuário e só toque com confirmado=true "
                            + "depois que ele disser sim.");
        }
        AccessibilityNodeInfo alvo = n;
        while (alvo != null && !alvo.isClickable()) alvo = alvo.getParent();
        boolean ok;
        if (alvo != null) {
            ok = alvo.performAction(p.optBoolean("segurar", false)
                    ? AccessibilityNodeInfo.ACTION_LONG_CLICK : AccessibilityNodeInfo.ACTION_CLICK);
        } else {
            ok = tocarNaPosicao(n);
        }
        return new JSONObject().put("ok", ok).put("tocou", r.isEmpty() ? "(sem nome)" : r);
    }

    private boolean tocarNaPosicao(AccessibilityNodeInfo n) {
        Rect b = new Rect();
        n.getBoundsInScreen(b);
        if (b.isEmpty()) return false;
        android.graphics.Path caminho = new android.graphics.Path();
        caminho.moveTo(b.centerX(), b.centerY());
        android.accessibilityservice.GestureDescription g = new android.accessibilityservice.GestureDescription.Builder()
                .addStroke(new android.accessibilityservice.GestureDescription.StrokeDescription(caminho, 0, 60))
                .build();
        return dispatchGesture(g, null, null);
    }

    private JSONObject escrever(JSONObject p, AccessibilityNodeInfo raiz) throws Exception {
        AccessibilityNodeInfo n = achar(p, raiz, true);
        if (n == null) return erro("não achei um campo para escrever");
        if (n.isPassword()) return erro("é um campo de senha: a Hope não escreve senhas");
        String texto = p.optString("conteudo", "");
        if (p.optBoolean("somar", false) && n.getText() != null) texto = n.getText() + texto;
        n.performAction(AccessibilityNodeInfo.ACTION_FOCUS);
        Bundle b = new Bundle();
        b.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, texto);
        boolean ok = n.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, b);
        return new JSONObject().put("ok", ok).put("escreveu", texto);
    }

    private AccessibilityNodeInfo rolavel(AccessibilityNodeInfo n, int prof) {
        if (n == null || prof > 40) return null;
        if (n.isScrollable() && n.isVisibleToUser()) return n;
        for (int i = 0; i < n.getChildCount(); i++) {
            AccessibilityNodeInfo r = rolavel(n.getChild(i), prof + 1);
            if (r != null) return r;
        }
        return null;
    }

    private JSONObject rolar(JSONObject p, AccessibilityNodeInfo raiz) throws Exception {
        AccessibilityNodeInfo n = rolavel(raiz, 0);
        if (n == null) return erro("não tem nada para rolar nesta tela");
        boolean frente = !"cima".equals(p.optString("direcao", "baixo"));
        boolean ok = n.performAction(frente ? AccessibilityNodeInfo.ACTION_SCROLL_FORWARD
                : AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD);
        return new JSONObject().put("ok", ok);
    }

    private JSONObject global(String qual) throws Exception {
        int a;
        switch (qual) {
            case "voltar": a = GLOBAL_ACTION_BACK; break;
            case "inicio": a = GLOBAL_ACTION_HOME; break;
            case "recentes": a = GLOBAL_ACTION_RECENTS; break;
            case "notificacoes": a = GLOBAL_ACTION_NOTIFICATIONS; break;
            case "config_rapidas": a = GLOBAL_ACTION_QUICK_SETTINGS; break;
            case "print": a = GLOBAL_ACTION_TAKE_SCREENSHOT; break;
            case "bloquear": a = GLOBAL_ACTION_LOCK_SCREEN; break;
            default: return erro("não sei fazer: " + qual);
        }
        boolean ok = performGlobalAction(a);
        return new JSONObject().put("ok", ok).put("feito", qual);
    }

    /** Lista para a tela de Ajustes: "pacote|nome|permitido(1/0)|padrao_bloqueado(1/0)" por linha. */
    public static String appsParaAjustes(Context c) {
        PackageManager pm = c.getPackageManager();
        android.content.Intent i = new android.content.Intent(android.content.Intent.ACTION_MAIN)
                .addCategory(android.content.Intent.CATEGORY_LAUNCHER);
        Set<String> vistos = new HashSet<>();
        List<String> linhas = new ArrayList<>();
        for (android.content.pm.ResolveInfo ri : pm.queryIntentActivities(i, 0)) {
            String pkg = ri.activityInfo.packageName;
            if (!vistos.add(pkg) || pkg.equals(c.getPackageName())) continue;
            String nome = ri.loadLabel(pm).toString();
            linhas.add(pkg + "|" + nome + "|" + (permitido(c, pkg) ? 1 : 0) + "|" + (bloqueadoPorPadrao(pkg) ? 1 : 0));
        }
        java.util.Collections.sort(linhas, (x, y) -> x.split("\\|")[1].compareToIgnoreCase(y.split("\\|")[1]));
        return android.text.TextUtils.join("\n", linhas);
    }

    static JSONArray vazio() {
        return new JSONArray();
    }
}
