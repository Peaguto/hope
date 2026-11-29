package br.pessoal.hope;

import android.content.Context;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.provider.ContactsContract;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.Normalizer;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;

/** Agenda de contatos do celular (só leitura), para a Hope achar "Maria" sem pedir o número. */
public final class HopeContatos {
    private HopeContatos() {
    }

    public static boolean liberado(Context c) {
        return c.checkSelfPermission(android.Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED;
    }

    static String norm(String s) {
        String n = Normalizer.normalize(s == null ? "" : s, Normalizer.Form.NFD).replaceAll("\\p{M}", "");
        return n.toLowerCase(Locale.ROOT).trim();
    }

    /**
     * Procura contatos cujo nome contém todas as palavras buscadas (sem acento/maiúscula).
     * Devolve JSON: [{"nome": "Maria Souza", "numeros": ["+55 11 9..."]}] (até 8).
     */
    public static String buscar(Context ctx, String busca) {
        JSONArray saida = new JSONArray();
        if (!liberado(ctx)) return "{\"erro\":\"sem permissão de contatos\"}";
        String[] partes = norm(busca).split("\\s+");
        Map<String, JSONArray> achados = new LinkedHashMap<>();
        String[] colunas = {ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
                ContactsContract.CommonDataKinds.Phone.NUMBER};
        try (Cursor cur = ctx.getContentResolver().query(ContactsContract.CommonDataKinds.Phone.CONTENT_URI, colunas,
                null, null, ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME + " ASC")) {
            if (cur == null) return saida.toString();
            while (cur.moveToNext()) {
                String nome = cur.getString(0);
                String num = cur.getString(1);
                if (nome == null || num == null) continue;
                String n = norm(nome);
                boolean bate = true;
                for (String p : partes) {
                    if (!p.isEmpty() && !n.contains(p)) {
                        bate = false;
                        break;
                    }
                }
                if (!bate) continue;
                JSONArray nums = achados.get(nome);
                if (nums == null) {
                    if (achados.size() >= 8) continue;
                    nums = new JSONArray();
                    achados.put(nome, nums);
                }
                String limpo = num.replaceAll("[^0-9+]", "");
                boolean repetido = false;
                for (int i = 0; i < nums.length(); i++) {
                    if (nums.optString(i).replaceAll("[^0-9+]", "").endsWith(limpo.length() > 8
                            ? limpo.substring(limpo.length() - 8) : limpo)) repetido = true;
                }
                if (!repetido) nums.put(num);
            }
            for (Map.Entry<String, JSONArray> e : achados.entrySet()) {
                saida.put(new JSONObject().put("nome", e.getKey()).put("numeros", e.getValue()));
            }
        } catch (Throwable e) {
            return "{\"erro\":\"" + String.valueOf(e.getMessage()).replace("\"", "'") + "\"}";
        }
        return saida.toString();
    }
}
