package br.pessoal.hope;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioTrack;
import android.net.ConnectivityManager;
import android.util.Log;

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
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.LinkedBlockingQueue;


/**
 * Voz neural da Hope, 100% no celular: Supertonic 3 (via sherpa-onnx), sem internet e sem API.
 * Na 1ª vez baixa o modelo (122 MB) do repositório público do sherpa-onnx e instala em files/supertonic.
 * Gera frase por frase e já toca a primeira enquanto calcula as próximas.
 */
public class HopeTts {
    static final String URL_MODELO = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/"
            + "sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2";
    static final String PASTA = "supertonic";
    static final int PASSOS_PRIMEIRO = 4;  // 1º trecho: rápido para começar a falar logo
    static final int PASSOS_DEPOIS = 6;    // demais trechos: gerados enquanto o anterior toca (sem ficar atrás da fala)
    private static final String FIM_TEXTO = "\u0000fim";
    private static volatile LinkedBlockingQueue<String> textos;  // frases que ainda vão chegar nesta fala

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
                // aquecimento: a 1ª geração depois de carregar é sempre a mais lenta; faz uma curtinha agora
                long a = System.currentTimeMillis();
                tts.generateWithConfig("Oi.", configGeracao(4, 1f, 2));
                Log.i("HopeTts", "modelo carregado e aquecido (aquecimento: " + (System.currentTimeMillis() - a) + " ms)");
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
    /** Divide em frases; a 1ª fica curta (corta na vírgula) para a Hope começar a falar mais cedo. */
    static List<String> trechos(String texto) {
        List<String> saida = new ArrayList<>();
        for (String f : texto.trim().split("(?<=[.!?…;:])\\s+")) {
            f = f.trim();
            if (f.isEmpty()) continue;
            if (saida.isEmpty() && f.length() > 70) {
                int v = f.indexOf(", ", 20);
                if (v > 0 && v < f.length() - 15) {
                    saida.add(f.substring(0, v + 1));
                    f = f.substring(v + 2).trim();
                }
            }
            saida.add(f);
        }
        return saida;
    }

    static GenerationConfig configGeracao(int sid, float velocidade, int passos) {
        GenerationConfig g = new GenerationConfig();
        g.setSid(sid);
        g.setSpeed(velocidade);
        g.setNumSteps(passos);
        g.setSilenceScale(0.2f);
        Map<String, String> extra = new HashMap<>();
        extra.put("lang", "pt");
        g.setExtra(extra);
        return g;
    }

    /**
     * Fala em duas linhas de trabalho: esta gera os trechos e uma outra toca o que já ficou pronto,
     * então a 2ª frase é calculada enquanto a 1ª está tocando (sem pausas entre elas).
     */
    public static void falar(String texto, int sid, float velocidade, int passos, Ouvinte ouvinte) {
        fluxoIniciar(sid, velocidade, passos, ouvinte);
        fluxoAdicionar(texto);
        fluxoTerminar();
    }

    /**
     * Fala em fluxo: as frases chegam aos poucos (a resposta da IA vindo em pedaços) e a voz começa na
     * primeira, enquanto as próximas são geradas e as outras ainda estão chegando.
     */
    public static void fluxoIniciar(int sid, float velocidade, int passos, Ouvinte ouvinte) {
        cancelar = true;  // interrompe uma fala anterior
        parar();
        final LinkedBlockingQueue<String> entrada = new LinkedBlockingQueue<>();
        textos = entrada;
        final int id = ++contador;
        fila.execute(() -> {
            cancelar = false;
            final String fim = "fim_st_" + id;
            if (!pronto()) {
                ouvinte.evento("fim_fala", fim);
                return;
            }
            final long t0 = System.currentTimeMillis();
            final int sr = tts.sampleRate();
            final LinkedBlockingQueue<float[]> prontos = new LinkedBlockingQueue<>();
            final float[] ACABOU = new float[0];
            Thread tocador = new Thread(() -> tocar(sr, prontos, ACABOU, fim, ouvinte, t0));
            tocador.start();
            try {
                // acima de ~1.2 a voz neural começa a "engolir" sílabas: suaviza a velocidade escolhida
                float v = Math.max(0.8f, Math.min(1.2f, 1f + (velocidade - 1f) * 0.5f));
                // 1º trecho com menos passos (começa logo); os seguintes são gerados enquanto o 1º toca,
                // então dá para usar mais passos e a dicção fica mais limpa
                GenerationConfig rapido = configGeracao(sid, v, passos);
                GenerationConfig caprichado = configGeracao(sid, v, Math.max(passos, PASSOS_DEPOIS));
                int n = 0;
                long falaPronta = 0;  // quanto áudio já foi gerado (para ver se a geração acompanha a fala)
                while (!cancelar) {
                    String bloco = entrada.poll(200, java.util.concurrent.TimeUnit.MILLISECONDS);
                    if (bloco == null) continue;
                    if (FIM_TEXTO.equals(bloco)) break;
                    List<String> partes = trechos(HopeTexto.preparar(bloco));
                    for (int i = 0; i < partes.size() && !cancelar; i++) {
                        long a = System.currentTimeMillis();
                        float[] amostras = tts.generateWithConfig(partes.get(i), n == 0 ? rapido : caprichado).getSamples();
                        long ms = amostras.length * 1000L / sr;
                        falaPronta += ms;
                        n++;
                        Log.i("HopeTts", "trecho " + n + " (" + partes.get(i).length() + " letras): gerado em "
                                + (System.currentTimeMillis() - a) + " ms, " + ms + " ms de fala; "
                                + (System.currentTimeMillis() - t0) + " ms desde o pedido, " + falaPronta
                                + " ms de fala prontos");
                        if (!cancelar) prontos.put(amostras);
                    }
                }
            } catch (Throwable e) {
                Log.w("HopeTts", "erro ao gerar: " + e);
            } finally {
                prontos.offer(ACABOU);
            }
        });
    }

    /** Mais uma frase para a fala em andamento. */
    public static void fluxoAdicionar(String texto) {
        LinkedBlockingQueue<String> e = textos;
        if (e != null && texto != null && !texto.trim().isEmpty()) e.offer(texto);
    }

    /** Não vem mais nada: termina de falar o que falta e avisa fim_fala. */
    public static void fluxoTerminar() {
        LinkedBlockingQueue<String> e = textos;
        if (e != null) e.offer(FIM_TEXTO);
    }

    private static void tocar(int sr, LinkedBlockingQueue<float[]> prontos, float[] acabou, String fim,
                              Ouvinte ouvinte, long t0) {
        AudioTrack t = null;
        boolean comecou = false;
        long escritas = 0;
        try {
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
            while (!cancelar) {
                float[] a = prontos.poll(200, java.util.concurrent.TimeUnit.MILLISECONDS);
                if (a == null) continue;
                if (a == acabou) break;
                if (!comecou) {
                    comecou = true;
                    t.play();
                    ouvinte.evento("falando", fim);
                    Log.i("HopeTts", "começou a falar " + (System.currentTimeMillis() - t0) + " ms depois do pedido");
                }
                t.write(a, 0, a.length, AudioTrack.WRITE_BLOCKING);
                escritas += a.length;
            }
            // espera o que ainda está no buffer terminar de tocar
            while (!cancelar && comecou && t.getPlaybackHeadPosition() < escritas) {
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
