package br.pessoal.hope;

import android.content.Context;
import android.content.SharedPreferences;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.util.Log;

import com.k2fsa.sherpa.onnx.FeatureConfig;
import com.k2fsa.sherpa.onnx.KeywordSpotter;
import com.k2fsa.sherpa.onnx.KeywordSpotterConfig;
import com.k2fsa.sherpa.onnx.KeywordSpotterResult;
import com.k2fsa.sherpa.onnx.OnlineModelConfig;
import com.k2fsa.sherpa.onnx.OnlineStream;
import com.k2fsa.sherpa.onnx.OnlineTransducerModelConfig;
import com.k2fsa.sherpa.onnx.SpeakerEmbeddingExtractor;
import com.k2fsa.sherpa.onnx.SpeakerEmbeddingExtractorConfig;

import org.apache.commons.compress.archivers.tar.TarArchiveEntry;
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream;
import org.apache.commons.compress.compressors.bzip2.BZip2CompressorInputStream;
import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Novo "Ei Hope", 100% no celular e gratuito (sherpa-onnx, código aberto):
 *
 *  1. Detector de palavra-chave (zipformer 3.3M, GigaSpeech): procura só o som da frase de chamada,
 *     em vez de transcrever tudo em português (era isso que transformava "hope" em "roupa").
 *     A frase é a que você escolher; ela vira "peças de som" com o mesmo vocabulário do modelo.
 *  2. Cadastro com 3 frases completas (como o Voice Match do Google): o celular testa as gravações,
 *     escolhe os jeitos de pronunciar que batem com a sua voz e ajusta a sensibilidade de cada um.
 *  3. Impressão da voz (CAM++, 3D-Speaker): quando a frase é detectada, confere se é você falando.
 *
 * Nada sai do aparelho; os modelos são arquivos públicos baixados uma vez (sem conta, sem chave).
 */
public final class HopeOuvido {
    static final String URL_KWS = "https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/"
            + "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01.tar.bz2";
    static final String URL_FALANTE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
            + "speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx";
    static final String ENC = "encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx";
    static final String DEC = "decoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx";
    static final String JOI = "joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx";
    static final int SR = 16000;
    static final float[] LIMIARES = {0.6f, 0.5f, 0.4f, 0.32f, 0.25f, 0.2f, 0.15f, 0.1f, 0.06f, 0.03f};
    static final float LIMIAR_PADRAO = 0.2f;   // sem cadastro

    public interface Ouvinte {
        void chamou();
    }

    private static KeywordSpotter kws;
    private static SpeakerEmbeddingExtractor extrator;
    private static Map<String, Float> notas;
    private static volatile Thread escuta;
    private static volatile boolean escutando;
    private static volatile float nivel = 0f;
    private static volatile String progresso = "";

    private HopeOuvido() {
    }

    static File pastaKws(Context c) {
        return new File(c.getFilesDir(), "kws");
    }

    static File arqFalante(Context c) {
        return new File(c.getFilesDir(), "falante_campplus.onnx");
    }

    static File pastaVoz(Context c) {
        File f = new File(c.getFilesDir(), "voz");
        f.mkdirs();
        return f;
    }

    static SharedPreferences prefs(Context c) {
        return c.getApplicationContext().getSharedPreferences("hope_wake", Context.MODE_PRIVATE);
    }

    public static boolean modelosBaixados(Context c) {
        File k = pastaKws(c);
        return new File(k, ENC).exists() && new File(k, "bpe.model").exists() && arqFalante(c).exists();
    }

    /** Nível do microfone agora (0 a 1), para a barrinha da tela de cadastro. */
    public static float nivel() {
        return nivel;
    }

    public static String progresso() {
        return progresso;
    }

    // ------------------------------------------------------------ modelos
    /** Baixa (se preciso) e carrega os dois modelos. msg recebe o andamento para mostrar ao usuário. */
    public static synchronized void preparar(Context ctx, java.util.function.Consumer<String> msg) throws Exception {
        Context c = ctx.getApplicationContext();
        File k = pastaKws(c);
        if (!new File(k, ENC).exists() || !new File(k, "bpe.model").exists()) {
            msg.accept("baixando o detector de chamada (18 MB, só na 1ª vez)");
            File tmp = new File(c.getFilesDir(), "kws.tar.bz2");
            baixar(URL_KWS, tmp);
            msg.accept("instalando o detector");
            k.mkdirs();
            String base = k.getCanonicalPath() + File.separator;
            try (TarArchiveInputStream tar = new TarArchiveInputStream(new BZip2CompressorInputStream(
                    new BufferedInputStream(new FileInputStream(tmp), 1 << 16)))) {
                TarArchiveEntry e;
                byte[] buf = new byte[1 << 16];
                while ((e = tar.getNextTarEntry()) != null) {
                    String nome = new File(e.getName()).getName();
                    if (e.isDirectory() || !(nome.equals(ENC) || nome.equals(DEC) || nome.equals(JOI)
                            || nome.equals("tokens.txt") || nome.equals("bpe.model"))) continue;
                    File f = new File(k, nome);
                    if (!f.getCanonicalPath().startsWith(base)) continue;
                    try (OutputStream out = new FileOutputStream(f)) {
                        int n;
                        while ((n = tar.read(buf)) > 0) out.write(buf, 0, n);
                    }
                }
            }
            tmp.delete();
        }
        if (!arqFalante(c).exists()) {
            msg.accept("baixando o reconhecedor da sua voz (27 MB, só na 1ª vez)");
            baixar(URL_FALANTE, arqFalante(c));
        }
        if (kws == null) {
            msg.accept("carregando");
            OnlineTransducerModelConfig t = new OnlineTransducerModelConfig();
            t.setEncoder(new File(k, ENC).getAbsolutePath());
            t.setDecoder(new File(k, DEC).getAbsolutePath());
            t.setJoiner(new File(k, JOI).getAbsolutePath());
            OnlineModelConfig mc = new OnlineModelConfig();
            mc.setTransducer(t);
            mc.setTokens(new File(k, "tokens.txt").getAbsolutePath());
            mc.setNumThreads(1);
            mc.setProvider("cpu");
            KeywordSpotterConfig cfg = new KeywordSpotterConfig();
            FeatureConfig fc = new FeatureConfig();
            fc.setSampleRate(SR);
            fc.setFeatureDim(80);
            cfg.setFeatConfig(fc);
            cfg.setModelConfig(mc);
            cfg.setMaxActivePaths(4);
            // o detector exige um arquivo de palavras para ligar; as de verdade vão em cada escuta (createStream)
            File inicial = new File(k, "keywords.txt");
            if (!inicial.exists()) {
                try (OutputStream o = new FileOutputStream(inicial)) {
                    o.write("▁HE Y ▁HO PE @HEY_HOPE\n".getBytes(StandardCharsets.UTF_8));
                }
            }
            cfg.setKeywordsFile(inicial.getAbsolutePath());
            cfg.setKeywordsScore(1.5f);
            cfg.setKeywordsThreshold(LIMIAR_PADRAO);
            cfg.setNumTrailingBlanks(1);
            kws = new KeywordSpotter(null, cfg);
        }
        if (extrator == null) {
            SpeakerEmbeddingExtractorConfig sc = new SpeakerEmbeddingExtractorConfig(
                    arqFalante(c).getAbsolutePath(), 1, false, "cpu");
            extrator = new SpeakerEmbeddingExtractor(null, sc);
        }
        if (notas == null) notas = lerNotas(new File(k, "bpe.model"));
    }

    public static boolean pronto() {
        return kws != null && extrator != null && notas != null;
    }

    private static void baixar(String url, File destino) throws Exception {
        HttpURLConnection con = (HttpURLConnection) new URL(url).openConnection();
        con.setInstanceFollowRedirects(true);
        con.setConnectTimeout(20000);
        con.setReadTimeout(60000);
        if (con.getResponseCode() != 200) throw new java.io.IOException("download falhou (" + con.getResponseCode() + ")");
        File tmp = new File(destino.getPath() + ".part");
        try (InputStream in = con.getInputStream(); OutputStream out = new FileOutputStream(tmp)) {
            byte[] buf = new byte[1 << 16];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        }
        if (!tmp.renameTo(destino)) throw new java.io.IOException("não consegui salvar o download");
    }

    // ------------------------------------------------------------ frase -> peças de som (Unigram)
    private static int[] varint(byte[] b, int i) {
        int r = 0, s = 0;
        while (true) {
            int x = b[i++] & 0xFF;
            r |= (x & 0x7F) << s;
            s += 7;
            if (x < 0x80) return new int[]{r, i};
        }
    }

    private static int pular(byte[] b, int i, int tipo) {
        switch (tipo) {
            case 0: return varint(b, i)[1];
            case 1: return i + 8;
            case 5: return i + 4;
            case 2: { int[] v = varint(b, i); return v[1] + v[0]; }
            default: throw new IllegalStateException("protobuf: tipo " + tipo);
        }
    }

    /** Lê as peças e notas do bpe.model (protobuf do SentencePiece) sem biblioteca extra. */
    static Map<String, Float> lerNotas(File f) throws Exception {
        byte[] d = new byte[(int) f.length()];
        try (DataInputStream in = new DataInputStream(new FileInputStream(f))) {
            in.readFully(d);
        }
        Map<String, Float> m = new HashMap<>();
        int i = 0;
        while (i < d.length) {
            int[] k = varint(d, i);
            i = k[1];
            int campo = k[0] >>> 3, tipo = k[0] & 7;
            if (campo == 1 && tipo == 2) {
                int[] n = varint(d, i);
                int ini = n[1], fim = n[1] + n[0];
                i = fim;
                String peca = null;
                float nota = 0f;
                int tipoPeca = 1;
                int j = ini;
                while (j < fim) {
                    int[] kk = varint(d, j);
                    j = kk[1];
                    if (kk[0] == ((1 << 3) | 2)) {
                        int[] m2 = varint(d, j);
                        peca = new String(d, m2[1], m2[0], StandardCharsets.UTF_8);
                        j = m2[1] + m2[0];
                    } else if (kk[0] == ((2 << 3) | 5)) {
                        nota = ByteBuffer.wrap(d, j, 4).order(ByteOrder.LITTLE_ENDIAN).getFloat();
                        j += 4;
                    } else if (kk[0] == (3 << 3)) {
                        int[] t = varint(d, j);
                        tipoPeca = t[0];
                        j = t[1];
                    } else {
                        j = pular(d, j, kk[0] & 7);
                    }
                }
                if (peca != null && tipoPeca == 1) m.put(peca, nota);
            } else {
                i = pular(d, i, tipo);
            }
        }
        return m;
    }

    /** Divide cada palavra nas peças de maior nota (Viterbi do Unigram), igual ao SentencePiece. */
    static List<String> codificar(String texto) {
        List<String> saida = new ArrayList<>();
        for (String palavra : texto.toUpperCase(Locale.ROOT).trim().split("\\s+")) {
            if (palavra.isEmpty()) continue;
            String w = "▁" + palavra;
            int n = w.length();
            double[] melhor = new double[n + 1];
            int[] volta = new int[n + 1];
            java.util.Arrays.fill(melhor, Double.NEGATIVE_INFINITY);
            melhor[0] = 0;
            for (int fim = 1; fim <= n; fim++) {
                for (int ini = Math.max(0, fim - 16); ini < fim; ini++) {
                    Float nota = notas.get(w.substring(ini, fim));
                    if (nota != null && melhor[ini] > Double.NEGATIVE_INFINITY && melhor[ini] + nota > melhor[fim]) {
                        melhor[fim] = melhor[ini] + nota;
                        volta[fim] = ini;
                    }
                }
                if (melhor[fim] == Double.NEGATIVE_INFINITY) {
                    melhor[fim] = melhor[fim - 1] - 100;
                    volta[fim] = fim - 1;
                }
            }
            List<String> pecas = new ArrayList<>();
            for (int fim = n; fim > 0; fim = volta[fim]) pecas.add(0, w.substring(volta[fim], fim));
            saida.addAll(pecas);
        }
        return saida;
    }

    static String normalizar(String s) {
        String n = Normalizer.normalize(s == null ? "" : s, Normalizer.Form.NFD).replaceAll("\\p{M}", "");
        return n.toUpperCase(Locale.ROOT).replaceAll("[^A-Z ]", " ").replaceAll("\\s+", " ").trim();
    }

    static final Map<String, String[]> CHAMADAS = new HashMap<>();

    static {
        CHAMADAS.put("EI", new String[]{"EI", "HEY", "HI"});
        CHAMADAS.put("E", new String[]{"EI", "HEY"});
        CHAMADAS.put("OI", new String[]{"OI", "OY", "HI", "HOY"});
        CHAMADAS.put("HEY", new String[]{"HEY", "HI", "EI"});
        CHAMADAS.put("AI", new String[]{"AI", "HI", "EI"});
        CHAMADAS.put("OLA", new String[]{"OLA", "LA", "HOLA", "HELLO", "OLLA"});
    }

    /** Sons de chamada que o modelo (em inglês) costuma ouvir quando um brasileiro chama alguém. */
    static final String[] CHAMADAS_GERAIS = {"LA", "OH", "HEY", "HI"};

    /** Jeitos de um brasileiro pronunciar o nome, escritos como o modelo (em inglês) ouviria. */
    static List<String> jeitos(String nome) {
        List<String> out = new ArrayList<>();
        out.add(nome);
        if (nome.endsWith("E")) out.add(nome.substring(0, nome.length() - 1) + "I");        // HOPE -> HOPI
        if (nome.startsWith("H") && nome.length() > 2) {
            String sem = nome.substring(1);
            out.add(sem);                                                                       // OPE
            if (sem.endsWith("E")) out.add(sem.substring(0, sem.length() - 1) + "I");          // OPI
            out.add("R" + sem);                                                                 // ROPE
        }
        if (nome.startsWith("R") && nome.length() > 2) out.add("H" + nome.substring(1));       // R aspirado
        List<String> v = new ArrayList<>();
        for (String j : out) if (j.length() >= 2 && !v.contains(j)) v.add(j);
        return v;
    }

    /** Todas as variantes da frase de chamada que a calibragem vai testar. */
    public static List<String> variantes(String frase) {
        String[] p = normalizar(frase).split(" ");
        List<String> saida = new ArrayList<>();
        if (p.length == 0 || p[0].isEmpty()) return saida;
        boolean comChamada = p.length >= 2;
        List<String> chamadas = new ArrayList<>();
        if (comChamada) {
            for (String c : CHAMADAS.getOrDefault(p[0], new String[]{p[0]})) if (!chamadas.contains(c)) chamadas.add(c);
            for (String c : CHAMADAS_GERAIS) if (!chamadas.contains(c)) chamadas.add(c);
        } else {
            chamadas.add("");
        }
        int iniResto = comChamada ? 1 : 0;
        StringBuilder meio = new StringBuilder();
        for (int i = iniResto; i < p.length - 1; i++) meio.append(p[i]).append(' ');
        for (String c : chamadas) {
            for (String n : jeitos(p[p.length - 1])) {
                String v = ((c.isEmpty() ? "" : c + " ") + meio + n).trim();
                if (!saida.contains(v)) saida.add(v);
            }
        }
        return saida;
    }

    /** Só o nome (sem a chamada): plano B da calibragem, com exigência maior. */
    static List<String> soNome(String frase) {
        String[] p = normalizar(frase).split(" ");
        return p.length >= 2 ? jeitos(p[p.length - 1]) : new ArrayList<>();
    }

    static String linhaKw(String variante, float limiar) {
        return android.text.TextUtils.join(" ", codificar(variante))
                + String.format(Locale.ROOT, " :1.5 #%.3f @%s", limiar, variante.replace(' ', '_'));
    }

    // ------------------------------------------------------------ calibragem salva
    static File arqCalibragem(Context c) {
        return new File(pastaVoz(c), "calibragem.json");
    }

    static JSONObject calibragem(Context c) {
        try {
            File f = arqCalibragem(c);
            if (!f.exists()) return null;
            byte[] b = new byte[(int) f.length()];
            try (DataInputStream in = new DataInputStream(new FileInputStream(f))) {
                in.readFully(b);
            }
            return new JSONObject(new String(b, StandardCharsets.UTF_8));
        } catch (Throwable e) {
            return null;
        }
    }

    /** Fator da sensibilidade escolhida em Ajustes: <1 dispara mais fácil, >1 exige mais. */
    static float fator(Context c) {
        return prefs(c).getFloat("kws_fator", 1f);
    }

    /** Linhas de palavras-chave para o detector: da calibragem (se for a mesma frase) ou padrão. */
    static String keywords(Context c) {
        String frase = prefs(c).getString("frase", "ei hope");
        float f = fator(c);
        List<String> linhas = new ArrayList<>();
        JSONObject cal = calibragem(c);
        if (cal != null && normalizar(frase).equals(cal.optString("frase"))) {
            JSONObject vs = cal.optJSONObject("variantes");
            if (vs != null) {
                for (Iterator<String> it = vs.keys(); it.hasNext(); ) {
                    String v = it.next();
                    linhas.add(linhaKw(v, clamp((float) vs.optDouble(v, LIMIAR_PADRAO) * f, 0.04f, 0.8f)));
                }
            }
        }
        if (linhas.isEmpty()) {
            for (String v : variantes(frase)) linhas.add(linhaKw(v, clamp(LIMIAR_PADRAO * f, 0.04f, 0.8f)));
        }
        return android.text.TextUtils.join("/", linhas);
    }

    static float clamp(float v, float a, float b) {
        return Math.max(a, Math.min(b, v));
    }

    // ------------------------------------------------------------ impressão da voz
    static float[] embedding(float[] audio, int de, int ate) {
        OnlineStream s = extrator.createStream();
        float[] trecho = java.util.Arrays.copyOfRange(audio, Math.max(0, de), Math.min(audio.length, ate));
        s.acceptWaveform(trecho, SR);
        s.inputFinished();
        float[] e = extrator.compute(s);
        s.release();
        return normaliza(e);
    }

    static float[] normaliza(float[] e) {
        double n = 0;
        for (float x : e) n += x * x;
        n = Math.sqrt(n);
        if (n > 0) for (int i = 0; i < e.length; i++) e[i] /= n;
        return e;
    }

    static float cos(float[] a, float[] b) {
        double s = 0;
        for (int i = 0; i < Math.min(a.length, b.length); i++) s += a[i] * b[i];
        return (float) s;
    }

    static void salvarVetor(File f, float[] v) throws Exception {
        try (DataOutputStream o = new DataOutputStream(new FileOutputStream(f))) {
            o.writeInt(v.length);
            for (float x : v) o.writeFloat(x);
        }
    }

    static float[] lerVetor(File f) {
        if (!f.exists()) return null;
        try (DataInputStream in = new DataInputStream(new FileInputStream(f))) {
            float[] v = new float[in.readInt()];
            for (int i = 0; i < v.length; i++) v[i] = in.readFloat();
            return v;
        } catch (Throwable e) {
            return null;
        }
    }

    /** Limiar de semelhança da voz: o calibrado ajustado pelo nível escolhido (0 = não confere). */
    static float limiarVoz(Context c) {
        String nivelVoz = prefs(c).getString("voz_conferir", "normal");
        if ("desligado".equals(nivelVoz)) return 0f;
        JSONObject cal = calibragem(c);
        float base = cal == null ? 0.45f : (float) cal.optDouble("limiar_voz", 0.45);
        if ("rigido".equals(nivelVoz)) base += 0.1f;
        if ("leve".equals(nivelVoz)) base -= 0.1f;
        return clamp(base, 0.15f, 0.8f);
    }

    // ------------------------------------------------------------ escuta ao vivo
    /** Começa a escutar (thread própria). Devolve false se o microfone não abriu. */
    public static synchronized boolean iniciar(Context ctx, Ouvinte ouvinte) {
        if (escutando) return true;
        if (!pronto()) return false;
        final Context c = ctx.getApplicationContext();
        final String linhas = keywords(c);
        final float[] impressao = lerVetor(new File(pastaVoz(c), "impressao.bin"));
        final float limVoz = limiarVoz(c);
        final AudioRecord rec;
        try {
            int min = AudioRecord.getMinBufferSize(SR, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            rec = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, SR, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, Math.max(min, SR * 2));
            if (rec.getState() != AudioRecord.STATE_INITIALIZED) {
                rec.release();
                return false;
            }
            rec.startRecording();
        } catch (Throwable e) {
            return false;
        }
        escutando = true;
        Log.i("HopeOuvido", "escutando: " + linhas + " | voz >= " + limVoz);
        escuta = new Thread(() -> {
            OnlineStream st = kws.createStream(linhas);
            short[] buf = new short[SR / 10];
            float[] anel = new float[SR * 3];
            int pos = 0;
            long ultima = 0;
            try {
                while (escutando) {
                    int n = rec.read(buf, 0, buf.length);
                    if (n <= 0) continue;
                    float[] f = new float[n];
                    double soma = 0;
                    for (int i = 0; i < n; i++) {
                        f[i] = buf[i] / 32768f;
                        soma += f[i] * f[i];
                        anel[pos] = f[i];
                        pos = (pos + 1) % anel.length;
                    }
                    nivel = (float) Math.min(1, Math.sqrt(soma / n) * 8);
                    st.acceptWaveform(f, SR);
                    while (kws.isReady(st)) {
                        kws.decode(st);
                        KeywordSpotterResult r = kws.getResult(st);
                        if (r.getKeyword() == null || r.getKeyword().isEmpty()) continue;
                        kws.reset(st);
                        long agora = System.currentTimeMillis();
                        if (agora - ultima < 3000) continue;
                        // confere a voz nos últimos 2 s (onde está a frase de chamada)
                        String info = "ouvi \"" + r.getKeyword().replace('_', ' ').toLowerCase(Locale.ROOT) + "\"";
                        boolean aceita = true;
                        if (impressao != null && limVoz > 0) {
                            float[] ult = new float[SR * 2];
                            for (int i = 0; i < ult.length; i++) {
                                ult[i] = anel[(pos - ult.length + i + anel.length * 2) % anel.length];
                            }
                            float sim = cos(embedding(ult, 0, ult.length), impressao);
                            aceita = sim >= limVoz;
                            info += String.format(Locale.ROOT, ", voz %.2f (precisa %.2f)", sim, limVoz);
                        }
                        info += aceita ? ": abri" : ": voz de outra pessoa, ignorei";
                        Log.i("HopeOuvido", info);
                        prefs(c).edit().putString("ouvido", info).apply();
                        if (aceita) {
                            ultima = agora;
                            ouvinte.chamou();
                        }
                    }
                }
            } catch (Throwable e) {
                Log.w("HopeOuvido", "escuta parou: " + e);
            } finally {
                try {
                    rec.stop();
                } catch (Throwable ignored) {
                }
                rec.release();
                st.release();
                nivel = 0f;
                escutando = false;
            }
        }, "HopeOuvido");
        escuta.start();
        return true;
    }

    /** Para de escutar e solta o microfone (espera a thread terminar). */
    public static void parar() {
        escutando = false;
        Thread t = escuta;
        if (t != null && t != Thread.currentThread()) {
            try {
                t.join(1500);
            } catch (InterruptedException ignored) {
            }
        }
        escuta = null;
    }

    public static boolean escutando() {
        return escutando;
    }

    // ------------------------------------------------------------ cadastro (3 frases)
    static File arqGravacao(Context c, int n) {
        return new File(pastaVoz(c), "frase" + n + ".pcm");
    }

    /**
     * Grava a frase n (1 a 3): começa a contar quando você fala e para depois de ~1,2 s de silêncio
     * (no máximo 8 s). Devolve "ok|segundos" ou "erro|mensagem". Bloqueia: chame fora da thread da tela.
     */
    public static String gravar(Context ctx, int n) {
        Context c = ctx.getApplicationContext();
        AudioRecord rec = null;
        try {
            int min = AudioRecord.getMinBufferSize(SR, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            rec = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, SR, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, Math.max(min, SR * 2));
            if (rec.getState() != AudioRecord.STATE_INITIALIZED) return "erro|o microfone está ocupado";
            rec.startRecording();
            short[] buf = new short[SR / 20];  // 50 ms
            float[] todo = new float[SR * 8];
            int total = 0, silencio = 0, ruido = 0;
            double base = 0.004;
            boolean falou = false;
            long t0 = System.currentTimeMillis();
            while (total + buf.length < todo.length) {
                int lidos = rec.read(buf, 0, buf.length);
                if (lidos <= 0) continue;
                double soma = 0;
                for (int i = 0; i < lidos; i++) {
                    float v = buf[i] / 32768f;
                    todo[total + i] = v;
                    soma += v * v;
                }
                total += lidos;
                double rms = Math.sqrt(soma / lidos);
                nivel = (float) Math.min(1, rms * 8);
                if (!falou && System.currentTimeMillis() - t0 < 400) {
                    base = Math.max(base, rms);  // primeiros 0,4 s: mede o barulho do ambiente
                    continue;
                }
                boolean voz = rms > Math.max(0.012, base * 3);
                if (voz) {
                    falou = true;
                    silencio = 0;
                    ruido++;
                } else if (falou) {
                    silencio++;
                }
                if (falou && silencio >= 24 && ruido >= 10) break;              // 1,2 s quieto depois de falar
                if (!falou && System.currentTimeMillis() - t0 > 6000) break;    // não falou nada
            }
            nivel = 0f;
            if (!falou || ruido < 10) return "erro|não ouvi a frase. Fale mais perto do celular.";
            try (DataOutputStream o = new DataOutputStream(new FileOutputStream(arqGravacao(c, n)))) {
                o.writeInt(total);
                for (int i = 0; i < total; i++) o.writeFloat(todo[i]);
            }
            return String.format(Locale.ROOT, "ok|%.1f", total / (float) SR);
        } catch (Throwable e) {
            return "erro|" + e.getMessage();
        } finally {
            nivel = 0f;
            if (rec != null) {
                try {
                    rec.stop();
                } catch (Throwable ignored) {
                }
                rec.release();
            }
        }
    }

    static float[] lerGravacao(Context c, int n) throws Exception {
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(new FileInputStream(arqGravacao(c, n))))) {
            float[] a = new float[in.readInt()];
            for (int i = 0; i < a.length; i++) a[i] = in.readFloat();
            return a;
        }
    }

    /** Roda o detector numa gravação; devolve a amostra em que detectou (ou -1). */
    static int detectar(float[] audio, String linhas) {
        OnlineStream st = kws.createStream(linhas);
        try {
            int passo = SR / 10;
            for (int i = 0; i < audio.length + SR; i += passo) {
                float[] f = i < audio.length
                        ? java.util.Arrays.copyOfRange(audio, i, Math.min(audio.length, i + passo))
                        : new float[passo];  // 1 s de silêncio no fim
                st.acceptWaveform(f, SR);
                while (kws.isReady(st)) {
                    kws.decode(st);
                    KeywordSpotterResult r = kws.getResult(st);
                    if (r.getKeyword() != null && !r.getKeyword().isEmpty()) return Math.min(audio.length, i + f.length);
                }
            }
            return -1;
        } finally {
            st.release();
        }
    }

    /** Quanto a variante "bate" na gravação: o limiar mais exigente em que ainda detecta (0 = não detecta). */
    static float quantoBate(float[] audio, String variante) {
        if (detectar(audio, linhaKw(variante, LIMIARES[LIMIARES.length - 1])) < 0) return 0f;
        int lo = 0, hi = LIMIARES.length - 1;   // LIMIARES[hi] detecta; procura o maior que ainda detecta
        while (lo < hi) {
            int mid = (lo + hi) / 2;
            if (detectar(audio, linhaKw(variante, LIMIARES[mid])) >= 0) hi = mid;
            else lo = mid + 1;
        }
        return LIMIARES[hi];
    }

    /**
     * Calibra com as 3 gravações: escolhe os jeitos de pronunciar que batem com a sua voz, a
     * sensibilidade de cada um e o limiar da impressão da voz. Devolve um resumo para mostrar.
     */
    public static synchronized String calibrar(Context ctx, String frase) {
        Context c = ctx.getApplicationContext();
        try {
            progresso = "preparando";
            preparar(c, m -> progresso = m);
            int total = quantasGravacoes(c);
            if (total < 3) return "erro|Grave pelo menos 3 frases.";
            float[][] g = new float[total][];
            for (int i = 0; i < total; i++) g[i] = lerGravacao(c, i + 1);
            int minimo = (int) Math.ceil(total * 0.6);   // a variante tem que achar a chamada em 60% das frases
            List<String> vs = variantes(frase);
            Map<String, float[]> notasV = new LinkedHashMap<>();
            int feitos = 0;
            for (String v : vs) {
                float[] m = new float[total];
                boolean alguma = false;
                for (int i = 0; i < Math.min(3, total); i++) {
                    m[i] = quantoBate(g[i], v);
                    alguma |= m[i] > 0;
                }
                if (alguma) for (int i = 3; i < total; i++) m[i] = quantoBate(g[i], v);
                notasV.put(v, m);
                progresso = "testando os jeitos de falar (" + (++feitos) + " de " + vs.size() + ")";
                Log.i("HopeOuvido", "calibragem " + v + ": " + java.util.Arrays.toString(m));
            }
            // fica com as variantes que acharam a chamada em pelo menos 2 das 3 frases
            JSONObject escolhidas = new JSONObject();
            List<Map.Entry<String, float[]>> ordem = new ArrayList<>(notasV.entrySet());
            ordem.sort((a, b) -> Float.compare(soma(b.getValue()), soma(a.getValue())));
            int acertos = 0;
            for (Map.Entry<String, float[]> e : ordem) {
                float[] m = e.getValue();
                int det = 0;
                float menor = 1f;
                for (float x : m) {
                    if (x > 0) {
                        det++;
                        menor = Math.min(menor, x);
                    }
                }
                if (det >= minimo && escolhidas.length() < 4) {
                    escolhidas.put(e.getKey(), Math.max(0.08f, percentil(m, 0.2f) * 0.85f));
                    acertos = Math.max(acertos, det);
                }
            }
            String qualidade = "boa";
            if (escolhidas.length() == 0 && !soNome(frase).isEmpty()) {
                // a chamada ("olá", "ei"...) não bateu: tenta só o nome, exigindo mais para não disparar à toa
                List<String> nomes = soNome(frase);
                int f2 = 0;
                Map<String, float[]> notasN = new LinkedHashMap<>();
                for (String v : nomes) {
                    float[] m = new float[total];
                    for (int i = 0; i < total; i++) m[i] = quantoBate(g[i], v);
                    notasN.put(v, m);
                    progresso = "testando só o nome (" + (++f2) + " de " + nomes.size() + ")";
                    Log.i("HopeOuvido", "calibragem (só nome) " + v + ": " + java.util.Arrays.toString(m));
                }
                List<Map.Entry<String, float[]>> ordemN = new ArrayList<>(notasN.entrySet());
                ordemN.sort((a, b) -> Float.compare(soma(b.getValue()), soma(a.getValue())));
                for (Map.Entry<String, float[]> e : ordemN) {
                    int det = 0;
                    float menor = 1f;
                    for (float x : e.getValue()) {
                        if (x > 0) {
                            det++;
                            menor = Math.min(menor, x);
                        }
                    }
                    if (det >= minimo && escolhidas.length() < 2 && menor >= 0.2f) {
                        escolhidas.put(e.getKey(), Math.max(0.25f, percentil(e.getValue(), 0.2f) * 0.85f));
                        acertos = Math.max(acertos, det);
                    }
                }
                if (escolhidas.length() > 0) qualidade = "boa";
            }
            if (escolhidas.length() == 0) {
                Map.Entry<String, float[]> melhor = ordem.get(0);
                float maior = 0f;
                int det = 0;
                for (float x : melhor.getValue()) {
                    maior = Math.max(maior, x);
                    if (x > 0) det++;
                }
                if (det == 0) {
                    return "erro|Não achei a chamada \"" + frase + "\" em nenhuma das 3 frases. Grave de novo "
                            + "falando a chamada bem no começo, ou escolha outra frase.";
                }
                escolhidas.put(melhor.getKey(), Math.max(0.05f, maior * 0.7f));
                acertos = det;
                qualidade = "fraca";
            }
            // impressão da voz: média das 3 frases inteiras; limiar a partir de trechos de 2 s
            progresso = "aprendendo o som da sua voz";
            float[] media = null;
            float[][] es = new float[total][];
            for (int i = 0; i < total; i++) {
                es[i] = embedding(g[i], 0, g[i].length);
                if (media == null) media = new float[es[i].length];
                for (int j = 0; j < media.length; j++) media[j] += es[i][j];
            }
            normaliza(media);
            float[] sims = new float[total];
            String uma = linhasDe(escolhidas);
            for (int i = 0; i < total; i++) {
                int fim = detectar(g[i], uma);
                if (fim < 0) fim = Math.min(g[i].length, SR * 2);
                float s = cos(embedding(g[i], fim - SR * 2, fim), media);
                sims[i] = s;
            }
            // com muitas frases, ignora a pior (pode ter sido barulho): usa o 10º percentil
            float limVoz = clamp(percentilTodos(sims, total >= 6 ? 0.1f : 0f) - 0.15f, 0.25f, 0.6f);
            salvarVetor(new File(pastaVoz(c), "impressao.bin"), media);
            JSONObject cal = new JSONObject().put("frase", normalizar(frase)).put("variantes", escolhidas)
                    .put("limiar_voz", limVoz).put("qualidade", qualidade).put("acertos", acertos).put("total", total)
                    .put("quando", System.currentTimeMillis());
            try (OutputStream o = new FileOutputStream(arqCalibragem(c))) {
                o.write(cal.toString().getBytes(StandardCharsets.UTF_8));
            }
            Log.i("HopeOuvido", "calibragem salva: " + cal);
            progresso = "";
            StringBuilder jeitos = new StringBuilder();
            for (Iterator<String> it = escolhidas.keys(); it.hasNext(); ) {
                if (jeitos.length() > 0) jeitos.append(", ");
                jeitos.append('"').append(it.next().toLowerCase(Locale.ROOT)).append('"');
            }
            return "ok|" + qualidade + "|" + acertos + "|" + jeitos + "|" + total;
        } catch (Throwable e) {
            progresso = "";
            Log.w("HopeOuvido", "calibragem falhou", e);
            return "erro|" + (e.getMessage() == null ? e.toString() : e.getMessage());
        }
    }

    /** Quantas gravações seguidas existem (frase1, frase2...). */
    static int quantasGravacoes(Context c) {
        int n = 0;
        while (n < 12 && arqGravacao(c, n + 1).exists()) n++;
        return n;
    }

    /** Começa um cadastro novo: apaga as gravações antigas (a calibragem antiga continua até a nova ficar pronta). */
    public static void novoCadastro(Context c) {
        for (int i = 1; i <= 12; i++) arqGravacao(c, i).delete();
    }

    /** Percentil p dos valores > 0 (as frases em que a chamada foi achada). */
    static float percentil(float[] m, float p) {
        List<Float> l = new ArrayList<>();
        for (float x : m) if (x > 0) l.add(x);
        if (l.isEmpty()) return 0f;
        java.util.Collections.sort(l);
        return l.get(Math.min(l.size() - 1, (int) Math.floor(p * l.size())));
    }

    static float percentilTodos(float[] m, float p) {
        float[] c = m.clone();
        java.util.Arrays.sort(c);
        return c[Math.min(c.length - 1, (int) Math.floor(p * c.length))];
    }

    private static float soma(float[] m) {
        float s = 0;
        for (float x : m) s += x;
        return s;
    }

    private static String linhasDe(JSONObject vs) {
        List<String> l = new ArrayList<>();
        for (Iterator<String> it = vs.keys(); it.hasNext(); ) {
            String v = it.next();
            l.add(linhaKw(v, (float) vs.optDouble(v, LIMIAR_PADRAO)));
        }
        return android.text.TextUtils.join("/", l);
    }

    /** Resumo para Ajustes: "frase|qualidade|acertos|jeitos|limiar_voz" ou "" sem cadastro. */
    public static String resumoCadastro(Context c) {
        JSONObject cal = calibragem(c);
        if (cal == null) return "";
        StringBuilder j = new StringBuilder();
        JSONObject vs = cal.optJSONObject("variantes");
        if (vs != null) {
            for (Iterator<String> it = vs.keys(); it.hasNext(); ) {
                if (j.length() > 0) j.append(", ");
                j.append(it.next().toLowerCase(Locale.ROOT));
            }
        }
        return cal.optString("frase").toLowerCase(Locale.ROOT) + "|" + cal.optString("qualidade") + "|"
                + cal.optInt("acertos") + "|" + j + "|" + String.format(Locale.ROOT, "%.2f", cal.optDouble("limiar_voz"))
                + "|" + cal.optInt("total", 3);
    }

    /** Apaga o cadastro (gravações, impressão e calibragem). */
    public static void apagarCadastro(Context c) {
        File[] fs = pastaVoz(c).listFiles();
        if (fs != null) for (File f : fs) f.delete();
    }

    /** Sensibilidade do detector: "menos" (exige mais), "normal", "mais" (dispara mais fácil). */
    public static void sensibilidade(Context c, String qual) {
        float f = "menos".equals(qual) ? 1.4f : ("mais".equals(qual) ? 0.7f : 1f);
        prefs(c).edit().putFloat("kws_fator", f).putString("kws_sens", qual).apply();
    }

    public static void conferirVoz(Context c, String nivel) {
        prefs(c).edit().putString("voz_conferir", nivel).apply();
    }
}
