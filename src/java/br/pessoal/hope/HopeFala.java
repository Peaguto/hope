package br.pessoal.hope;

import android.content.Context;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.AudioFocusRequest;
import android.media.AudioManager;
import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.util.Log;

import java.util.Locale;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/**
 * A Hope falando sozinha (lembrete, gasto anotado), só quando o HopeContexto deixa.
 * Pausa o "Ei Hope" enquanto fala para ela não ouvir a própria voz, e abaixa a música
 * (em vez de parar) durante a frase.
 */
public final class HopeFala {
    private HopeFala() {
    }

    /** Bloqueia até terminar de falar (chame fora da thread principal). Devolve o motivo se não falou. */
    public static String falar(Context ctx, String completo, String discreto) {
        Context c = ctx.getApplicationContext();
        HopeContexto.Decisao d = HopeContexto.decidir(c);
        if (!d.pode) {
            Log.i("HopeFala", "não falei: " + d.motivo);
            return d.motivo;
        }
        String txt = d.privado || discreto == null || discreto.trim().isEmpty() ? completo : discreto;
        SharedPreferences w = c.getSharedPreferences("hope_wake", Context.MODE_PRIVATE);
        String voz = w.getString("voz", "supertonic:4");
        float vel = w.getFloat("vel", 1f);
        AudioManager am = (AudioManager) c.getSystemService(Context.AUDIO_SERVICE);
        AudioFocusRequest foco = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
                .setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()).build();
        HopeWakeService.comando(c, HopeWakeService.PAUSAR);
        try {
            am.requestAudioFocus(foco);
            if (voz.startsWith("supertonic:") && HopeTts.instalado(c)) {
                falarNeural(c, txt, voz, vel);
            } else {
                falarAndroid(c, txt, voz, vel);
            }
        } catch (Throwable e) {
            Log.w("HopeFala", "erro ao falar: " + e);
        } finally {
            am.abandonAudioFocusRequest(foco);
            HopeWakeService.comando(c, HopeWakeService.RETOMAR);
        }
        return "";
    }

    private static void falarNeural(Context c, String txt, String voz, float vel) throws InterruptedException {
        HopeTts.preparar(c);
        for (int i = 0; i < 100 && !HopeTts.pronto(); i++) Thread.sleep(200);
        if (!HopeTts.pronto()) {
            falarAndroid(c, txt, "", vel);
            return;
        }
        int sid = 4;
        try {
            sid = Integer.parseInt(voz.substring("supertonic:".length()));
        } catch (Throwable ignored) {
        }
        CountDownLatch fim = new CountDownLatch(1);
        HopeTts.falar(txt, sid, vel, HopeTts.PASSOS_PRIMEIRO, (tipo, t) -> {
            if (!"falando".equals(tipo)) fim.countDown();
        });
        fim.await(90, TimeUnit.SECONDS);
    }

    private static void falarAndroid(Context c, String txt, String voz, float vel) throws InterruptedException {
        CountDownLatch pronto = new CountDownLatch(1);
        CountDownLatch fim = new CountDownLatch(1);
        final TextToSpeech[] tts = new TextToSpeech[1];
        tts[0] = new TextToSpeech(c, st -> pronto.countDown());
        try {
            if (!pronto.await(8, TimeUnit.SECONDS)) return;
            TextToSpeech t = tts[0];
            t.setLanguage(new Locale("pt", "BR"));
            if (voz != null && !voz.isEmpty() && !voz.startsWith("supertonic:")) {
                try {
                    for (android.speech.tts.Voice v : t.getVoices()) {
                        if (v.getName().equals(voz)) t.setVoice(v);
                    }
                } catch (Throwable ignored) {
                }
            }
            t.setSpeechRate(vel);
            t.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                @Override
                public void onStart(String id) {
                }

                @Override
                public void onDone(String id) {
                    fim.countDown();
                }

                @Override
                public void onError(String id) {
                    fim.countDown();
                }
            });
            Bundle b = new Bundle();
            b.putInt(TextToSpeech.Engine.KEY_PARAM_STREAM, AudioManager.STREAM_MUSIC);
            t.speak(txt, TextToSpeech.QUEUE_FLUSH, b, "hope_sozinha");
            fim.await(60, TimeUnit.SECONDS);
        } finally {
            tts[0].shutdown();
        }
    }
}
