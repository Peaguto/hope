package br.pessoal.hope;

import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.util.Base64;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.Arrays;

import javax.crypto.Cipher;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.PBEKeySpec;
import javax.crypto.spec.SecretKeySpec;

/**
 * Backup criptografado (AES-256-GCM, chave tirada da sua senha com PBKDF2, 200 mil voltas).
 * O arquivo vai para onde você escolher pelo seletor do Android (ex.: uma pasta do Google Drive):
 * quem tiver o arquivo sem a senha só vê bytes embaralhados.
 *
 * Formato: "HOPEBK1" + sal (16) + iv (12) + dados cifrados.
 * Para os backups automáticos a chave derivada fica guardada só no armazenamento privado do app.
 */
public final class HopeBackup {
    static final byte[] CABECALHO = "HOPEBK1".getBytes(StandardCharsets.US_ASCII);
    static final String PREFS = "hope_backup";

    private HopeBackup() {
    }

    static SharedPreferences prefs(Context c) {
        return c.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static byte[] derivar(char[] senha, byte[] sal) throws Exception {
        SecretKeyFactory f = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256");
        return f.generateSecret(new PBEKeySpec(senha, sal, 200_000, 256)).getEncoded();
    }

    /** Define a senha do backup (guarda sal + chave derivada, nunca a senha). */
    public static boolean definirSenha(Context c, String senha) {
        if (senha == null || senha.length() < 6) return false;
        try {
            byte[] sal = new byte[16];
            new SecureRandom().nextBytes(sal);
            byte[] chave = derivar(senha.toCharArray(), sal);
            prefs(c).edit().putString("sal", Base64.encodeToString(sal, Base64.NO_WRAP))
                    .putString("chave", Base64.encodeToString(chave, Base64.NO_WRAP)).apply();
            return true;
        } catch (Throwable e) {
            return false;
        }
    }

    public static boolean temSenha(Context c) {
        return !prefs(c).getString("chave", "").isEmpty();
    }

    /** Guarda o destino escolhido (content://) com permissão permanente. */
    public static boolean definirDestino(Context c, String uri) {
        try {
            Uri u = Uri.parse(uri);
            c.getContentResolver().takePersistableUriPermission(u,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            prefs(c).edit().putString("destino", uri).apply();
            return true;
        } catch (Throwable e) {
            return false;
        }
    }

    public static String destino(Context c) {
        return prefs(c).getString("destino", "");
    }

    /** Cifra o arquivo (JSON do backup) e grava no destino. Devolve "" se deu certo, ou o erro. */
    public static String salvar(Context c, String caminhoJson) {
        try {
            String d = destino(c);
            if (d.isEmpty()) return "escolha onde salvar o backup";
            if (!temSenha(c)) return "defina a senha do backup";
            byte[] sal = Base64.decode(prefs(c).getString("sal", ""), Base64.NO_WRAP);
            byte[] chave = Base64.decode(prefs(c).getString("chave", ""), Base64.NO_WRAP);
            byte[] dados = ler(new FileInputStream(caminhoJson));
            byte[] iv = new byte[12];
            new SecureRandom().nextBytes(iv);
            Cipher ci = Cipher.getInstance("AES/GCM/NoPadding");
            ci.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(chave, "AES"), new GCMParameterSpec(128, iv));
            byte[] cifrado = ci.doFinal(dados);
            try (OutputStream out = c.getContentResolver().openOutputStream(Uri.parse(d), "wt")) {
                out.write(CABECALHO);
                out.write(sal);
                out.write(iv);
                out.write(cifrado);
            }
            prefs(c).edit().putLong("ultimo", System.currentTimeMillis()).apply();
            return "";
        } catch (Throwable e) {
            return e.getMessage() == null ? e.toString() : e.getMessage();
        }
    }

    public static long ultimo(Context c) {
        return prefs(c).getLong("ultimo", 0);
    }

    /** Decifra um backup escolhido (content://) com a senha e grava o JSON em destinoJson. "" = ok. */
    public static String abrir(Context c, String uri, String senha, String destinoJson) {
        try {
            byte[] tudo;
            try (InputStream in = c.getContentResolver().openInputStream(Uri.parse(uri))) {
                tudo = ler(in);
            }
            if (tudo.length < 7 + 16 + 12 + 16 || !Arrays.equals(Arrays.copyOf(tudo, 7), CABECALHO)) {
                return "esse arquivo não é um backup da Hope";
            }
            byte[] sal = Arrays.copyOfRange(tudo, 7, 23);
            byte[] iv = Arrays.copyOfRange(tudo, 23, 35);
            byte[] chave = derivar(senha.toCharArray(), sal);
            Cipher ci = Cipher.getInstance("AES/GCM/NoPadding");
            ci.init(Cipher.DECRYPT_MODE, new SecretKeySpec(chave, "AES"), new GCMParameterSpec(128, iv));
            byte[] dados;
            try {
                dados = ci.doFinal(tudo, 35, tudo.length - 35);
            } catch (javax.crypto.AEADBadTagException e) {
                return "senha errada";
            }
            try (OutputStream out = new FileOutputStream(new File(destinoJson))) {
                out.write(dados);
            }
            return "";
        } catch (Throwable e) {
            return e.getMessage() == null ? e.toString() : e.getMessage();
        }
    }

    static byte[] ler(InputStream in) throws Exception {
        try (InputStream i = in; ByteArrayOutputStream b = new ByteArrayOutputStream()) {
            byte[] buf = new byte[1 << 16];
            int n;
            while ((n = i.read(buf)) > 0) b.write(buf, 0, n);
            return b.toByteArray();
        }
    }
}
