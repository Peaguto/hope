package br.pessoal.hope;

import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

/**
 * Voz da Hope sem o pop-up do Google: escuta com o SpeechRecognizer do Android (com texto
 * parcial enquanto você fala) e fala com o TextToSpeech na voz escolhida.
 *
 * Tudo que acontece vira ouvinte.evento(tipo, texto):
 *   tts_pronto, pronto (pode falar), comecou, nivel (volume), parcial, final, erro (código),
 *   falando, fim_fala, fala_parada
 */
public class HopeVoz {
    public interface Ouvinte {
        void evento(String tipo, String texto);
    }

    private static final Handler main = new Handler(Looper.getMainLooper());
    private static Context ctx;
    private static Ouvinte ouvinte;
    private static SpeechRecognizer sr;
    private static TextToSpeech tts;
    private static boolean ttsPronto = false;
    private static String[] falaPendente = null;
    private static long ultimoNivel = 0;
    private static int contador = 0;

    private static void emitir(String tipo, String texto) {
        Ouvinte o = ouvinte;
        if (o == null) return;
        try {
            o.evento(tipo, texto == null ? "" : texto);
        } catch (Throwable ignored) {
        }
    }

    /** Troca quem recebe os eventos de voz (o pop-up usa enquanto está aberto). Devolve o anterior. */
    public static Ouvinte trocarOuvinte(Context c, Ouvinte o) {
        Ouvinte anterior = ouvinte;
        iniciar(c, o);
        return anterior;
    }

    public static void iniciar(Context c, Ouvinte o) {
        ctx = c.getApplicationContext();
        ouvinte = o;
        main.post(() -> {
            if (tts != null) {
                emitir("tts_pronto", ttsPronto ? "1" : "0");
                return;
            }
            tts = new TextToSpeech(ctx, status -> {
                ttsPronto = status == TextToSpeech.SUCCESS;
                if (ttsPronto) {
                    tts.setLanguage(new Locale("pt", "BR"));
                    tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                        @Override public void onStart(String id) { emitir("falando", id); }
                        @Override public void onDone(String id) { emitir("fim_fala", id); }
                        @Override public void onError(String id) { emitir("fim_fala", id); }
                        @Override public void onStop(String id, boolean interrompido) { emitir("fala_parada", id); }
                    });
                    if (falaPendente != null) {
                        String[] f = falaPendente;
                        falaPendente = null;
                        falar(f[0], f[1], Float.parseFloat(f[2]), Float.parseFloat(f[3]));
                    }
                }
                emitir("tts_pronto", ttsPronto ? "1" : "0");
            });
        });
    }

    public static boolean reconhecimentoDisponivel(Context c) {
        return SpeechRecognizer.isRecognitionAvailable(c);
    }

    // ------------------------------------------------------------ ouvir
    private static volatile boolean propria = false;
    private static volatile boolean segmentada = false;   // Google em "sessão segmentada" (Android 13+)
    private static final StringBuilder segmentos = new StringBuilder();

    /** O "final" desta escuta já vem depois do silêncio completo (Whisper ou sessão segmentada do Google)? */
    public static boolean escutaPropria() {
        return propria || segmentada;
    }

    static int silencioMs() {
        try {
            return ctx.getSharedPreferences("hope_escuta", Context.MODE_PRIVATE).getInt("silencio_ms", 4000);
        } catch (Throwable e) {
            return 4000;
        }
    }

    public static void ouvir() {
        // escuta própria (grava + detector de fala + Whisper): não corta você no meio
        if (ctx != null && HopeEscuta.disponivel(ctx)) {
            propria = true;
            main.post(() -> {
                if (sr != null) {
                    try {
                        sr.cancel();
                    } catch (Throwable ignored) {
                    }
                }
            });
            HopeEscuta.ouvir(ctx, HopeVoz::emitir);
            return;
        }
        propria = false;
        segmentada = false;
        main.post(() -> {
            try {
                if (sr == null) {
                    sr = SpeechRecognizer.createSpeechRecognizer(ctx);
                    sr.setRecognitionListener(new RecognitionListener() {
                        @Override public void onReadyForSpeech(Bundle b) { emitir("pronto", ""); }
                        @Override public void onBeginningOfSpeech() { emitir("comecou", ""); }
                        @Override public void onRmsChanged(float v) {
                            long agora = System.currentTimeMillis();
                            if (agora - ultimoNivel > 90) {
                                ultimoNivel = agora;
                                emitir("nivel", String.valueOf(v));
                            }
                        }
                        @Override public void onBufferReceived(byte[] b) { }
                        @Override public void onEndOfSpeech() { emitir("fim_voz", ""); }
                        @Override public void onError(int erro) { emitir("erro", String.valueOf(erro)); }
                        @Override public void onResults(Bundle b) {
                            // na sessão segmentada isto não é chamado: se veio, o reconhecedor não suporta o modo
                            // e o pop-up volta a juntar os pedaços
                            if (segmentada) {
                                segmentada = false;
                                android.util.Log.i("HopeVoz", "reconhecedor sem sessão segmentada: juntando pedaços");
                            }
                            emitir("final", primeiro(b));
                        }
                        @Override public void onPartialResults(Bundle b) {
                            String p = primeiro(b);
                            emitir("parcial", segmentada ? (segmentos + " " + p).trim() : p);
                        }
                        // sessão segmentada: cada pausa entrega um pedaço; só termina depois do silêncio longo
                        @Override public void onSegmentResults(Bundle b) {
                            String p = primeiro(b);
                            if (!p.trim().isEmpty()) {
                                if (segmentos.length() > 0) segmentos.append(' ');
                                segmentos.append(p.trim());
                                emitir("parcial", segmentos.toString());
                            }
                        }
                        @Override public void onEndOfSegmentedSession() {
                            String t = segmentos.toString().trim();
                            segmentos.setLength(0);
                            if (t.isEmpty()) emitir("erro", "7");
                            else emitir("final", t);
                        }
                        @Override public void onEvent(int t, Bundle b) { }
                    });
                }
                Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
                i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
                i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "pt-BR");
                i.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
                i.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1);
                i.putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, ctx.getPackageName());
                // pede o silêncio escolhido (4 s); no Android 13+ usa a "sessão segmentada", que não encerra
                // nas pausas: entrega os pedaços e só termina depois do silêncio longo
                int sil = silencioMs();
                i.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, sil);
                i.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, sil);
                i.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS, 2000);
                segmentos.setLength(0);
                segmentada = android.os.Build.VERSION.SDK_INT >= 33;
                if (segmentada) {
                    i.putExtra(RecognizerIntent.EXTRA_SEGMENTED_SESSION,
                            RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS);
                }
                sr.cancel();  // se ainda havia uma escuta aberta, encerra antes (evita "ocupado")
                sr.startListening(i);
            } catch (Throwable e) {
                emitir("erro", "99");
            }
        });
    }

    private static String primeiro(Bundle b) {
        if (b == null) return "";
        ArrayList<String> l = b.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
        return (l == null || l.isEmpty()) ? "" : l.get(0);
    }

    public static void pararOuvir() {
        if (propria) {
            new Thread(HopeEscuta::parar).start();
        }
        main.post(() -> {
            if (sr != null) {
                try {
                    sr.cancel();
                } catch (Throwable ignored) {
                }
            }
        });
    }

    public static void liberar() {
        main.post(() -> {
            if (sr != null) {
                try {
                    sr.destroy();
                } catch (Throwable ignored) {
                }
                sr = null;
            }
        });
    }

    // ------------------------------------------------------------ falar
    /** voz = nome da voz ("" = padrão pt-BR); velocidade e tom: 1.0 = normal. */
    public static void falar(String texto, String voz, float velocidade, float tom) {
        // voz neural no celular (Supertonic): "supertonic:4" = estilo 5
        if (voz != null && voz.startsWith("supertonic:") && HopeTts.pronto()) {
            int sid = 4;
            try {
                sid = Integer.parseInt(voz.substring("supertonic:".length()));
            } catch (Throwable ignored) {
            }
            if (tts != null) main.post(() -> tts.stop());
            HopeTts.falar(texto, sid, velocidade, HopeTts.PASSOS_PRIMEIRO, HopeVoz::emitir);
            return;
        }
        main.post(() -> {
            if (tts == null || !ttsPronto) {
                falaPendente = new String[]{texto, voz, String.valueOf(velocidade), String.valueOf(tom)};
                return;
            }
            try {
                boolean achou = false;
                if (voz != null && !voz.isEmpty() && tts.getVoices() != null) {
                    for (Voice v : tts.getVoices()) {
                        if (v.getName().equals(voz)) {
                            tts.setVoice(v);
                            achou = true;
                            break;
                        }
                    }
                }
                if (!achou) tts.setLanguage(new Locale("pt", "BR"));
                tts.setSpeechRate(velocidade);
                tts.setPitch(tom);
                // textos longos: o TTS tem limite por fala, então divide em partes
                int max = Math.max(200, TextToSpeech.getMaxSpeechInputLength() - 50);
                List<String> partes = new ArrayList<>();
                String resto = texto;
                while (resto.length() > max) {
                    int corte = Math.max(resto.lastIndexOf(". ", max), resto.lastIndexOf(" ", max));
                    if (corte < max / 2) corte = max;
                    partes.add(resto.substring(0, corte + 1));
                    resto = resto.substring(corte + 1);
                }
                partes.add(resto);
                contador++;
                for (int k = 0; k < partes.size(); k++) {
                    String id = (k == partes.size() - 1 ? "fim_" : "parte_") + contador + "_" + k;
                    tts.speak(partes.get(k), k == 0 ? TextToSpeech.QUEUE_FLUSH : TextToSpeech.QUEUE_ADD, null, id);
                }
            } catch (Throwable e) {
                emitir("fim_fala", "erro");
            }
        });
    }

    // ------------------------------------------------------------ fala em fluxo (resposta chegando aos pedaços)
    private static boolean fluxoNeural = false;
    private static int fluxoParte = 0;

    /** Começa uma fala que vai receber as frases aos poucos (fluxoAdicionar) até fluxoTerminar. */
    public static void fluxoIniciar(String voz, float velocidade, float tom) {
        fluxoNeural = voz != null && voz.startsWith("supertonic:") && HopeTts.pronto();
        if (fluxoNeural) {
            int sid = 4;
            try {
                sid = Integer.parseInt(voz.substring("supertonic:".length()));
            } catch (Throwable ignored) {
            }
            if (tts != null) main.post(() -> tts.stop());
            HopeTts.fluxoIniciar(sid, velocidade, HopeTts.PASSOS_PRIMEIRO, HopeVoz::emitir);
            return;
        }
        main.post(() -> {
            fluxoParte = 0;
            if (tts == null || !ttsPronto) return;
            try {
                boolean achou = false;
                if (voz != null && !voz.isEmpty() && tts.getVoices() != null) {
                    for (Voice v : tts.getVoices()) {
                        if (v.getName().equals(voz)) {
                            tts.setVoice(v);
                            achou = true;
                            break;
                        }
                    }
                }
                if (!achou) tts.setLanguage(new Locale("pt", "BR"));
                tts.setSpeechRate(velocidade);
                tts.setPitch(tom);
                tts.stop();
            } catch (Throwable ignored) {
            }
        });
    }

    public static void fluxoAdicionar(String texto) {
        if (texto == null || texto.trim().isEmpty()) return;
        if (fluxoNeural) {
            HopeTts.fluxoAdicionar(texto);
            return;
        }
        main.post(() -> {
            if (tts == null || !ttsPronto) return;
            tts.speak(texto, TextToSpeech.QUEUE_ADD, null, "parte_f" + contador + "_" + (fluxoParte++));
        });
    }

    public static void fluxoTerminar() {
        if (fluxoNeural) {
            HopeTts.fluxoTerminar();
            return;
        }
        main.post(() -> {
            if (tts == null || !ttsPronto) {
                emitir("fim_fala", "fim_sem_tts");
                return;
            }
            contador++;
            tts.playSilentUtterance(10, TextToSpeech.QUEUE_ADD, "fim_f" + contador);
        });
    }

    public static void calar() {
        HopeTts.parar();
        main.post(() -> {
            falaPendente = null;
            if (tts != null) tts.stop();
        });
    }

    public static boolean falando() {
        return HopeTts.falando() || (tts != null && tts.isSpeaking());
    }

    /** Vozes instaladas: "nome|idioma|qualidade|precisa_internet|instalada", uma por linha, pt primeiro. */
    public static String vozes() {
        if (tts == null || !ttsPronto || tts.getVoices() == null) return "";
        List<String> pt = new ArrayList<>();
        List<String> outras = new ArrayList<>();
        for (Voice v : tts.getVoices()) {
            boolean instalada = v.getFeatures() == null || !v.getFeatures().contains("notInstalled");
            String l = v.getName() + "|" + v.getLocale().toLanguageTag() + "|" + v.getQuality() + "|"
                    + (v.isNetworkConnectionRequired() ? 1 : 0) + "|" + (instalada ? 1 : 0);
            if ("pt".equals(v.getLocale().getLanguage())) pt.add(l);
            else outras.add(l);
        }
        Collections.sort(pt);
        Collections.sort(outras);
        pt.addAll(outras);
        return android.text.TextUtils.join("\n", pt);
    }
}
