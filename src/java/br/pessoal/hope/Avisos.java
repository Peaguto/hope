package br.pessoal.hope;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

/** Notificações da Hope ("Hope anotou: ...", lembretes). Usado também pelo Python. */
public class Avisos {
    public static final String CANAL = "hope_avisos";
    public static final String CANAL_OUVINDO = "hope_ouvindo";
    private static int proximoId = 2000;

    public static void criarCanais(Context ctx) {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        nm.createNotificationChannel(new NotificationChannel(CANAL, "Avisos da Hope",
                NotificationManager.IMPORTANCE_DEFAULT));
        NotificationChannel ouvindo = new NotificationChannel(CANAL_OUVINDO, "Ei Hope (ouvindo)",
                NotificationManager.IMPORTANCE_MIN);
        ouvindo.setShowBadge(false);
        nm.createNotificationChannel(ouvindo);
    }

    public static PendingIntent abrirApp(Context ctx, boolean ouvir) {
        Intent i = new Intent(ctx, org.kivy.android.PythonActivity.class);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        if (ouvir) i.putExtra("hope_ouvir", true);
        return PendingIntent.getActivity(ctx, ouvir ? 1 : 0, i,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    public static Notification.Builder builder(Context ctx, String canal) {
        criarCanais(ctx);
        Notification.Builder b = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(ctx, canal) : new Notification.Builder(ctx);
        return b.setSmallIcon(ctx.getApplicationInfo().icon);
    }

    public static void notificar(Context ctx, String titulo, String texto) {
        try {
            Notification n = builder(ctx, CANAL)
                    .setContentTitle(titulo)
                    .setContentText(texto)
                    .setStyle(new Notification.BigTextStyle().bigText(texto))
                    .setContentIntent(abrirApp(ctx, false))
                    .setAutoCancel(true)
                    .build();
            NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            nm.notify(proximoId++, n);
        } catch (Throwable ignored) {
        }
    }
}
