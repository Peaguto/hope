package br.pessoal.hope;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Prepara o texto para a voz neural falar bem em português: a voz lê letras, não sabe ler
 * "R$ 35,90", "15:30", "12/03" ou "2.500". Aqui tudo vira palavra por extenso, e somem emojis,
 * links e símbolos que ela pronunciaria errado.
 */
public final class HopeTexto {
    private HopeTexto() {
    }

    static final String[] UNID = {"zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove",
            "dez", "onze", "doze", "treze", "catorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"};
    static final String[] DEZ = {"", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta",
            "oitenta", "noventa"};
    static final String[] CEM = {"", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos",
            "setecentos", "oitocentos", "novecentos"};
    static final String[] MESES = {"janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
            "setembro", "outubro", "novembro", "dezembro"};
    static final String[] ORDINAIS = {"", "primeiro", "segundo", "terceiro", "quarto", "quinto", "sexto", "sétimo",
            "oitavo", "nono", "décimo"};

    /** Palavras femininas comuns depois de número: "duas horas", "uma tarefa", "vinte e uma vezes". */
    static final Pattern FEMININAS = Pattern.compile("(hora|semana|tarefa|vez|veze|pessoa|coisa|meta|conta|nota|"
            + "mensage|garrafa|xícara|página|aula|notificaç|receita|refeiç|parcela|compra|transaç|ligaç|"
            + "reuni|consulta|noite|manhã|tarde|cerveja|unidade|opç|ideia|dica|lista|músic|série|caloria|"
            + "volta|rodada)\\p{L}*");

    private static String unid(int n, boolean fem) {
        if (fem && n == 1) return "uma";
        if (fem && n == 2) return "duas";
        return UNID[n];
    }

    private static String ate999(int n, boolean fem) {
        if (n == 100) return "cem";
        List<String> p = new ArrayList<>();
        int c = n / 100, r = n % 100;
        if (c > 0) p.add(fem && c >= 2 ? CEM[c].replace("os", "as") : CEM[c]);
        if (r > 0) {
            if (r < 20) {
                p.add(unid(r, fem));
            } else {
                p.add(DEZ[r / 10]);
                if (r % 10 > 0) p.add(unid(r % 10, fem));
            }
        }
        return String.join(" e ", p);
    }

    /** Número inteiro por extenso ("1234" -> "mil duzentos e trinta e quatro"). fem: "uma", "duas". */
    public static String extenso(long n, boolean fem) {
        if (n < 0) return "menos " + extenso(-n, fem);
        if (n == 0) return "zero";
        if (n >= 1_000_000_000_000L) return digitos(Long.toString(n));
        int bi = (int) (n / 1_000_000_000L), mi = (int) (n / 1_000_000 % 1000), mil = (int) (n / 1000 % 1000);
        int r = (int) (n % 1000);
        List<String> g = new ArrayList<>();
        if (bi > 0) g.add(ate999(bi, false) + (bi == 1 ? " bilhão" : " bilhões"));
        if (mi > 0) g.add(ate999(mi, false) + (mi == 1 ? " milhão" : " milhões"));
        if (mil > 0) g.add(mil == 1 ? "mil" : ate999(mil, fem) + " mil");
        if (r > 0) g.add(ate999(r, fem));
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < g.size(); i++) {
            if (i > 0) {
                boolean ultimo = i == g.size() - 1 && r > 0;
                sb.append(ultimo && (r < 100 || r % 100 == 0) ? " e " : " ");
            }
            sb.append(g.get(i));
        }
        return sb.toString();
    }

    private static String digitos(String s) {
        StringBuilder sb = new StringBuilder();
        for (char ch : s.toCharArray()) {
            if (Character.isDigit(ch)) {
                if (sb.length() > 0) sb.append(' ');
                sb.append(UNID[ch - '0']);
            }
        }
        return sb.toString();
    }

    private static long num(String s) {
        try {
            return Long.parseLong(s.replace(".", ""));
        } catch (NumberFormatException e) {
            return -1;
        }
    }

    /** Parte decimal: "5" -> "cinco", "05" -> "zero cinco", "50" -> "cinquenta". */
    private static String decimal(String d) {
        if (d.startsWith("0") || d.length() > 3) return digitos(d);
        return extenso(Long.parseLong(d), false);
    }

    interface Troca {
        String de(Matcher m);
    }

    private static String trocar(String t, String regex, Troca f) {
        Matcher m = Pattern.compile(regex, Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE).matcher(t);
        StringBuffer sb = new StringBuffer();
        while (m.find()) {
            String novo;
            try {
                novo = f.de(m);
            } catch (Throwable e) {
                novo = m.group();
            }
            m.appendReplacement(sb, Matcher.quoteReplacement(novo));
        }
        m.appendTail(sb);
        return sb.toString();
    }

    private static String dinheiro(Matcher m) {
        long reais = num(m.group(1));
        String c = m.group(2);
        long cent = c == null ? 0 : Long.parseLong(c.length() == 1 ? c + "0" : c);
        String r = reais > 0 ? extenso(reais, false) + (reais == 1 ? " real" : (reais % 1_000_000 == 0 ? " de reais" : " reais")) : "";
        String s = cent > 0 ? extenso(cent, false) + (cent == 1 ? " centavo" : " centavos") : "";
        if (r.isEmpty() && s.isEmpty()) return "zero reais";
        if (r.isEmpty()) return s;
        return s.isEmpty() ? r : r + " e " + s;
    }

    private static String hora(int h, int min) {
        String s = extenso(h, true) + (h == 1 ? " hora" : " horas");
        if (min > 0) s += " e " + extenso(min, false);
        return s;
    }

    private static String data(Matcher m) {
        int d = Integer.parseInt(m.group(2)), mes = Integer.parseInt(m.group(3));
        if (d < 1 || d > 31 || mes < 1 || mes > 12) return m.group();
        String s = "dia " + (d == 1 ? "primeiro" : extenso(d, false)) + " de " + MESES[mes - 1];
        if (m.group(4) != null) {
            long ano = Long.parseLong(m.group(4));
            if (ano < 100) ano += 2000;
            s += " de " + extenso(ano, false);
        }
        return s;
    }

    /** Deixa o texto pronto para a voz neural. */
    public static String preparar(String texto) {
        if (texto == null) return "";
        String t = texto;
        // limpeza: blocos de código, links, markdown, emojis
        t = t.replaceAll("(?s)```.*?```", " ");
        t = t.replaceAll("\\[([^\\]]+)\\]\\([^)]+\\)", "$1");
        t = t.replaceAll("https?://\\S+", "o link");
        t = t.replaceAll("[*_#`>|~]", "");
        t = t.replaceAll("[\\x{1F000}-\\x{1FFFF}\\x{2600}-\\x{27BF}\\x{2B00}-\\x{2BFF}\\x{FE0F}\\x{200D}\\x{20E3}]", "");
        t = t.replaceAll("(?m)^\\s*[-•]\\s+", "");
        // abreviações (o ponto delas não pode ser lido como fim de frase)
        t = trocar(t, "\\b(sr|sra|dr|dra|prof|profa|etc|obs)\\.", m -> {
            switch (m.group(1).toLowerCase()) {
                case "sr": return "senhor";
                case "sra": return "senhora";
                case "dr": return "doutor";
                case "dra": return "doutora";
                case "prof": return "professor";
                case "profa": return "professora";
                case "etc": return "etcétera";
                default: return "observação:";
            }
        });
        // dinheiro: R$ 1.234,56
        t = trocar(t, "R\\$\\s*(\\d{1,3}(?:\\.\\d{3})+|\\d+)(?:,(\\d{1,2}))?", HopeTexto::dinheiro);
        // horas: 15:30, 15h30, 15h
        t = trocar(t, "\\b([01]?\\d|2[0-3])(?::|h)([0-5]\\d)\\b", m ->
                hora(Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2))));
        t = trocar(t, "\\b([01]?\\d|2[0-3])\\s?h(?:s|rs)?\\b", m -> hora(Integer.parseInt(m.group(1)), 0));
        // datas: 12/03 e 12/03/2026
        t = trocar(t, "(?:\\b(dia)\\s+)?\\b(\\d{1,2})/(\\d{1,2})(?:/(\\d{4}|\\d{2}))?\\b", HopeTexto::data);
        // porcentagem e graus
        t = trocar(t, "(\\d+(?:,\\d+)?)\\s*%", m -> m.group(1) + " por cento");
        t = trocar(t, "(\\d)\\s*°\\s*C?", m -> m.group(1) + " graus");
        // ordinais: 1º, 2ª
        t = trocar(t, "\\b(\\d{1,2})\\s?([ºª])", m -> {
            int n = Integer.parseInt(m.group(1));
            if (n < 1 || n > 10) return m.group();
            String s = ORDINAIS[n];
            return "ªa".contains(m.group(2)) ? s.substring(0, s.length() - 1) + "a" : s;
        });
        // unidades logo depois de número
        t = trocar(t, "(\\d)\\s?(km|kg|ml|min|cm|mm)\\b", m -> {
            String u;
            switch (m.group(2).toLowerCase()) {
                case "km": u = "quilômetros"; break;
                case "kg": u = "quilos"; break;
                case "ml": u = "mililitros"; break;
                case "min": u = "minutos"; break;
                case "cm": u = "centímetros"; break;
                default: u = "milímetros";
            }
            return m.group(1) + " " + u;
        });
        // números: 1.234,5 / 2.500 / 1.5 / 42
        t = trocar(t, "(\\d{1,3}(?:\\.\\d{3})+|\\d+),(\\d+)", m ->
                extenso(num(m.group(1)), false) + " vírgula " + decimal(m.group(2)));
        t = trocar(t, "\\b\\d{1,3}(?:\\.\\d{3})+\\b", m -> extenso(num(m.group()), false));
        t = trocar(t, "\\b(\\d+)\\.(\\d{1,2})\\b", m ->
                extenso(num(m.group(1)), false) + " vírgula " + decimal(m.group(2)));
        t = trocar(t, "\\d+(?=\\s+(\\p{L}+))|\\d+", m -> {
            if (m.group().length() > 12) return digitos(m.group());
            String depois = m.group(1) == null ? "" : m.group(1).toLowerCase();
            return extenso(num(m.group()), FEMININAS.matcher(depois).matches());
        });
        // símbolos soltos
        t = t.replace("&", " e ").replace("+", " mais ").replace("=", " igual a ");
        t = t.replaceAll("\\s[–—-]\\s", ", ");
        t = t.replaceAll("[()\\[\\]{}]", ", ");
        t = t.replaceAll("[\"“”«»]", "");
        t = t.replace("/", " ");
        t = t.replaceAll("\\s*,\\s*(,\\s*)+", ", ");
        t = t.replaceAll("\\s+([,.!?;:])", "$1");
        return t.replaceAll("\\s+", " ").trim();
    }
}
