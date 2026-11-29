package br.pessoal.hope;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import com.google.mediapipe.tasks.genai.llminference.LlmInference;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * IA local da Hope: Qwen 2.5 1.5B Instruct rodando no próprio celular (MediaPipe LLM Inference),
 * sem internet e sem API. Serve de reserva quando a NVIDIA não responde (sem sinal, fora do ar).
 * Na 1ª vez baixa o modelo (1,6 GB, só com Wi-Fi) do repositório público litert-community.
 * Carrega quando precisa e solta a memória depois de alguns minutos sem uso.
 */
public final class HopeLocal {
    static final String URL_MODELO = "https://huggingface.co/litert-community/Qwen2.5-1.5B-Instruct/resolve/main/"
            + "Qwen2.5-1.5B-Instruct_multi-prefill-seq_q8_ekv1280.task";
    static final String ARQUIVO = "qwen2.5-1.5b-instruct.task";
    static final long TAMANHO_APROX = 1_597_913_616L;  // só para a barra de progresso
    private static volatile long total = 0;
    static final int MAX_TOKENS = 1280;
    static final long SOLTAR_DEPOIS_MS = 5 * 60_000;

    private static volatile String estado = "";   // "" | baixando | erro
    private static volatile String detalhe = "";
    private static volatile int progresso = 0;
    private static volatile boolean cancelar = false;
    private static LlmInference llm;
    private static final Handler main = new Handler(Looper.getMainLooper());
    private static final Runnable soltar = HopeLocal::soltar;

    private HopeLocal() {
    }

    static File arquivo(Context c) {
        return new File(c.getFilesDir(), ARQUIVO);
    }

    public static boolean instalado(Context c) {
        return arquivo(c).exists() && new File(c.getFilesDir(), ARQUIVO + ".ok").exists();
    }

    /** "estado|progresso|detalhe"; estado = ausente | baixando | instalado | carregado | erro */
    public static String estado(Context c) {
        String e = estado;
        if (e.isEmpty()) e = llm != null ? "carregado" : (instalado(c) ? "instalado" : "ausente");
        return e + "|" + progresso + "|" + detalhe;
    }

    /** Baixa o modelo em segundo plano (continua de onde parou se a conexão cair). */
    public static synchronized void baixar(Context ctx) {
        if ("baixando".equals(estado) || instalado(ctx)) return;
        final Context c = ctx.getApplicationContext();
        estado = "baixando";
        detalhe = "";
        cancelar = false;
        new Thread(() -> {
            File parte = new File(c.getFilesDir(), ARQUIVO + ".part");
            try {
                for (int tentativa = 0; tentativa < 5 && !cancelar; tentativa++) {
                    try {
                        baixarParte(parte);
                        break;
                    } catch (java.io.IOException e) {
                        if (tentativa == 4) throw e;
                        Thread.sleep(3000);
                    }
                }
                if (cancelar) {
                    estado = "";
                    return;
                }
                if (total <= 0 || parte.length() != total) throw new java.io.IOException("arquivo incompleto");
                if (!parte.renameTo(arquivo(c))) throw new java.io.IOException("não consegui salvar o modelo");
                new FileOutputStream(new File(c.getFilesDir(), ARQUIVO + ".ok")).close();
                estado = "";
                progresso = 100;
            } catch (Throwable e) {
                estado = "erro";
                detalhe = e.getMessage() == null ? e.toString() : e.getMessage();
            }
        }).start();
    }

    private static void baixarParte(File parte) throws Exception {
        long ja = parte.exists() ? parte.length() : 0;
        HttpURLConnection con = (HttpURLConnection) new URL(URL_MODELO).openConnection();
        con.setInstanceFollowRedirects(true);
        con.setConnectTimeout(20000);
        con.setReadTimeout(60000);
        if (ja > 0) con.setRequestProperty("Range", "bytes=" + ja + "-");
        int cod = con.getResponseCode();
        boolean continuar = cod == 206;
        if (cod != 200 && cod != 206) throw new java.io.IOException("download falhou (" + cod + ")");
        if (!continuar) ja = 0;
        String faixa = con.getHeaderField("Content-Range");  // bytes a-b/total
        if (continuar && faixa != null && faixa.contains("/")) {
            total = Long.parseLong(faixa.substring(faixa.lastIndexOf('/') + 1).trim());
        } else if (con.getContentLengthLong() > 0) {
            total = ja + con.getContentLengthLong();
        }
        try (InputStream in = con.getInputStream(); OutputStream out = new FileOutputStream(parte, continuar)) {
            byte[] buf = new byte[1 << 16];
            int n;
            long lido = ja;
            while (!cancelar && (n = in.read(buf)) > 0) {
                out.write(buf, 0, n);
                lido += n;
                progresso = (int) (lido * 100 / (total > 0 ? total : TAMANHO_APROX));
            }
        }
    }

    public static void cancelarDownload() {
        cancelar = true;
    }

    public static synchronized void apagar(Context c) {
        soltar();
        arquivo(c).delete();
        new File(c.getFilesDir(), ARQUIVO + ".ok").delete();
        new File(c.getFilesDir(), ARQUIVO + ".part").delete();
        estado = "";
        progresso = 0;
    }

    private static synchronized void soltar() {
        if (llm != null) {
            try {
                llm.close();
            } catch (Throwable ignored) {
            }
            llm = null;
            Log.i("HopeLocal", "modelo local solto da memória");
        }
    }

    /**
     * Gera a resposta para um prompt já no formato de chat do Qwen. Bloqueia (chame fora da
     * thread principal). Devolve "" se o modelo não estiver instalado.
     */
    public static synchronized String responder(Context ctx, String prompt) {
        Context c = ctx.getApplicationContext();
        if (!instalado(c)) return "";
        main.removeCallbacks(soltar);
        try {
            if (llm == null) {
                long a = System.currentTimeMillis();
                LlmInference.LlmInferenceOptions op = LlmInference.LlmInferenceOptions.builder()
                        .setModelPath(arquivo(c).getAbsolutePath())
                        .setMaxTokens(MAX_TOKENS)
                        .setMaxTopK(40)
                        .build();
                llm = LlmInference.createFromOptions(c, op);
                Log.i("HopeLocal", "modelo local carregado em " + (System.currentTimeMillis() - a) + " ms");
            }
            long a = System.currentTimeMillis();
            String r = llm.generateResponse(prompt);
            Log.i("HopeLocal", "resposta local em " + (System.currentTimeMillis() - a) + " ms");
            return r == null ? "" : r.replace("<|im_end|>", "").replace("<|endoftext|>", "").trim();
        } catch (Throwable e) {
            Log.w("HopeLocal", "erro na IA local: " + e);
            soltar();
            throw new RuntimeException("A IA local falhou: " + e.getMessage());
        } finally {
            main.postDelayed(soltar, SOLTAR_DEPOIS_MS);
        }
    }

    /** Quantos tokens o texto ocupa (para não estourar o limite de 1280). -1 se não carregado. */
    public static synchronized int tokens(String texto) {
        try {
            return llm == null ? -1 : llm.sizeInTokens(texto);
        } catch (Throwable e) {
            return -1;
        }
    }
}
