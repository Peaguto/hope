"""Captura automática de gastos a partir das notificações do celular.

Lê o aviso da Carteira do Google (compra no cartão) e os avisos de Pix/compra dos bancos,
tira valor, estabelecimento e categoria e registra no financeiro.

No Android quem entrega as notificações é um serviço nativo (fase 2). No PC dá para testar
colando o texto de uma notificação em Ajustes > Captura de gastos.
Tudo é lido aqui no aparelho com regras simples; nada é enviado para a IA.
"""
import hashlib
import re
from datetime import datetime, timedelta

import db

# apps cujas notificações a Hope lê (nome amigável)
APPS = {
    "com.google.android.apps.walletnfcrel": "Carteira do Google",
    "com.nu.production": "Nubank",
    "br.com.intermedium": "Inter",
    "com.itau": "Itaú",
    "com.itau.iti": "iti",
    "br.com.bradesco": "Bradesco",
    "com.bradesco.next": "next",
    "com.santander.app": "Santander",
    "br.com.bb.android": "Banco do Brasil",
    "br.com.gabba.Caixa": "Caixa",
    "br.gov.caixa.tem": "Caixa Tem",
    "com.c6bank.app": "C6 Bank",
    "com.picpay": "PicPay",
    "com.mercadopago.wallet": "Mercado Pago",
    "br.com.original.bank": "Original",
    "com.neon": "Neon",
    "br.com.neon": "Neon",
    "br.com.neoncart.neoncart": "Neon",
    "br.com.bancopan.cartoes": "Banco Pan",
    "br.com.bancopan.app": "Banco Pan",
    "com.picpay.business": "PicPay Empresas",
    "br.com.movilepay.banking.application": "iFood Pago",
    "br.com.Inter.CDPro": "Inter",
    "com.nu.production.empresas": "Nubank PJ",
    "com.mercadopago.point": "Mercado Pago",
    "br.com.stone": "Stone",
    "com.infinitepay.app": "InfinitePay",
    "br.com.agibank.mobile": "Agibank",
    "com.bs2.app": "BS2",
    "br.com.digio": "digio",
    "com.samsung.android.spay": "Samsung Wallet",
    "com.pagseguro.pagbank": "PagBank",
    "br.com.uol.ps.myaccount": "PagBank",
    "com.btg.pactual.banking": "BTG",
    "br.com.xp.carteira": "XP",
    "com.sicredi.app": "Sicredi",
    "br.com.sicoob.sicoobnet": "Sicoob",
    "com.willbank": "Will Bank",
}

VALOR = re.compile(r"R\$\s?(-?\d{1,3}(?:\.\d{3})*,\d{2}|\d+(?:,\d{2})?)")
# não é movimentação, nunca (compra negada, código de segurança...)
NEGADA = re.compile(r"recusad|negad|n[ãa]o (?:foi )?(?:aprovad|autorizad|conclu[íi]d|realizad|efetuad)|cancelad|"
                    r"bloquead|c[óo]digo|senha|token|tentativa", re.I)
# propaganda/lembrete: ignora, A MENOS que o aviso diga claramente que o dinheiro mexeu
IGNORAR = re.compile(r"fatura|vence|vencimento|boleto gerado|agendad|cashback|oferta|promo|empr[ée]stimo|"
                     r"investi|rendeu|rendimento|rende mais|saiba mais|aproveite|ganhe|cr[ée]dito pr[ée]-aprovado|"
                     r"limite (?:extra|aumentou|maior)", re.I)
# frase que só aparece quando o dinheiro mexeu de verdade (vale também para apps fora da lista)
FORTE = re.compile(r"compra (?:no (?:d[ée]bito|cr[ée]dito) )?(?:de R\$ ?[\d.,]+ )?(?:foi )?aprovad|"
                   r"compra aprovad|pix (?:recebido|enviado|realizado|efetuado|feito)|recebeu (?:um |uma )?(?:pix|"
                   r"transfer|ted|doc|dep[óo]sito|R\$)|transfer[êe]ncia (?:recebida|enviada|realizada|efetuada)|"
                   r"enviou (?:um )?pix|voc[êe] (?:pagou|enviou|transferiu|recebeu)|pagamento (?:realizado|efetuado|"
                   r"aprovado|confirmado)|d[ée]bito (?:autom[áa]tico )?(?:realizado|efetuado)|caiu na (?:sua )?conta|"
                   r"saque (?:realizado|efetuado)|te (?:enviou|mandou|pagou)|dep[óo]sito (?:recebido|realizado)|"
                   r"estorno|reembolso", re.I)
# trechos que atrapalham (limite/saldo disponível têm outro R$ que não é a compra; "toque para..." não é nome)
RUIDO = re.compile(r"(?:(?:seu )?(?:limite|saldo) (?:dispon[íi]vel|atual)[^.!\n]*)|(?:toque|clique|abra|acesse) "
                   r"(?:aqui |no app )?(?:para|pra)[^.!\n]*|saiba mais[^.!\n]*|ver detalhes[^.!\n]*", re.I)
ENTRADA = re.compile(r"recebeu|recebid[oa]|caiu na (?:sua )?conta|cr[ée]dito em conta|dep[óo]sito recebido|"
                     r"estorno|reembolso|devolu[çc][ãa]o|te (?:enviou|mandou|pagou|transferiu)|"
                     r"enviou (?:um )?pix para voc[êe]|transferiu para voc[êe]|entrou na (?:sua )?conta|"
                     r"chegou (?:um )?pix", re.I)
PIX = re.compile(r"\bpix\b|transfer[êe]ncia", re.I)
SAIDA = re.compile(r"compra|aprovad|pagamento|pagou|enviad[oa]|enviou|transferiu|d[ée]bito|saque|"
                   r"voc[êe] (?:fez|realizou)|realizad[oa]", re.I)

CATEGORIAS = [
    ("Alimentação", r"ifood|rappi|restaurante|lanchonete|padaria|panificadora|pizz|burger|lanche|"
                    r"mcdonald|bk |burguer|subway|outback|sushi|churras|bar |boteco|cafe|café|starbucks|"
                    r"a[çc]a[íi]|sorvet|doceria|confeitaria|habib|giraffas|spoleto|coco bambu"),
    ("Mercado", r"mercado|supermerc|atacad|assa[íi]|carrefour|p[ãa]o de a[çc]ucar|hortifruti|"
                r"sacol[ãa]o|quitanda|zaffari|savegnago|condor|angeloni|minimercado|hipermerc"),
    ("Transporte", r"uber|99 ?app|99 ?pop|99taxi|cabify|posto|shell|ipiranga|petrobras|br mania|"
                   r"combust|estacionament|ped[áa]gio|sem parar|conectcar|metr[ôo]|bilhete|[ôo]nibus|recarga bu"),
    ("Saúde", r"farm[áa]cia|drogaria|droga ?raia|drogasil|pague menos|panvel|hospital|cl[íi]nica|"
              r"laborat|m[ée]dic|odonto|dentist|unimed|hapvida|amil"),
    ("Assinaturas", r"netflix|spotify|youtube|prime video|amazon prime|disney|hbo|max\.com|globoplay|"
                    r"deezer|apple\.com|icloud|google one|google storage|chatgpt|openai|adobe|canva|"
                    r"microsoft|xbox|playstation|psn|steam|crunchyroll|paramount|star\+|claude|anthropic"),
    ("Contas", r"enel|sabesp|cemig|copel|light|celesc|energia|[áa]gua|saneamento|g[áa]s|comg[áa]s|"
               r"vivo|claro|tim |oi |internet|net |telefon|condom[íi]nio|iptu|ipva|detran"),
    ("Compras", r"amazon|mercado ?livre|mercadolivre|shopee|shein|aliexpress|magalu|magazine|americanas|"
                r"casas bahia|kabum|renner|riachuelo|c&a|zara|centauro|netshoes|decathlon|leroy|"
                r"tok ?stok|ikea|lojas|shopping"),
    ("Lazer", r"cinema|cinemark|ingresso|sympla|eventim|teatro|show|parque|bilheteria|game|"
              r"clube|academia|smart ?fit|bluefit|viagem|hotel|airbnb|booking|decolar|latam|gol |azul "),
    ("Educação", r"escola|faculdade|universidade|curso|udemy|alura|hotmart|livraria|saraiva|kindle"),
    ("Pets", r"pet|petz|cobasi|veterin|ra[çc][ãa]o"),
]


def _num(txt):
    return float(txt.replace(".", "").replace(",", "."))


def categoria(descricao):
    d = " " + descricao.lower() + " "
    for cat, padrao in CATEGORIAS:
        if re.search(padrao, d):
            return cat
    return "Outros"


def _limpa_nome(s):
    s = re.sub(r"\s+", " ", s or "").strip(" .:-–•*")
    s = re.sub(r"(?i)\b(?:no|na|em|para|pra|de)\s*$", "", s).strip()
    return s[:60]


RUIM = re.compile(r"cart[ãa]o|final \d|conta|aprovad|compra|seu |sua |valor|pix|transfer|voc[êe]|"
                  r"visualizar|pagamento|detalhes|toque|clique|app\b|aplicativo|banco", re.I)
# "Fulano enviou um Pix para você" / "Fulano te enviou R$ 50" / "Pix recebido de Fulano"
REMETENTE = [re.compile(r"^\s*(.+?)\s+(?:te\s+)?(?:enviou|mandou|transferiu|pagou)\b", re.I),
             re.compile(r"(?:pix|transfer[êe]ncia|ted|dep[óo]sito)\s+(?:recebid[oa]\s+)?(?:de|do|da)\s+(?!R\$)"
                        r"(.+?)(?=\s+(?:no valor|de R\$|foi|caiu|às|as \d|em \d)|[.,!;:]|$)", re.I),
             re.compile(r"R\$\s?[\d.,]+\s+(?:de|do|da)\s+(.+?)(?=\s+(?:caiu|foi|às|as \d|em \d|na sua)|[.,!;:]|$)",
                        re.I)]


def _estabelecimento(titulo, texto, eh_carteira, entrada=False):
    # Carteira do Google: título = estabelecimento; texto = "R$ 35,00 com Nubank •••• 1234"
    if eh_carteira and titulo and not VALOR.search(titulo):
        return _limpa_nome(titulo)
    titulo, texto = RUIDO.sub(" ", titulo or ""), RUIDO.sub(" ", texto or "")
    if entrada:
        for rx in REMETENTE:
            for parte in (titulo, texto):
                m = rx.search(parte)
                if m:
                    nome = _limpa_nome(m.group(1))
                    if nome and len(nome) > 1 and not VALOR.search(nome) and not RUIM.search(nome):
                        return nome
    t = texto if VALOR.search(texto) else f"{titulo} {texto}"
    fim = (r"(?=\s+(?:para o|pra o|no cart|com o|com cart|com final|com seu|com sua|com saldo|usando|"
           r"foi|às|as \d|via|no valor|em \d|aprovad|realizad|efetuad|confirmad)|[.,!;]|$)")
    for padrao in [r"\bem\s+(?!\d)(.+?)" + fim,
                   r"\b(?:para|pra)\s+(.+?)" + fim,
                   r"\bde\s+(?!R\$)(.+?)" + fim,
                   r"\bno\s+(?!valor|cart)(.+?)" + fim]:
        for m in re.finditer(padrao, t, re.I):
            nome = _limpa_nome(re.sub(r"\s+\d+$", "", m.group(1)))
            if nome and len(nome) > 1 and not VALOR.search(nome) and not RUIM.search(nome):
                return nome
    return ""


def interpretar(pacote, titulo, texto):
    """Devolve dict da transação ou None se o aviso não for uma movimentação."""
    titulo, texto = (titulo or "").strip(), (texto or "").strip()
    tudo = f"{titulo} {texto}"
    if NEGADA.search(tudo) or (IGNORAR.search(tudo) and not FORTE.search(tudo)):
        return None
    m = VALOR.search(RUIDO.sub(" ", tudo))  # o valor da compra, não o do limite/saldo disponível
    if not m:
        return None
    valor = abs(_num(m.group(1)))
    if valor <= 0:
        return None
    eh_carteira = pacote == "com.google.android.apps.walletnfcrel"
    pix = bool(PIX.search(tudo))
    if ENTRADA.search(tudo):
        tipo = "entrada"
    elif eh_carteira or SAIDA.search(tudo):
        tipo = "saida"
    else:
        return None
    nome = _estabelecimento(titulo, texto, eh_carteira, tipo == "entrada")
    if tipo == "entrada":
        cat = "Outros"
        desc = ("Pix de " if pix else "Recebido de ") + nome if nome else ("Pix recebido" if pix else "Recebido")
    else:
        cat = categoria(nome or tudo)
        desc = (("Pix para " + nome) if nome else "Pix enviado") if pix else (nome or "Compra no cartão")
    return {"tipo": tipo, "valor": valor, "categoria": cat, "descricao": desc,
            "meio": "pix" if pix else ("conta" if tipo == "entrada" else "cartao"), "origem": APPS.get(pacote, pacote or "manual"),
            "data": datetime.now().date().isoformat()}


def ativa():
    return db.cfg("captura_ativa", "1") == "1"


def modo():
    """auto = registra direto; confirmar = fica esperando você aprovar em Finanças."""
    return db.cfg("captura_modo", "auto")


def receber(pacote, titulo, texto, quando=None):
    """Ponto de entrada: chamado para cada notificação. Devolve o registro da captura ou None."""
    if not ativa():
        return None
    if pacote and pacote not in APPS and db.cfg("captura_todos", "0") != "1":
        # app que não está na lista (banco novo, carteira digital): só aceita se o aviso for claramente dinheiro
        if pacote in MENSAGENS or not FORTE.search(f"{titulo} {texto}"):
            return None
    t = interpretar(pacote, titulo, texto)
    if not t:
        return None
    quando = quando or datetime.now()
    t["data"] = quando.date().isoformat()
    # o Android às vezes repete a mesma notificação: ignora repetidas em 10 minutos
    chave = hashlib.sha1(f"{pacote}|{titulo}|{texto}".encode()).hexdigest()
    lim = (quando - timedelta(minutes=10)).isoformat(timespec="seconds")
    if db._q("SELECT 1 FROM capturas WHERE hash=? AND quando>=?", (chave, lim)):
        return None
    status = "registrado" if modo() == "auto" else "pendente"
    # a mesma compra avisada por dois apps (Carteira do Google + banco): é uma só
    tid = None
    if duplicada(pacote, t, quando):
        status = "duplicado"
    elif status == "registrado":
        manual = _manual_igual(t, quando)
        if manual:
            # você já tinha anotado na mão (ou pediu pra Hope): liga o aviso a esse lançamento
            status, tid = "duplicado", manual["id"]
    if status == "registrado" and tid is None:
        tid = db.registrar_transacao(t["tipo"], t["valor"], t["categoria"], t["descricao"], t["data"])
    cid = db._x("INSERT INTO capturas (hash,quando,pacote,titulo,texto,tipo,valor,categoria,descricao,meio,status,"
                "transacao_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (chave, quando.isoformat(timespec="seconds"), pacote, titulo, texto, t["tipo"], t["valor"],
                 t["categoria"], t["descricao"], t["meio"], status, tid))
    return dict(t, id=cid, status=status, transacao_id=tid)


FILA = "hope_notificacoes.jsonl"          # escrita pelo HopeNotificationListener.java
ARQ_PACOTES = "hope_pacotes.txt"          # quais apps o leitor nativo deve guardar


def _palavras(s):
    s = re.sub(r"[^a-zà-ú0-9 ]", " ", (s or "").lower())
    return {p for p in s.split() if len(p) >= 4 and p not in ("compra", "pagamento", "cartao", "cartão", "debito",
                                                               "débito", "credito", "crédito", "final", "aprovada")}


def duplicada(pacote, t, quando):
    """Já anotei esse mesmo gasto vindo de OUTRO app? Mesmo tipo e valor em até 30 min, ou até 3 h se o nome
    da loja bate (alguns bancos avisam o débito bem depois). Devolve a captura original ou None."""
    ini = (quando - timedelta(hours=3)).isoformat(timespec="seconds")
    fim = (quando + timedelta(minutes=5)).isoformat(timespec="seconds")
    candidatas = db._q("SELECT * FROM capturas WHERE tipo=? AND abs(valor-?)<0.01 AND quando BETWEEN ? AND ? "
                       "AND status IN ('registrado','pendente') AND pacote<>?",
                       (t["tipo"], t["valor"], ini, fim, pacote or ""))
    nomes = _palavras(t.get("descricao", ""))
    for c in candidatas:
        try:
            minutos = abs((quando - datetime.fromisoformat(c["quando"])).total_seconds()) / 60
        except ValueError:
            continue
        if minutos <= 30 or (nomes & _palavras(c["descricao"] + " " + (c["texto"] or ""))):
            return c
    return None


MENSAGENS = {"com.whatsapp", "com.whatsapp.w4b", "org.telegram.messenger", "com.instagram.android",
             "com.facebook.orca", "com.google.android.apps.messaging", "com.android.mms", "com.google.android.gm",
             "com.microsoft.office.outlook", "com.discord", "com.zhiliaoapp.musically", "com.twitter.android",
             "com.snapchat.android", "br.pessoal.hope"}


def _manual_igual(t, quando):
    """Lançamento feito na mão (sem aviso de banco ligado) com o mesmo tipo e valor, de ontem para cá."""
    ini = (quando.date() - timedelta(days=1)).isoformat()
    r = db._q("SELECT * FROM transacoes WHERE tipo=? AND abs(valor-?)<0.01 AND data BETWEEN ? AND ? AND pago=1 "
              "AND id NOT IN (SELECT transacao_id FROM capturas WHERE transacao_id IS NOT NULL) "
              "ORDER BY id DESC LIMIT 1", (t["tipo"], t["valor"], ini, quando.date().isoformat()))
    return r[0] if r else None


def ja_capturada(tipo, valor, horas=24):
    """O banco já avisou esse valor e a Hope já anotou? (para não lançar de novo quando você pede)"""
    try:
        valor = abs(float(valor))
    except (TypeError, ValueError):
        return None
    tipo = "entrada" if str(tipo).lower().startswith("e") else "saida"
    ini = (datetime.now() - timedelta(hours=horas)).isoformat(timespec="seconds")
    r = db._q("SELECT c.* FROM capturas c JOIN transacoes t ON t.id=c.transacao_id WHERE c.tipo=? "
              "AND abs(c.valor-?)<0.01 AND c.quando>=? AND c.status='registrado' ORDER BY c.quando DESC LIMIT 1",
              (tipo, valor, ini))
    return r[0] if r else None


def duplicados_existentes(dias=30):
    """Pares que já entraram em dobro (de antes desta checagem): mesmo valor e tipo, apps diferentes, até 3 h."""
    ini = (datetime.now() - timedelta(days=dias)).isoformat(timespec="seconds")
    cs = db._q("SELECT * FROM capturas WHERE status='registrado' AND quando>=? ORDER BY quando", (ini,))
    pares = []
    usados = set()
    for i, a in enumerate(cs):
        for b in cs[i + 1:]:
            if a["id"] in usados or b["id"] in usados or a["pacote"] == b["pacote"]:
                continue
            if a["tipo"] != b["tipo"] or abs(a["valor"] - b["valor"]) >= 0.01:
                continue
            try:
                minutos = (datetime.fromisoformat(b["quando"]) - datetime.fromisoformat(a["quando"])).total_seconds() / 60
            except ValueError:
                continue
            if minutos <= 30 or (minutos <= 180 and _palavras(a["descricao"]) & _palavras(b["descricao"])):
                pares.append((a, b))
                usados.update((a["id"], b["id"]))
    return pares


def escrever_pacotes(pasta):
    """Diz ao leitor nativo quais apps observar (só bancos/Carteira; '*' = todos)."""
    import os
    # "?" = também aceitar avisos com R$ de apps fora da lista (o Python decide se é dinheiro de verdade)
    lista = ["*"] if db.cfg("captura_todos", "0") == "1" else sorted(APPS) + ["?"]
    if not ativa():
        lista = ["nenhum"]
    caminho = os.path.join(pasta, ARQ_PACOTES)
    novo = "\n".join(lista) + "\n"
    try:
        with open(caminho, encoding="utf-8") as f:
            if f.read() == novo:
                return
    except OSError:
        pass
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(novo)


def processar_fila(pasta, ao_registrar=None):
    """Lê os avisos guardados pelo leitor nativo. ao_registrar(captura) para cada lançamento."""
    import json
    import os
    caminho = os.path.join(pasta, FILA)
    if not os.path.exists(caminho):
        return []
    tmp = caminho + f".{os.getpid()}"
    try:
        os.replace(caminho, tmp)  # atômico: novos avisos vão para um arquivo novo
    except OSError:
        return []
    feitas = []
    with open(tmp, encoding="utf-8", errors="replace") as f:
        for linha in f:
            try:
                n = json.loads(linha)
                quando = datetime.fromtimestamp(n.get("quando", 0) / 1000) if n.get("quando") else None
                r = receber(n.get("pacote", ""), n.get("titulo", ""), n.get("texto", ""), quando)
                if r:
                    feitas.append(r)
                    if ao_registrar:
                        ao_registrar(r)
            except Exception:
                continue
    os.remove(tmp)
    return feitas


def frase_aviso(r):
    """Título e texto da notificação "Hope anotou" (sem depender do Kivy: roda no serviço)."""
    v = f"{r['valor']:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    acao = "Hope anotou" if r["status"] == "registrado" else "Hope: confirme este lançamento"
    sinal = "+" if r["tipo"] == "entrada" else "-"
    return acao, f"{r['descricao']} · {sinal}R$ {v} · {r['categoria']}"


def frase_falada(r):
    """(completa, discreta) para a Hope falar sozinha: no fone diz o valor; no som aberto, não."""
    v = f"{r['valor']:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    pix = (r.get("meio") or "").lower() == "pix"
    oque = "o Pix" if pix else ("a entrada" if r["tipo"] == "entrada" else "a compra")
    if r["status"] == "registrado":
        return (f"Anotei {oque} de R$ {v} em {r['descricao']}, na categoria {r['categoria']}.",
                f"Anotei {'um Pix' if pix else 'uma compra'} nas suas finanças.")
    return (f"Peguei {oque} de R$ {v} em {r['descricao']}. Confirma depois nas finanças?",
            "Tem um lançamento novo esperando sua confirmação nas finanças.")


def pendentes():
    return db._q("SELECT * FROM capturas WHERE status='pendente' ORDER BY quando DESC")


def recentes(n=20):
    return db._q("SELECT * FROM capturas ORDER BY quando DESC LIMIT ?", (n,))


def aprovar(cid, categoria_=None, descricao=None):
    c = db._q("SELECT * FROM capturas WHERE id=?", (cid,))
    if not c or c[0]["status"] != "pendente":
        return
    c = c[0]
    tid = db.registrar_transacao(c["tipo"], c["valor"], categoria_ or c["categoria"], descricao or c["descricao"],
                                 c["quando"][:10])
    db._x("UPDATE capturas SET status='registrado', transacao_id=? WHERE id=?", (tid, cid))


def ignorar(cid):
    c = db._q("SELECT * FROM capturas WHERE id=?", (cid,))
    if c and c[0]["transacao_id"]:
        db.apagar_transacao(c[0]["transacao_id"])
    db._x("UPDATE capturas SET status='ignorado', transacao_id=NULL WHERE id=?", (cid,))
