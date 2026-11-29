package br.pessoal.hope;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.widget.RemoteViews;

import java.io.File;
import java.io.FileInputStream;
import java.nio.charset.StandardCharsets;

/**
 * Widget da Hope na tela inicial: a bolinha (toque = falar com a Hope por cima de tudo) e o resumo
 * de hoje (toque = abrir o app). O texto vem de files/widget.txt, escrito pelo Python.
 * Os recursos (layout/xml) são achados pelo nome, sem depender da classe R.
 */
public class HopeWidget extends AppWidgetProvider {

    static int id(Context c, String tipo, String nome) {
        return c.getResources().getIdentifier(nome, tipo, c.getPackageName());
    }

    static String texto(Context c) {
        File f = new File(c.getFilesDir(), "widget.txt");
        if (!f.exists()) return "Toque na bolinha para falar com a Hope";
        try (FileInputStream in = new FileInputStream(f)) {
            byte[] b = new byte[(int) Math.min(f.length(), 4000)];
            int n = in.read(b);
            return new String(b, 0, Math.max(0, n), StandardCharsets.UTF_8);
        } catch (Throwable e) {
            return "";
        }
    }

    @Override
    public void onUpdate(Context c, AppWidgetManager m, int[] ids) {
        for (int i : ids) m.updateAppWidget(i, montar(c));
    }

    static RemoteViews montar(Context c) {
        RemoteViews v = new RemoteViews(c.getPackageName(), id(c, "layout", "hope_widget"));
        v.setTextViewText(id(c, "id", "hope_widget_texto"), texto(c));
        v.setImageViewResource(id(c, "id", "hope_widget_orbe"), c.getApplicationInfo().icon);
        Intent falar = new Intent(c, HopeWakeService.class).setAction(HopeWakeService.POPUP);
        PendingIntent pf = Build.VERSION.SDK_INT >= 26
                ? PendingIntent.getForegroundService(c, 71, falar, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)
                : PendingIntent.getService(c, 71, falar, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        v.setOnClickPendingIntent(id(c, "id", "hope_widget_orbe"), pf);
        v.setOnClickPendingIntent(id(c, "id", "hope_widget_texto"), Avisos.abrirApp(c, false));
        return v;
    }

    /** Chamado pelo Python quando tarefas/agenda mudam. */
    public static void atualizar(Context ctx) {
        try {
            Context c = ctx.getApplicationContext();
            AppWidgetManager m = AppWidgetManager.getInstance(c);
            int[] ids = m.getAppWidgetIds(new ComponentName(c, HopeWidget.class));
            if (ids.length > 0) m.updateAppWidget(ids, montar(c));
        } catch (Throwable ignored) {
        }
    }
}
