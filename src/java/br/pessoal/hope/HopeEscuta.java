package br.pessoal.hope;

import android.content.Context;
import android.content.SharedPreferences;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import com.k2fsa.sherpa.onnx.FeatureConfig;
import com.k2fsa.sherpa.onnx.OfflineModelConfig;
import com.k2fsa.sherpa.onnx.OfflineRecognizer;
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig;
import com.k2fsa.sherpa.onnx.OfflineStream;
import com.k2fsa.sherpa.onnx.OfflineWhisperModelConfig;
import com.k2fsa.sherpa.onnx.SileroVadModelConfig;
import com.k2fsa.sherpa.onnx.Vad;
import com.k2fsa.sherpa.onnx.VadModelConfig;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Arrays;

/**
 * Escuta própria da Hope (no lugar do reconhecedor do Google, que corta a fala em ~1 s):
 *   - grava o microfone direto;
 *   - o Silero VAD percebe quando você está falando;
 *   - só encerra depois de 4 s de silêncio de verdade (configurável);
 *   - transcreve tudo de uma vez com o Whisper (no celular, grátis, bom em português), e enquanto você fala
 *     mostra um texto parcial a cada ~2,5 s.
 * Emite os mesmos eventos do HopeVoz: pronto, comecou, nivel, parcial, fim_voz, final, erro.
 */
public final class HopeEscuta {
    static final String HF = "https://huggingface.co/csukuangfj/";
    static final String URL_VAD = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx";
    static final int SR = 16000;

    private static OfflineRecognizer rec;
    private static String carregado = "";
    private static volatile boolean ouvindo = false;
    private static volatile Thread linha;
    private static volatile String estado = "";   // "" | baixando | carregando | erro
    private static volatile String detalhe = "";
    private static volatile int progresso = 0;
    private static final Handler main = new Handler(Looper.getMainLooper());
    private static final Runnable soltar = HopeEscuta::soltar;

    private HopeEscuta() {
    }

    static SharedPreferences prefs(Context c) {
        return c.getApplicationContext().getSharedPreferences("hope_escuta", Context.MODE_PRIVATE);
    }

    /** Modelo escolhido: "small" (375 MB, rápido) ou "turbo" (1 GB, melhor e mais lento). */
    public static String modelo(Context c) {
        return prefs(c).getString("modelo", "small");
    }

    public static void escolher(Context c, String modelo, boolean ligado, int silencioMs) {
        prefs(c).edit().putString("modelo", modelo).putBoolean("ligado", ligado).putInt("silencio_ms", silencioMs).apply();
    }

    public static boolean ligado(Context c) {
        return prefs(c).getBoolean("ligado", false);  // padrão: Google em sessão segmentada
    }

    static int silencioMs(Context c) {
        return prefs(c).getInt("silencio_ms", 4000);
    }

    static File pasta(Context c, String m) {
        return new File(new File(c.getFilesDir(), "escuta"), "whisper-" + m);
    }

    static File vad(Context c) {
        return new File(new File(c.getFilesDir(), "escuta"), "silero_vad.onnx");
    }

    static String[] arquivos(String m) {
        return new String[]{m + "-encoder.int8.onnx", m + "-decoder.int8.onnx", m + "-tokens.txt"};
    }

    public static boolean instalado(Context c) {
        String m = modelo(c);
        for (String a : arquivos(m)) if (!new File(pasta(c, m), a).exists()) return false;
        return vad(c).exists();
    }

    /** Pode usar a escuta própria agora (ligada e baixada)? */
    public static boolean disponivel(Context c) {
        return ligado(c) && instalado(c);
    }

    /** "estado|progresso|detalhe"; estado: ausente | baixando | instalado | carregado | erro */
    public static String estado(Context c) {
        String e = estado;
        if (e.isEmpty()) e = rec != null ? "carregado" : (instalado(c) ? "instalado" : "ausente");
        return e + "|" + progresso + "|" + detalhe;
    }

    /** Baixa o modelo escolhido + o detector de fala (em segundo plano). */
    public static synchronized void baixar(Context ctx) {
        if ("baixando".equals(estado) || instalado(ctx)) return;
        final Context c = ctx.getApplicationContext();
        estado = "baixando";
        detalhe = "";
        progresso = 0;
        new Thread(() -> {
            try {
                String m = modelo(c);
                File p = pasta(c, m);
                p.mkdirs();
                if (!vad(c).exists()) baixarArquivo(URL_VAD, vad(c), 0, 1);
                String[] as = arquivos(m);
                for (int i = 0; i < as.length; i++) {
                    File f = new File(p, as[i]);
                    if (!f.exists()) {
                        baixarArquivo(HF + "sherpa-onnx-whisper-" + m + "/resolve/main/" + as[i], f, i, as.length);
                    }
                }
                estado = "";
                progresso = 100;
            } catch (Throwable e) {
                estado = "erro";
                detalhe = e.getMessage() == null ? e.toString() : e.getMessage();
            }
        }).start();
    }

    private static void baixarArquivo(String url, File destino, int i, int total) throws Exception {
        File tmp = new File(destino.getPath() + ".part");
        for (int tentativa = 0; tentativa < 4; tentativa++) {
            try {
                long ja = tmp.exists() ? tmp.length() : 0;
                HttpURLConnection con = (HttpURLConnection) new URL(url).openConnection();
                con.setInstanceFollowRedirects(true);
                con.setConnectTimeout(20000);
                con.setReadTimeout(60000);
                if (ja > 0) con.setRequestProperty("Range", "bytes=" + ja + "-");
                int cod = con.getResponseCode();
                if (cod != 200 && cod != 206) throw new java.io.IOException("download falhou (" + cod + ")");
                boolean continuar = cod == 206;
                long tamanho = con.getContentLengthLong() + (continuar ? ja : 0);
                long lido = continuar ? ja : 0;
                try (InputStream in = con.getInputStream(); OutputStream out = new FileOutputStream(tmp, continuar)) {
                    byte[] buf = new byte[1 << 16];
                    int n;
                    while ((n = in.read(buf)) > 0) {
                        out.write(buf, 0, n);
                        lido += n;
                        if (tamanho > 0) progresso = (int) ((i + lido / (double) tamanho) * 100 / total);
                    }
                }
                if (!tmp.renameTo(destino)) throw new java.io.IOException("não consegui salvar " + destino.getName());
                return;
            } catch (java.io.IOException e) {
                if (tentativa == 3) throw e;
                Thread.sleep(3000);
            }
        }
    }

    public static synchronized void apagar(Context c) {
        soltar();
        File d = new File(c.getFilesDir(), "escuta");
        apagarPasta(d);
        estado = "";
        progresso = 0;
    }

    private static void apagarPasta(File f) {
        File[] fs = f.listFiles();
        if (fs != null) for (File x : fs) apagarPasta(x);
        f.delete();
    }

    private static synchronized OfflineRecognizer reconhecedor(Context c) {
        String m = modelo(c);
        if (rec != null && m.equals(carregado)) return rec;
        soltar();
        long a = System.currentTimeMillis();
        File p = pasta(c, m);
        String[] as = arquivos(m);
        OfflineWhisperModelConfig w = new OfflineWhisperModelConfig();
        w.setEncoder(new File(p, as[0]).getAbsolutePath());
        w.setDecoder(new File(p, as[1]).getAbsolutePath());
        w.setLanguage("pt");
        w.setTask("transcribe");
        OfflineModelConfig mc = new OfflineModelConfig();
        mc.setWhisper(w);
        mc.setTokens(new File(p, as[2]).getAbsolutePath());
        mc.setNumThreads(Math.max(2, Math.min(4, Runtime.getRuntime().availableProcessors() / 2)));
        mc.setProvider("cpu");
        mc.setModelType("whisper");
        FeatureConfig fc = new FeatureConfig();
        fc.setSampleRate(SR);
        fc.setFeatureDim(80);
        OfflineRecognizerConfig cfg = new OfflineRecognizerConfig();
        cfg.setFeatConfig(fc);
        cfg.setModelConfig(mc);
        cfg.setDecodingMethod("greedy_search");
        rec = new OfflineRecognizer(null, cfg);
        carregado = m;
        Log.i("HopeEscuta", "Whisper " + m + " carregado em " + (System.currentTimeMillis() - a) + " ms");
        return rec;
    }

    private static synchronized void soltar() {
        if (rec != null) {
            try {
                rec.release();
            } catch (Throwable ignored) {
            }
            rec = null;
            carregado = "";
        }
    }

    /** Prepara o reconhecedor antes de precisar (o 1º carregamento leva uns segundos). */
    public static void preaquecer(Context ctx) {
        final Context c = ctx.getApplicationContext();
        if (!disponivel(c)) return;
        new Thread(() -> {
            try {
                reconhecedor(c);
            } catch (Throwable e) {
                Log.w("HopeEscuta", "não carreguei o Whisper: " + e);
            }
        }).start();
    }

    static String transcrever(Context c, float[] audio, int n) {
        OfflineRecognizer r = reconhecedor(c);
        OfflineStream s = r.createStream();
        s.acceptWaveform(Arrays.copyOf(audio, n), SR);
        r.decode(s);
        String t = r.getResult(s).getText();
        s.release();
        return limpar(t);
    }

    /** O Whisper às vezes "inventa" em silêncio ou ruído: descarta essas frases típicas. */
    static String limpar(String t) {
        if (t == null) return "";
        t = t.trim();
        String b = t.toLowerCase(java.util.Locale.ROOT).replaceAll("[^a-zà-ú ]", "").trim();
        if (b.isEmpty() || b.matches("(legendas?|obrigad[oa]|tchau|inscrevase|amaraorg|transcri).*") && b.length() < 40) {
            return "";
        }
        return t;
    }

    public static boolean ouvindo() {
        return ouvindo;
    }

    /** Começa a ouvir; termina sozinho após o silêncio configurado. */
    public static void ouvir(Context ctx, HopeVoz.Ouvinte o) {
        parar();
        final Context c = ctx.getApplicationContext();
        main.removeCallbacks(soltar);
        ouvindo = true;
        linha = new Thread(() -> rodar(c, o), "HopeEscuta");
        linha.start();
    }

    public static void parar() {
        ouvindo = false;
        Thread t = linha;
        if (t != null && t != Thread.currentThread()) {
            try {
                t.join(1500);
            } catch (InterruptedException ignored) {
            }
        }
        linha = null;
    }

    private static void rodar(Context c, HopeVoz.Ouvinte o) {
        AudioRecord mic = null;
        Vad vad = null;
        try {
            SileroVadModelConfig sv = new SileroVadModelConfig();
            sv.setModel(vad(c).getAbsolutePath());
            sv.setThreshold(0.5f);
            sv.setMinSilenceDuration(0.4f);
            sv.setMinSpeechDuration(0.15f);
            sv.setWindowSize(512);
            sv.setMaxSpeechDuration(30f);
            VadModelConfig vc = new VadModelConfig();
            vc.setSileroVadModelConfig(sv);
            vc.setSampleRate(SR);
            vc.setNumThreads(1);
            vc.setProvider("cpu");
            vad = new Vad(null, vc);
            int min = AudioRecord.getMinBufferSize(SR, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            mic = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, SR, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, Math.max(min, SR * 2));
            if (mic.getState() != AudioRecord.STATE_INITIALIZED) {
                o.evento("erro", "8");
                return;
            }
            mic.startRecording();
            o.evento("pronto", "");
            final int silencio = silencioMs(c);
            final int semFalaMax = 8000;          // sem falar nada em 8 s: desiste
            float[] tudo = new float[SR * 120];   // até 2 min de fala
            int n = 0;
            short[] buf = new short[512];
            float[] janela = new float[512];
            boolean falou = false;
            long inicio = System.currentTimeMillis(), ultimaVoz = 0, ultimoParcial = 0;
            final String[] parcial = {""};
            final boolean[] transcrevendo = {false};
            while (ouvindo) {
                int lidos = mic.read(buf, 0, buf.length);
                if (lidos <= 0) continue;
                double soma = 0;
                for (int i = 0; i < lidos; i++) {
                    janela[i] = buf[i] / 32768f;
                    soma += janela[i] * janela[i];
                }
                double rms = Math.sqrt(soma / lidos);
                o.evento("nivel", String.valueOf(Math.min(10.0, rms * 120 - 2)));
                vad.acceptWaveform(Arrays.copyOf(janela, lidos));
                boolean voz = vad.isSpeechDetected();
                while (!vad.empty()) vad.pop();  // usamos só o "está falando?"; o áudio guardamos nós
                long agora = System.currentTimeMillis();
                if (voz) {
                    if (!falou) o.evento("comecou", "");
                    falou = true;
                    ultimaVoz = agora;
                }
                // guarda tudo desde 0,5 s antes da 1ª fala (não corta o começo)
                if (n + lidos < tudo.length) {
                    System.arraycopy(janela, 0, tudo, n, lidos);
                    n += lidos;
                }
                if (!falou) {
                    int manter = SR / 2;
                    if (n > manter) {
                        System.arraycopy(tudo, n - manter, tudo, 0, manter);
                        n = manter;
                    }
                    if (agora - inicio > semFalaMax) {
                        o.evento("erro", "6");
                        return;
                    }
                    continue;
                }
                // texto parcial a cada ~2,5 s (só se o anterior já terminou), para você ver que está entendendo
                if (agora - ultimoParcial > 2500 && !transcrevendo[0] && n > SR) {
                    ultimoParcial = agora;
                    transcrevendo[0] = true;
                    final float[] copia = Arrays.copyOf(tudo, n);
                    final int tam = n;
                    new Thread(() -> {
                        try {
                            String t = transcrever(c, copia, tam);
                            if (ouvindo && !t.isEmpty()) {
                                parcial[0] = t;
                                o.evento("parcial", t);
                            }
                        } catch (Throwable ignored) {
                        } finally {
                            transcrevendo[0] = false;
                        }
                    }).start();
                }
                if (agora - ultimaVoz >= silencio) break;   // 4 s calado: acabou
            }
            if (!ouvindo) return;   // cancelado (tocou na bolinha, fechou...)
            mic.stop();
            o.evento("fim_voz", "");
            // corta o silêncio do fim e transcreve tudo
            int fim = Math.min(n, n - (int) ((System.currentTimeMillis() - ultimaVoz - 600) * SR / 1000));
            fim = Math.max(SR / 2, Math.min(n, fim));
            long a = System.currentTimeMillis();
            String texto = transcrever(c, tudo, fim);
            Log.i("HopeEscuta", "transcrito em " + (System.currentTimeMillis() - a) + " ms ("
                    + (fim / SR) + " s de áudio)");
            if (texto.isEmpty()) texto = parcial[0];
            if (texto.isEmpty()) o.evento("erro", "7");
            else o.evento("final", texto);
        } catch (Throwable e) {
            Log.w("HopeEscuta", "escuta falhou: " + e);
            o.evento("erro", "5");
        } finally {
            ouvindo = false;
            if (mic != null) {
                try {
                    mic.stop();
                } catch (Throwable ignored) {
                }
                mic.release();
            }
            if (vad != null) vad.release();
            main.removeCallbacks(soltar);
            main.postDelayed(soltar, 10 * 60_000);  // solta a memória depois de 10 min sem usar
        }
    }
}
