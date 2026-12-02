"""Comandos prontos da Hope.

1. ATALHOS SEM IA: frases comuns são entendidas aqui mesmo e executadas na hora (instantâneo, sem chance de
   a IA dizer que fez sem fazer):
     "gastei 35 no almoço" · "recebi 650 do João" · "me lembra amanhã às 9 de pagar a conta"
     "anota uma dívida de 650 para o dia 7 de janeiro"
   Se a frase não se encaixar com segurança, devolve None e o pedido vai para a IA.
2. COMANDOS COMPOSTOS para a IA usar (em vez de montar peça por peça e se perder):
     criar_eventos_repetidos · copiar_dia · apagar_eventos · registrar_divida
"""
import re
import unicodedata
from datetime import date, datetime, timedelta

import db

MESES = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]
SEMANA = ["segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo"]
ABREV = {"seg": 0, "ter": 1, "qua": 2, "qui": 3, "sex": 4, "sab": 5, "dom": 6}


def norm(t):
    t = unicodedata.normalize("NFD", (t or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def _valor(txt):
    """'35', '35,50', 'r$ 1.200,00', '35.5' -> float (ou None)."""
    t = txt.replace("r$", "").replace(" ", "")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d{1,2})?", t):
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    try:
        v = float(t)
        return v if v > 0 else None
    except ValueError:
        return None


# ------------------------------------------------------------------ datas e horas em português
RE_DATA = re.compile(
    r"\b(?:(depois de amanha)|(hoje)|(amanha)|"
    r"(?:(?:na|no|nesta|neste|proxima|proximo)\s+)?(segunda|terca|quarta|quinta|sexta|sabado|domingo)(?:-feira| feira)?|"
    r"dia\s+(\d{1,2})(?:\s+de\s+(" + "|".join(MESES) + r"))?(?:\s+de\s+(\d{4}))?|"
    r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?)\b")
RE_HORA = re.compile(
    r"\b(?:as|a partir das|pelas|por volta das)?\s*(?:(meio[- ]dia)|(meia[- ]noite)|"
    r"(\d{1,2})(?:(?::|h)(\d{2}))?(?:\s*(?:h|horas?|hrs?)\b)?(?:\s+(?:da|de)\s+(manha|tarde|noite|madrugada))?)\b")


def achar_data(t, hoje=None):
    """(date, (inicio, fim)) ou (None, None)."""
    hoje = hoje or date.today()
    m = RE_DATA.search(t)
    if not m:
        return None, None
    g = m.groups()
    if g[0]:
        d = hoje + timedelta(days=2)
    elif g[1]:
        d = hoje
    elif g[2]:
        d = hoje + timedelta(days=1)
    elif g[3]:
        alvo = SEMANA.index(g[3])
        dif = (alvo - hoje.weekday()) % 7 or 7
        d = hoje + timedelta(days=dif)
    elif g[4]:
        dia = int(g[4])
        if g[5]:
            mes = MESES.index(g[5]) + 1
            ano = int(g[6]) if g[6] else hoje.year
            try:
                d = date(ano, mes, dia)
            except ValueError:
                return None, None
            if not g[6] and d < hoje:
                d = date(ano + 1, mes, dia)
        else:
            try:
                d = hoje.replace(day=dia)
            except ValueError:
                return None, None
            if d < hoje:
                m2 = hoje.month % 12 + 1
                try:
                    d = date(hoje.year + (1 if m2 == 1 else 0), m2, dia)
                except ValueError:
                    return None, None
    else:
        try:
            ano = int(g[9]) if g[9] else hoje.year
            if ano < 100:
                ano += 2000
            d = date(ano, int(g[8]), int(g[7]))
        except ValueError:
            return None, None
        if not g[9] and d < hoje:
            d = d.replace(year=d.year + 1)
    return d, m.span()


def achar_hora(t):
    """('HH:MM', (inicio, fim)) ou ('', None) — só aceita hora com 'às', 'h', ':' ou período do dia."""
    for m in RE_HORA.finditer(t):
        trecho = m.group(0).strip()
        if not trecho:
            continue
        meio_dia, meia_noite, h, mi, periodo = m.groups()
        if meio_dia:
            return "12:00", m.span()
        if meia_noite:
            return "00:00", m.span()
        if h is None:
            continue
        explicito = (trecho.startswith(("as", "a partir", "pelas", "por volta")) or mi is not None
                     or re.search(r"\d\s*(h|horas?|hrs?)\b", trecho) or periodo)
        if not explicito:
            continue
        h = int(h)
        mi = int(mi or 0)
        if periodo in ("tarde", "noite") and h < 12:
            h += 12
        if h > 23 or mi > 59:
            continue
        return f"{h:02d}:{mi:02d}", m.span()
    return "", None


# ------------------------------------------------------------------ atalhos sem IA
INICIO = re.compile(r"^\s*(?:(?:ei|oi|ola|hey|e)\s+)?(?:hope|rope|roupa)\b[\s,.!]*", re.I)
VALOR = r"(?:r\$\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*(?:reais|conto|pila|real)?"


def _limpa(texto):
    """(t, o): t sem acento/minúsculo para entender; o igual, mas com acentos (mesmas posições)."""
    o = unicodedata.normalize("NFC", texto or "").lower().strip()
    t = norm(o)
    if len(t) != len(o):  # algum caractere estranho mudou o tamanho: usa sem acento mesmo
        o = t
    m = INICIO.match(t)
    if m:
        t, o = t[m.end():], o[m.end():]
    fim = re.search(r"[\s.!]*$", t).start()
    return t[:fim].strip(), o[:fim].strip()


def _o(o, m, g):
    """Trecho do texto original correspondente ao grupo g da busca m (feita no texto sem acento)."""
    if m.group(g) is None:
        return ""
    a, b = m.span(g)
    return o[a:b]


def tentar(texto, hoje=None):
    """Tenta resolver sem IA. Devolve (resposta, rotulo) ou None."""
    t, o = _limpa(texto)
    # _limpa tira espaços das pontas igual nos dois; alinha o começo
    if len(o) != len(t):
        o = t
    if not t or "?" in texto or re.search(r"\b(nao|errado|cancela|apaga|corrig|muda)\b", t):
        return None
    hoje = hoje or date.today()
    # gasto: "gastei 35 no almoço"
    m = re.fullmatch(r"(?:eu\s+)?(gastei|paguei|comprei)\s+" + VALOR +
                     r"(?:\s+(?:no|na|nos|nas|em|de|do|da|com|pra|para|pro|num|numa)\s+(.+))?", t)
    if m:
        v = _valor(m.group(2))
        if not v:
            return None
        desc = _o(o, m, 3).strip()
        if re.search(r"\b(divida|parcel|emprest)", norm(desc)):
            return None
        cat = categoria_falada(desc) if desc else "Outros"
        import captura
        ja = captura.ja_capturada("saida", v)
        if ja:
            return (f"Esse de {_brl(v)} eu já tinha anotado pelo aviso do banco ({ja['descricao']}). "
                    "Não lancei de novo.", "já estava anotado")
        db.registrar_transacao("saida", v, cat, _titulo(desc) or "Gasto")
        return f"Anotei o gasto de {_brl(v)}" + (f" em {_titulo(desc)}" if desc else "") + f", na categoria {cat}.", \
            "transação registrada"
    # ganho: "recebi 650 do João"
    m = re.fullmatch(r"(?:eu\s+)?(recebi|ganhei)\s+" + VALOR + r"(?:\s+(?:de|do|da|pelo|pela|com|no|na)\s+(.+))?", t)
    if m:
        v = _valor(m.group(2))
        if not v:
            return None
        desc = _o(o, m, 3).strip()
        if re.search(r"\b(emprest|divida)", norm(desc)):
            return None
        cat = "Salário" if re.search(r"salario", norm(desc)) else "Outros"
        db.registrar_transacao("entrada", v, cat, _titulo(desc) or "Entrada")
        return f"Anotei a entrada de {_brl(v)}" + (f" ({_titulo(desc)})" if desc else "") + ".", "transação registrada"
    # dívida: "anota uma dívida de 650 para o dia 7 de janeiro"
    m = re.fullmatch(r"(?:anota|anote|registra|registre|coloca|coloque|lanca|lance|marca|marque)?\s*(?:uma\s+)?"
                     r"divida\s+de\s+" + VALOR + r"(.*)", t)
    if m:
        v = _valor(m.group(1))
        resto = m.group(2)
        d, sp = achar_data(resto, hoje)
        if not v or not d:
            return None
        sem_data = resto[:sp[0]] + resto[sp[1]:]
        quem = re.search(r"\b(?:com|pro|pra|para o|para a|do|da)\s+([a-z]+)\b", sem_data)
        desc = "Dívida" + (f" ({quem.group(1).capitalize()})" if quem and quem.group(1) not in ("dia", "mes") else "")
        db.registrar_transacao("saida", v, "Outros", desc, d.isoformat(), pago=False)
        return f"Anotei a dívida de {_brl(v)} para {d:%d/%m/%Y}, em contas a pagar.", "transação registrada"
    # lembrete: "me lembra amanhã às 9 de pagar a conta"
    m = re.match(r"(?:me\s+)?(?:lembra|lembre|lembrar)(?:-me|\s+me)?\s+(?:de\s+|que\s+|do\s+|da\s+)?(.+)", t)
    if m:
        corpo, corpo_o = m.group(1), _o(o, m, 1)
        d, td = achar_data(corpo, hoje)
        h, th = achar_hora(corpo)
        if not d and not h:
            return None  # sem quando: deixa a IA perguntar
        # tira a data e a hora do texto ORIGINAL (mesmas posições), sobrando "o que" lembrar
        cortes = sorted([x for x in (td, th) if x], reverse=True)
        titulo_t, titulo = corpo, corpo_o
        for a, b in cortes:
            titulo_t, titulo = titulo_t[:a] + " " + titulo_t[b:], titulo[:a] + " " + titulo[b:]
        for padrao in (r"\b(as|a partir das|pelas|por volta das)\b", r"^\s*(de|que|do|da)\s+",
                       r"\s+(de|que|do|da)\s*$"):
            while True:
                mm = re.search(padrao, titulo_t)
                if not mm:
                    break
                a, b = mm.span()
                titulo_t, titulo = titulo_t[:a] + " " + titulo_t[b:], titulo[:a] + " " + titulo[b:]
        titulo = re.sub(r"\s+", " ", titulo).strip(" ,.")
        if len(titulo) < 3:
            return None
        if not d:
            agora = datetime.now().strftime("%H:%M")
            d = hoje if h > agora else hoje + timedelta(days=1)
        db.criar_tarefa(_titulo(titulo), d.isoformat(), h)
        quando = "hoje" if d == hoje else ("amanhã" if d == hoje + timedelta(days=1) else f"dia {d:%d/%m}")
        return f"Combinado: vou te lembrar {quando}" + (f" às {h}" if h else "") + f" de {titulo}.", "tarefa criada"
    return None


# palavras do dia a dia (o classificador da captura só conhece nomes de lojas)
CAT_FALADA = [
    ("Alimentação", r"almo[cç]o|janta|jantar|caf[eé] da manh[aã]|lanche|comida|marmita|pastel|pizza|hamb[uú]rguer|"
                    r"restaurante|delivery|ifood|sorvete|a[cç]a[ií]|padaria|p[aã]o"),
    ("Mercado", r"mercado|feira|compras do m[eê]s|hortifruti|a[cç]ougue"),
    ("Transporte", r"uber|99|t[aá]xi|gasolina|combust[ií]vel|[oô]nibus|metr[oô]|passagem|estacionamento|ped[aá]gio"),
    ("Moradia", r"aluguel|condom[ií]nio|reforma|m[oó]veis?"),
    ("Contas", r"luz|energia|[aá]gua|internet|celular|telefone|g[aá]s|iptu|ipva"),
    ("Saúde", r"rem[eé]dio|farm[aá]cia|consulta|m[eé]dico|dentista|exame|academia|plano de sa[uú]de"),
    ("Lazer", r"cinema|show|festa|bar|cerveja|balada|jogo|viagem|passeio"),
    ("Educação", r"curso|escola|faculdade|livro|material escolar|mensalidade"),
    ("Pets", r"ra[cç][aã]o|pet|veterin[aá]rio|cachorro|gato"),
    ("Compras", r"roupa|t[eê]nis|sapato|presente|eletr[oô]nico"),
]


def categoria_falada(desc):
    d = " " + (desc or "").lower() + " "
    for cat, padrao in CAT_FALADA:
        if cat in db.CATEGORIAS_SAIDA and re.search(r"(?<![a-zà-ú])(" + padrao + r")", d):
            return cat
    import captura
    return captura.categoria(desc or "")


def _titulo(t):
    t = (t or "").strip()
    return t[:1].upper() + t[1:] if t else t


def _brl(v):
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ------------------------------------------------------------------ comandos compostos (ferramentas da IA)
def _dias(dias):
    """'uteis' | 'todos' | 'fim_de_semana' | 'seg,qua,sex' -> conjunto de weekday()."""
    d = norm(dias or "uteis").replace(" ", "")
    if d in ("uteis", "diasuteis", "semana"):
        return {0, 1, 2, 3, 4}
    if d in ("todos", "todososdias", "diario"):
        return set(range(7))
    if d in ("fimdesemana", "fim_de_semana", "fds"):
        return {5, 6}
    saida = set()
    for p in re.split(r"[,;/]+", d):
        if p[:3] in ABREV:
            saida.add(ABREV[p[:3]])
    return saida or {0, 1, 2, 3, 4}


def _datas(de, ate, dias):
    ini = date.fromisoformat(de)
    fim = date.fromisoformat(ate)
    if (fim - ini).days > 400:
        fim = ini + timedelta(days=400)
    ws = _dias(dias)
    d = ini
    while d <= fim:
        if d.weekday() in ws:
            yield d
        d += timedelta(days=1)


def _existe(titulo, data, hora):
    return bool(db._q("SELECT id FROM eventos WHERE lower(titulo)=lower(?) AND data=? AND hora_ini=?",
                      (titulo, data, hora or "")))


def hora_ok(h):
    """'7' | '7h' | '07:00' | '7:30' | 'meio-dia' | '13h30' -> 'HH:MM' (ou '' se não der para entender)."""
    t = norm(str(h or "")).strip()
    if not t:
        return ""
    if re.search(r"meio[- ]?dia", t):
        return "12:00"
    if re.search(r"meia[- ]?noite", t):
        return "00:00"
    m = re.search(r"(\d{1,2})\s*(?:[:h]\s*(\d{2}))?", t)
    if not m:
        return ""
    hh, mm = int(m.group(1)), int(m.group(2) or 0)
    if re.search(r"tarde|noite", t) and hh < 12:
        hh += 12
    return f"{hh:02d}:{mm:02d}" if hh < 24 and mm < 60 else ""


def criar_eventos_repetidos(titulo, hora_ini="", hora_fim="", dias="uteis", de="", ate="", local=""):
    hora_ini, hora_fim = hora_ok(hora_ini), hora_ok(hora_fim)
    if not hora_ini:
        return {"ok": False, "erro": "faltou o horário: passe hora_ini (e hora_fim) no formato HH:MM, ex. "
                                     "hora_ini='07:00', hora_fim='12:00'. Esta ferramenta aceita horário, sim."}
    de = de or db.hoje()
    ate = ate or (date.fromisoformat(de) + timedelta(days=30)).isoformat()
    n = 0
    for d in _datas(de, ate, dias):
        if not _existe(titulo, d.isoformat(), hora_ini):
            db.criar_evento(titulo, d.isoformat(), hora_ini, hora_fim, local)
            n += 1
    return {"ok": True, "criados": n, "de": de, "ate": ate}


def copiar_dia(origem, de, ate, dias="todos"):
    """Copia todos os compromissos do dia 'origem' para cada dia do intervalo (pulando os que já existem)."""
    eventos = db.eventos_entre(origem, origem)
    if not eventos:
        return {"ok": False, "erro": f"não há compromissos no dia {origem} para copiar"}
    n = 0
    for d in _datas(de, ate, dias):
        if d.isoformat() == origem:
            continue
        for e in eventos:
            if not _existe(e["titulo"], d.isoformat(), e["hora_ini"]):
                db.criar_evento(e["titulo"], d.isoformat(), e["hora_ini"], e["hora_fim"], e["local"], e["notas"])
                n += 1
    return {"ok": True, "copiados": n, "modelo": [f"{e['hora_ini']}-{e['hora_fim']} {e['titulo']}" for e in eventos]}


def apagar_eventos(de, ate, titulo=""):
    evs = db.eventos_entre(de, ate)
    if titulo:
        evs = [e for e in evs if norm(titulo) in norm(e["titulo"])]
    _lixeira("eventos", evs)
    for e in evs:
        db.apagar_evento(e["id"])
    return {"ok": True, "apagados": len(evs), "aviso": "dá para desfazer com restaurar_apagados"}


def _lixeira(tabela, linhas):
    """Guarda o que foi apagado em massa (a última exclusão) para poder desfazer."""
    import json
    if linhas:
        db.set_cfg("lixeira", json.dumps({"tabela": tabela, "linhas": linhas, "quando": db.agora()},
                                         ensure_ascii=False, default=str))


def restaurar_apagados():
    import json
    try:
        lx = json.loads(db.cfg("lixeira", "") or "{}")
    except ValueError:
        lx = {}
    if not lx.get("linhas"):
        return {"ok": False, "erro": "não tem nada na lixeira para desfazer"}
    n = 0
    if lx["tabela"] == "eventos":
        for e in lx["linhas"]:
            if not _existe(e["titulo"], e["data"], e["hora_ini"]):
                db.criar_evento(e["titulo"], e["data"], e["hora_ini"], e["hora_fim"], e["local"], e["notas"])
                n += 1
    db.set_cfg("lixeira", "")
    return {"ok": True, "restaurados": n, "apagados_em": lx.get("quando")}


def registrar_divida(valor, vencimento, descricao="Dívida", credor=""):
    desc = descricao + (f" ({credor})" if credor else "")
    tid = db.registrar_transacao("saida", float(valor), "Outros", desc, vencimento, pago=False)
    return {"ok": True, "id": tid, "feito": f"conta a pagar de {_brl(float(valor))} para {vencimento}"}
