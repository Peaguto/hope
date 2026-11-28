package br.pessoal.hope;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioTrack;
import android.net.ConnectivityManager;

import com.k2fsa.sherpa.onnx.GenerationConfig;
import com.k2fsa.sherpa.onnx.OfflineTts;
import com.k2fsa.sherpa.onnx.OfflineTtsConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsSupertonicModelConfig;

import org.apache.commons.compress.archivers.tar.TarArchiveEntry;
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream;
import org.apache.commons.compress.compressors.bzip2.BZip2CompressorInputStream;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import kotlin.jvm.functions.Function1;

/**
 * Voz neural da Hope, 100% no celular: Supertonic 3 (via sherpa-onnx), sem internet e sem API.
 * Na 1ª vez baixa o modelo (122 MB) do repositório público do sherpa-onnx e instala em files/supertonic.
 * Gera frase por frase e já toca a primeira enquanto calcula as próximas.
 */
public class HopeTts {
    static final String URL_MODELO = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/"
            + "sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2";
    static final String PASTA = "supertonic";

    public interface Ouvinte {
        void evento(String tipo, String texto);
    }

    private static volatile String estado = "ausente";   // ausente | baixando | instalando | carregando | pronto | erro
    private static volatile String detalhe = "";
    private static volatile int progresso = 0;           // 0-100 durante o download
    private static OfflineTts tts;
    private static final ExecutorService fila = Executors.newSingleThreadExecutor();
    private static volatile boolean cancelar = false;
    private static volatile AudioTrack trilha;
    private static int contador = 0;

    public static String estado() {
        return estado + "|" + progresso + "|" + detalhe;
    }

    public static boolean pronto() {
        return "pronto".equals(estado) && tts != null;
    }

    static File pasta(Context c) {
        return new File(c.getFilesDir(), PASTA);
    }

    public static boolean instalado(Context c) {
        return new File(pasta(c), "voice.bin").exists() && new File(pasta(c), "vocoder.int8.onnx").exists();
    }

    public static boolean wifi(Context c) {
        try {
            ConnectivityManager cm = (ConnectivityManager) c.getSystemService(Context.CONNECTIVITY_SERVICE);
            return cm != null && cm.getActiveNetworkInfo() != null && !cm.isActiveNetworkMetered();
        } catch (Throwable e) {
            return false;
        }
    }

    /** Baixa (se preciso) e carrega o modelo. Seguro chamar várias vezes. */
    public static synchronized void preparar(Context ctx) {
        if (pronto() || "baixando".equals(estado) || "instalando".equals(estado) || "carregando".equals(estado)) return;
        final Context c = ctx.getApplicationContext();
        new Thread(() -> {
            try {
                if (!instalado(c)) {
                    baixarEInstalar(c);
                }
                estado = "carregando";
                File p = pasta(c);
                OfflineTtsSupertonicModelConfig sup = new OfflineTtsSupertonicModelConfig();
                sup.setDurationPredictor(new File(p, "duration_predictor.int8.onnx").getAbsolutePath());
                sup.setTextEncoder(new File(p, "text_encoder.int8.onnx").getAbsolutePath());
                sup.setVectorEstimator(new File(p, "vector_estimator.int8.onnx").getAbsolutePath());
                sup.setVocoder(new File(p, "vocoder.int8.onnx").getAbsolutePath());
                sup.setTtsJson(new File(p, "tts.json").getAbsolutePath());
                sup.setUnicodeIndexer(new File(p, "unicode_indexer.bin").getAbsolutePath());
                sup.setVoiceStyle(new File(p, "voice.bin").getAbsolutePath());
                OfflineTtsModelConfig mc = new OfflineTtsModelConfig();
                mc.setSupertonic(sup);
                mc.setNumThreads(Math.max(2, Math.min(4, Runtime.getRuntime().availableProcessors() / 2)));
                mc.setDebug(false);
                mc.setProvider("cpu");
                OfflineTtsConfig cfg = new OfflineTtsConfig();
                cfg.setModel(mc);
                cfg.setMaxNumSentences(1);  // uma frase por vez: começa a falar mais cedo
                tts = new OfflineTts(null, cfg);
                estado = "pronto";
                detalhe = "";
            } catch (Throwable e) {
                estado = "erro";
                detalhe = e.getMessage() == null ? e.toString() : e.getMessage();
            }
        }).start();
    }

    private static void baixarEInstalar(Context c) throws Exception {
        estado = "baixando";
        progresso = 0;
        File tmp = new File(c.getFilesDir(), "supertonic.tar.bz2.part");
        HttpURLConnection con = (HttpURLConnection) new URL(URL_MODELO).openConnection();
        con.setInstanceFollowRedirects(true);
        con.setConnectTimeout(20000);
        con.setReadTimeout(60000);
        if (con.getResponseCode() != 200) throw new java.io.IOException("download falhou (" + con.getResponseCode() + ")");
        long total = con.getContentLengthLong();
        long lido = 0;
        try (InputStream in = con.getInputStream(); OutputStream out = new FileOutputStream(tmp)) {
            byte[] buf = new byte[1 << 16];
            int n;
            while ((n = in.read(buf)) > 0) {
                out.write(buf, 0, n);
                lido += n;
                if (total > 0) progresso = (int) (lido * 100 / total);
            }
        }
        estado = "instalando";
        File destino = pasta(c);
        destino.mkdirs();
        String base = destino.getCanonicalPath() + File.separator;
        try (TarArchiveInputStream tar = new TarArchiveInputStream(new BZip2CompressorInputStream(
                new BufferedInputStream(new FileInputStream(tmp), 1 << 16)))) {
            TarArchiveEntry e;
            byte[] buf = new byte[1 << 16];
            while ((e = tar.getNextTarEntry()) != null) {
                if (e.isDirectory()) continue;
                // o pacote tem uma pasta raiz; guardamos só o nome do arquivo
                String nome = new File(e.getName()).getName();
                File f = new File(destino, nome);
                if (!f.getCanonicalPath().startsWith(base)) continue;
                try (OutputStream out = new FileOutputStream(f)) {
                    int n;
                    while ((n = tar.read(buf)) > 0) out.write(buf, 0, n);
                }
            }
        }
        tmp.delete();
        if (!instalado(c)) throw new java.io.IOException("o pacote da voz veio incompleto");
    }

    // ------------------------------------------------------------ falar
    /** sid: estilo (0-9; 4 = estilo 5). velocidade: 1.0 normal. passos: qualidade (mais = melhor e mais lento). */
    public static void falar(String texto, int sid, float velocidade, int passos, Ouvinte ouvinte) {
        cancelar = true;  // interrompe uma fala anterior
        parar();
        final int id = ++contador;
        fila.execute(() -> {
            cancelar = false;
            String fim = "fim_st_" + id;
            if (!pronto()) {
                ouvinte.evento("fim_fala", fim);
                return;
            }
            AudioTrack t = null;
            try {
                int sr = tts.sampleRate();
                int minBuf = AudioTrack.getMinBufferSize(sr, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_FLOAT);
                t = new AudioTrack.Builder()
                        .setAudioAttributes(new AudioAttributes.Builder()
                                .setUsage(AudioAttributes.USAGE_ASSISTANT)
                                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                        .setAudioFormat(new AudioFormat.Builder().setSampleRate(sr)
                                .setEncoding(AudioFormat.ENCODING_PCM_FLOAT)
                                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                        .setBufferSizeInBytes(Math.max(minBuf, sr * 4))
                        .setTransferMode(AudioTrack.MODE_STREAM).build();
                trilha = t;
                t.play();
                ouvinte.evento("falando", fim);
                final AudioTrack tt = t;
                final long[] escritas = {0};
                GenerationConfig g = new GenerationConfig();
                g.setSid(sid);
                g.setSpeed(velocidade);
                g.setNumSteps(passos);
                g.setSilenceScale(0.2f);
                Map<String, String> extra = new HashMap<>();
                extra.put("lang", "pt");
                g.setExtra(extra);
                tts.generateWithConfigAndCallback(texto, g, new Function1<float[], Integer>() {
                    @Override
                    public Integer invoke(float[] amostras) {
                        if (cancelar) return 0;
                        tt.write(amostras, 0, amostras.length, AudioTrack.WRITE_BLOCKING);
                        escritas[0] += amostras.length;
                        return cancelar ? 0 : 1;
                    }
                });
                // espera o áudio que ainda está no buffer terminar de tocar
                while (!cancelar && t.getPlaybackHeadPosition() < escritas[0]) {
                    Thread.sleep(40);
                }
                ouvinte.evento(cancelar ? "fala_parada" : "fim_fala", fim);
            } catch (Throwable e) {
                ouvinte.evento("fim_fala", fim);
            } finally {
                if (t != null) {
                    try {
                        t.stop();
                    } catch (Throwable ignored) {
                    }
                    t.release();
                }
                if (trilha == t) trilha = null;
            }
        });
    }

    public static void parar() {
        cancelar = true;
        AudioTrack t = trilha;
        if (t != null) {
            try {
                t.pause();
                t.flush();
            } catch (Throwable ignored) {
            }
        }
    }

    public static boolean falando() {
        AudioTrack t = trilha;
        return t != null && t.getPlayState() == AudioTrack.PLAYSTATE_PLAYING;
    }
}
