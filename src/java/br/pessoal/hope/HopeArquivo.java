package br.pessoal.hope;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.pdf.PdfRenderer;
import android.net.Uri;
import android.os.ParcelFileDescriptor;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;

/** Arquivos que você escolhe (fatura em PDF ou foto): copia para o app e transforma em imagens leves. */
public final class HopeArquivo {
    private HopeArquivo() {
    }

    /** Copia o arquivo escolhido (content://...) para o cache. Devolve "caminho|tipo" ou "" se falhou. */
    public static String copiar(Context c, String uri) {
        try {
            Uri u = Uri.parse(uri);
            String tipo = c.getContentResolver().getType(u);
            if (tipo == null) tipo = "";
            String ext = tipo.contains("pdf") ? ".pdf" : (tipo.contains("png") ? ".png" : ".jpg");
            File destino = new File(c.getCacheDir(), "fatura" + ext);
            try (InputStream in = c.getContentResolver().openInputStream(u);
                 OutputStream out = new FileOutputStream(destino)) {
                byte[] buf = new byte[1 << 16];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            }
            return destino.getAbsolutePath() + "|" + tipo;
        } catch (Throwable e) {
            return "";
        }
    }

    /** Páginas do PDF como JPEG (1240 px de largura), no máximo maxPaginas. Caminhos separados por quebra de linha. */
    public static String paginasPdf(Context c, String caminho, int maxPaginas) {
        List<String> saida = new ArrayList<>();
        try (ParcelFileDescriptor fd = ParcelFileDescriptor.open(new File(caminho), ParcelFileDescriptor.MODE_READ_ONLY);
             PdfRenderer pdf = new PdfRenderer(fd)) {
            for (int i = 0; i < Math.min(maxPaginas, pdf.getPageCount()); i++) {
                try (PdfRenderer.Page p = pdf.openPage(i)) {
                    int w = 1240;
                    int h = Math.round(w * (p.getHeight() / (float) p.getWidth()));
                    Bitmap bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
                    new Canvas(bmp).drawColor(Color.WHITE);
                    p.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                    File f = new File(c.getCacheDir(), "fatura_p" + (i + 1) + ".jpg");
                    try (OutputStream out = new FileOutputStream(f)) {
                        bmp.compress(Bitmap.CompressFormat.JPEG, 82, out);
                    }
                    bmp.recycle();
                    saida.add(f.getAbsolutePath());
                }
            }
        } catch (Throwable e) {
            return "";
        }
        return android.text.TextUtils.join("\n", saida);
    }

    /** Foto grande vira JPEG de no máximo 1600 px (para enviar à IA). Devolve o caminho novo. */
    public static String reduzir(Context c, String caminho) {
        try {
            BitmapFactory.Options o = new BitmapFactory.Options();
            o.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(caminho, o);
            int amostra = 1;
            while (Math.max(o.outWidth, o.outHeight) / (amostra * 2) >= 1600) amostra *= 2;
            o = new BitmapFactory.Options();
            o.inSampleSize = amostra;
            Bitmap b = BitmapFactory.decodeFile(caminho, o);
            float esc = Math.min(1f, 1600f / Math.max(b.getWidth(), b.getHeight()));
            if (esc < 1f) {
                b = Bitmap.createScaledBitmap(b, Math.round(b.getWidth() * esc), Math.round(b.getHeight() * esc), true);
            }
            File f = new File(c.getCacheDir(), "fatura_foto.jpg");
            try (OutputStream out = new FileOutputStream(f)) {
                b.compress(Bitmap.CompressFormat.JPEG, 85, out);
            }
            return f.getAbsolutePath();
        } catch (Throwable e) {
            return caminho;
        }
    }
}
