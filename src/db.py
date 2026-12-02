"""Banco local (SQLite) do Hope. Tudo fica no aparelho.

Cada módulo tem funções simples que devolvem dicts, usadas pelas telas e pelas
ferramentas da IA (ia.py), então a Hope mexe exatamente nos mesmos dados que você.
"""
import json
import os
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta

_lock = threading.RLock()
_con = None

ESQUEMA = """
CREATE TABLE IF NOT EXISTS config (chave TEXT PRIMARY KEY, valor TEXT);

CREATE TABLE IF NOT EXISTS tarefas (
  id INTEGER PRIMARY KEY, titulo TEXT NOT NULL, notas TEXT DEFAULT '',
  prazo TEXT DEFAULT '', hora TEXT DEFAULT '', prioridade INTEGER DEFAULT 1,
  projeto TEXT DEFAULT '', repetir TEXT DEFAULT '', feita INTEGER DEFAULT 0,
  feita_em TEXT DEFAULT '', criada_em TEXT);

CREATE TABLE IF NOT EXISTS eventos (
  id INTEGER PRIMARY KEY, titulo TEXT NOT NULL, data TEXT NOT NULL,
  hora_ini TEXT DEFAULT '', hora_fim TEXT DEFAULT '', local TEXT DEFAULT '',
  notas TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS transacoes (
  id INTEGER PRIMARY KEY, tipo TEXT NOT NULL, valor REAL NOT NULL,
  categoria TEXT DEFAULT 'Outros', descricao TEXT DEFAULT '', data TEXT NOT NULL,
  pago INTEGER DEFAULT 1, conta TEXT DEFAULT 'Principal');

CREATE TABLE IF NOT EXISTS orcamentos (categoria TEXT PRIMARY KEY, limite REAL);

CREATE TABLE IF NOT EXISTS habitos (
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL, icone TEXT DEFAULT '',
  meta_semana INTEGER DEFAULT 7, ativo INTEGER DEFAULT 1, criado_em TEXT);
CREATE TABLE IF NOT EXISTS habito_check (habito_id INTEGER, data TEXT,
  PRIMARY KEY (habito_id, data));

CREATE TABLE IF NOT EXISTS metas (
  id INTEGER PRIMARY KEY, titulo TEXT NOT NULL, descricao TEXT DEFAULT '',
  alvo REAL DEFAULT 100, atual REAL DEFAULT 0, unidade TEXT DEFAULT '%',
  prazo TEXT DEFAULT '', area TEXT DEFAULT 'Pessoal', concluida INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS notas (
  id INTEGER PRIMARY KEY, titulo TEXT DEFAULT '', texto TEXT DEFAULT '',
  tags TEXT DEFAULT '', fixada INTEGER DEFAULT 0, criada_em TEXT, editada_em TEXT);

CREATE TABLE IF NOT EXISTS diario (data TEXT PRIMARY KEY, humor INTEGER DEFAULT 3,
  texto TEXT DEFAULT '', gratidao TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS saude (data TEXT PRIMARY KEY, sono_h REAL, agua_ml INTEGER DEFAULT 0,
  peso REAL, treino_min INTEGER DEFAULT 0, treino_tipo TEXT DEFAULT '', passos INTEGER);

CREATE TABLE IF NOT EXISTS rotinas (
  id INTEGER PRIMARY KEY, app TEXT, pedido TEXT, passos TEXT, usos INTEGER DEFAULT 1, atualizado_em TEXT);

CREATE TABLE IF NOT EXISTS passos (
  id INTEGER PRIMARY KEY, quando TEXT, pedido TEXT, ferramenta TEXT, ok INTEGER, resumo TEXT);

CREATE TABLE IF NOT EXISTS lugares (nome TEXT PRIMARY KEY, lat REAL, lon REAL, criado_em TEXT);

CREATE TABLE IF NOT EXISTS lembretes_lugar (
  id INTEGER PRIMARY KEY, lugar TEXT, texto TEXT, ao TEXT DEFAULT 'chegar', ativo INTEGER DEFAULT 1, criado_em TEXT);

CREATE TABLE IF NOT EXISTS memoria (
  id INTEGER PRIMARY KEY, fato TEXT NOT NULL, tipo TEXT DEFAULT 'geral',
  criado_em TEXT, atualizado_em TEXT);

CREATE TABLE IF NOT EXISTS capturas (
  id INTEGER PRIMARY KEY, hash TEXT, quando TEXT, pacote TEXT, titulo TEXT, texto TEXT,
  tipo TEXT, valor REAL, categoria TEXT, descricao TEXT, meio TEXT, status TEXT, transacao_id INTEGER);

CREATE TABLE IF NOT EXISTS chat (
  id INTEGER PRIMARY KEY, papel TEXT NOT NULL, conteudo TEXT NOT NULL, criado_em TEXT);
"""


# quem quer saber quando tarefas/agenda mudam (lembretes.py reagenda os alarmes)
ouvintes_agenda = []


def _agenda_mudou():
    for f in list(ouvintes_agenda):
        try:
            f()
        except Exception:
            pass


def hoje():
    return date.today().isoformat()


def agora():
    return datetime.now().isoformat(timespec="seconds")


PASTA = ""


def abrir(pasta):
    global _con, PASTA
    os.makedirs(pasta, exist_ok=True)
    PASTA = pasta
    _con = sqlite3.connect(os.path.join(pasta, "hope.db"), check_same_thread=False)
    _con.row_factory = sqlite3.Row
    with _lock:
        _con.executescript(ESQUEMA)
        _con.commit()


def _q(sql, args=()):
    with _lock:
        return [dict(r) for r in _con.execute(sql, args).fetchall()]


def _x(sql, args=()):
    with _lock:
        cur = _con.execute(sql, args)
        _con.commit()
        return cur.lastrowid


def _upd(tabela, id_, campos, permitidos):
    campos = {k: v for k, v in campos.items() if k in permitidos and v is not None}
    if not campos:
        return
    sets = ", ".join(f"{k}=?" for k in campos)
    _x(f"UPDATE {tabela} SET {sets} WHERE id=?", (*campos.values(), id_))


# ---------------------------------------------------------------- config
def cfg(chave, padrao=""):
    r = _q("SELECT valor FROM config WHERE chave=?", (chave,))
    return r[0]["valor"] if r else padrao


def set_cfg(chave, valor):
    _x("INSERT INTO config VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
       (chave, str(valor)))


# ---------------------------------------------------------------- tarefas
CAMPOS_TAREFA = {"titulo", "notas", "prazo", "hora", "prioridade", "projeto", "repetir"}


def _criar_tarefa(titulo, prazo="", hora="", prioridade=1, notas="", projeto="", repetir=""):
    return _x("INSERT INTO tarefas (titulo,notas,prazo,hora,prioridade,projeto,repetir,criada_em) "
              "VALUES (?,?,?,?,?,?,?,?)",
              (titulo, notas, prazo or "", hora or "", int(prioridade or 1), projeto or "",
               repetir or "", agora()))


def criar_tarefa(titulo, prazo="", hora="", prioridade=1, notas="", projeto="", repetir=""):
    r = _criar_tarefa(titulo, prazo, hora, prioridade, notas, projeto, repetir)
    _agenda_mudou()
    return r


def _editar_tarefa(id_, **campos):
    _upd("tarefas", id_, campos, CAMPOS_TAREFA)


def editar_tarefa(id_, **campos):
    r = _editar_tarefa(id_, **campos)
    _agenda_mudou()
    return r


def tarefa(id_):
    r = _q("SELECT * FROM tarefas WHERE id=?", (id_,))
    return r[0] if r else None


def _concluir_tarefa(id_, feita=True):
    t = tarefa(id_)
    if not t:
        return None
    _x("UPDATE tarefas SET feita=?, feita_em=? WHERE id=?",
       (1 if feita else 0, agora() if feita else "", id_))
    # tarefa repetida: cria a próxima ocorrência
    if feita and t["repetir"] and t["prazo"]:
        d = date.fromisoformat(t["prazo"])
        passo = {"diaria": timedelta(days=1), "semanal": timedelta(weeks=1)}.get(t["repetir"])
        if t["repetir"] == "mensal":
            m = d.month % 12 + 1
            a = d.year + (1 if m == 1 else 0)
            prox = d.replace(year=a, month=m, day=min(d.day, 28))
        else:
            prox = d + (passo or timedelta(days=1))
        criar_tarefa(t["titulo"], prox.isoformat(), t["hora"], t["prioridade"], t["notas"],
                     t["projeto"], t["repetir"])
    return t


def concluir_tarefa(id_, feita=True):
    r = _concluir_tarefa(id_, feita)
    _agenda_mudou()
    return r


def _apagar_tarefa(id_):
    _x("DELETE FROM tarefas WHERE id=?", (id_,))


def apagar_tarefa(id_):
    r = _apagar_tarefa(id_)
    _agenda_mudou()
    return r


def listar_tarefas(filtro="pendentes", texto=""):
    """filtro: pendentes | hoje | atrasadas | semana | feitas | todas"""
    h = hoje()
    onde, args = [], []
    if filtro == "feitas":
        onde.append("feita=1")
    elif filtro != "todas":
        onde.append("feita=0")
    if filtro == "hoje":
        onde.append("prazo<>'' AND prazo<=?")
        args.append(h)
    elif filtro == "atrasadas":
        onde.append("prazo<>'' AND prazo<?")
        args.append(h)
    elif filtro == "semana":
        onde.append("prazo<>'' AND prazo<=?")
        args.append((date.today() + timedelta(days=7)).isoformat())
    if texto:
        onde.append("(titulo LIKE ? OR notas LIKE ? OR projeto LIKE ?)")
        args += [f"%{texto}%"] * 3
    sql = "SELECT * FROM tarefas" + (" WHERE " + " AND ".join(onde) if onde else "")
    if filtro == "feitas":
        sql += " ORDER BY feita_em DESC LIMIT 100"
    else:
        sql += " ORDER BY (prazo='') , prazo, (hora=''), hora, prioridade DESC, id"
    return _q(sql, args)


# ---------------------------------------------------------------- agenda
CAMPOS_EVENTO = {"titulo", "data", "hora_ini", "hora_fim", "local", "notas"}


def _criar_evento(titulo, data, hora_ini="", hora_fim="", local="", notas=""):
    return _x("INSERT INTO eventos (titulo,data,hora_ini,hora_fim,local,notas) VALUES (?,?,?,?,?,?)",
              (titulo, data, hora_ini or "", hora_fim or "", local or "", notas or ""))


def criar_evento(titulo, data, hora_ini="", hora_fim="", local="", notas=""):
    r = _criar_evento(titulo, data, hora_ini, hora_fim, local, notas)
    _agenda_mudou()
    return r


def _editar_evento(id_, **campos):
    _upd("eventos", id_, campos, CAMPOS_EVENTO)


def editar_evento(id_, **campos):
    r = _editar_evento(id_, **campos)
    _agenda_mudou()
    return r


def _apagar_evento(id_):
    _x("DELETE FROM eventos WHERE id=?", (id_,))


def apagar_evento(id_):
    r = _apagar_evento(id_)
    _agenda_mudou()
    return r


def eventos_entre(ini, fim):
    return _q("SELECT * FROM eventos WHERE data BETWEEN ? AND ? ORDER BY data, (hora_ini=''), hora_ini",
              (ini, fim))


def dias_com_coisas(ini, fim):
    """Datas (iso) que têm evento ou tarefa pendente com prazo, para marcar no calendário."""
    r = _q("SELECT data d FROM eventos WHERE data BETWEEN ? AND ? "
           "UNION SELECT prazo d FROM tarefas WHERE feita=0 AND prazo BETWEEN ? AND ?",
           (ini, fim, ini, fim))
    return {x["d"] for x in r}


# ---------------------------------------------------------------- finanças
CATEGORIAS_SAIDA = ["Alimentação", "Mercado", "Transporte", "Moradia", "Contas", "Saúde",
                    "Lazer", "Compras", "Educação", "Assinaturas", "Pets", "Presentes", "Outros"]
CATEGORIAS_ENTRADA = ["Salário", "Freela", "Vendas", "Investimentos", "Presente", "Outros"]
CAMPOS_TRANS = {"tipo", "valor", "categoria", "descricao", "data", "pago", "conta"}


_ultima_trans = {"chave": None, "id": None, "t": 0.0}


def registrar_transacao(tipo, valor, categoria="Outros", descricao="", data="", pago=True, conta="Principal"):
    tipo = "entrada" if str(tipo).lower().startswith("e") else "saida"
    # o mesmo lançamento pedido 2 vezes seguidas (pedido repetido, toque duplo) vira um só
    chave = (tipo, round(abs(float(valor)), 2), (descricao or "").strip().lower(), data or hoje(), bool(pago))
    if _ultima_trans["chave"] == chave and time.time() - _ultima_trans["t"] < 180:
        return _ultima_trans["id"]
    tid = _registrar_transacao(tipo, valor, categoria, descricao, data, pago, conta)
    _ultima_trans.update(chave=chave, id=tid, t=time.time())
    return tid


def _registrar_transacao(tipo, valor, categoria, descricao, data, pago, conta):
    return _x("INSERT INTO transacoes (tipo,valor,categoria,descricao,data,pago,conta) VALUES (?,?,?,?,?,?,?)",
              (tipo, abs(float(valor)), categoria or "Outros", descricao or "", data or hoje(),
               1 if pago else 0, conta or "Principal"))


def definir_saldo(valor):
    """O usuário disse quanto tem na conta agora: vira o ponto de partida do saldo em conta."""
    ult = _q("SELECT COALESCE(MAX(id),0) m FROM transacoes")[0]["m"]
    set_cfg("saldo_base", json.dumps({"valor": float(valor), "apos_id": ult, "quando": agora()}))
    return saldo_conta()


def saldo_conta():
    """Saldo em conta estimado: o último saldo que você informou + tudo que entrou/saiu (pago) depois. None se
    você nunca informou o saldo."""
    try:
        b = json.loads(cfg("saldo_base", "") or "null")
    except ValueError:
        b = None
    if not b:
        return None
    mov = _q("SELECT COALESCE(SUM(CASE WHEN tipo='entrada' THEN valor ELSE -valor END),0) s FROM transacoes "
             "WHERE pago=1 AND id>? AND data<=?", (b["apos_id"], hoje()))[0]["s"]
    return round(b["valor"] + mov, 2)


def editar_transacao(id_, **campos):
    _upd("transacoes", id_, campos, CAMPOS_TRANS)


def apagar_transacao(id_):
    _x("DELETE FROM transacoes WHERE id=?", (id_,))


def transacoes_mes(ano, mes):
    ini = date(ano, mes, 1)
    fim = date(ano + (mes == 12), mes % 12 + 1, 1) - timedelta(days=1)
    return _q("SELECT * FROM transacoes WHERE data BETWEEN ? AND ? ORDER BY data DESC, id DESC",
              (ini.isoformat(), fim.isoformat()))


def resumo_mes(ano=None, mes=None):
    d = date.today()
    ano, mes = ano or d.year, mes or d.month
    ts = transacoes_mes(ano, mes)
    entradas = sum(t["valor"] for t in ts if t["tipo"] == "entrada" and t["pago"])
    saidas = sum(t["valor"] for t in ts if t["tipo"] == "saida" and t["pago"])
    a_pagar = [t for t in ts if t["tipo"] == "saida" and not t["pago"]]
    por_cat = {}
    for t in ts:
        if t["tipo"] == "saida":
            por_cat[t["categoria"]] = por_cat.get(t["categoria"], 0) + t["valor"]
    orc = {o["categoria"]: o["limite"] for o in _q("SELECT * FROM orcamentos")}
    saldo_total = _q("SELECT COALESCE(SUM(CASE WHEN tipo='entrada' THEN valor ELSE -valor END),0) s "
                     "FROM transacoes WHERE pago=1")[0]["s"]
    return {"ano": ano, "mes": mes, "entradas": entradas, "saidas": saidas,
            "saldo_mes": entradas - saidas, "saldo_total": saldo_total, "saldo_conta": saldo_conta(),
            "a_pagar": a_pagar, "total_a_pagar": sum(t["valor"] for t in a_pagar),
            "por_categoria": dict(sorted(por_cat.items(), key=lambda x: -x[1])),
            "orcamentos": orc}


def contas_a_pagar(dias=30):
    lim = (date.today() + timedelta(days=dias)).isoformat()
    return _q("SELECT * FROM transacoes WHERE tipo='saida' AND pago=0 AND data<=? ORDER BY data", (lim,))


def definir_orcamento(categoria, limite):
    if not limite:
        _x("DELETE FROM orcamentos WHERE categoria=?", (categoria,))
    else:
        _x("INSERT INTO orcamentos VALUES (?,?) ON CONFLICT(categoria) DO UPDATE SET limite=excluded.limite",
           (categoria, float(limite)))


def gastos_ultimos_dias(n=7):
    ini = date.today() - timedelta(days=n - 1)
    r = _q("SELECT data, SUM(valor) v FROM transacoes WHERE tipo='saida' AND pago=1 AND data>=? GROUP BY data",
           (ini.isoformat(),))
    m = {x["data"]: x["v"] for x in r}
    return [((ini + timedelta(days=i)).isoformat(), m.get((ini + timedelta(days=i)).isoformat(), 0))
            for i in range(n)]


# ---------------------------------------------------------------- hábitos
def criar_habito(nome, icone="", meta_semana=7):
    return _x("INSERT INTO habitos (nome,icone,meta_semana,criado_em) VALUES (?,?,?,?)",
              (nome, icone or "", int(meta_semana or 7), agora()))


def editar_habito(id_, **campos):
    _upd("habitos", id_, campos, {"nome", "icone", "meta_semana", "ativo"})


def apagar_habito(id_):
    _x("DELETE FROM habitos WHERE id=?", (id_,))
    _x("DELETE FROM habito_check WHERE habito_id=?", (id_,))


def marcar_habito(id_, data="", feito=True):
    data = data or hoje()
    if feito:
        _x("INSERT OR IGNORE INTO habito_check VALUES (?,?)", (id_, data))
    else:
        _x("DELETE FROM habito_check WHERE habito_id=? AND data=?", (id_, data))


def sequencia(id_):
    datas = {r["data"] for r in _q("SELECT data FROM habito_check WHERE habito_id=?", (id_,))}
    d = date.today()
    if d.isoformat() not in datas:
        d -= timedelta(days=1)
    n = 0
    while d.isoformat() in datas:
        n += 1
        d -= timedelta(days=1)
    return n


def listar_habitos():
    hs = _q("SELECT * FROM habitos WHERE ativo=1 ORDER BY id")
    seg = date.today() - timedelta(days=date.today().weekday())
    for h in hs:
        cs = {r["data"] for r in _q("SELECT data FROM habito_check WHERE habito_id=? AND data>=?",
                                     (h["id"], (date.today() - timedelta(days=6)).isoformat()))}
        h["ultimos7"] = [((date.today() - timedelta(days=6 - i)).isoformat() in cs) for i in range(7)]
        h["feito_hoje"] = hoje() in cs
        h["semana"] = _q("SELECT COUNT(*) n FROM habito_check WHERE habito_id=? AND data>=?",
                         (h["id"], seg.isoformat()))[0]["n"]
        h["sequencia"] = sequencia(h["id"])
    return hs


def achar_habito(nome):
    r = _q("SELECT * FROM habitos WHERE ativo=1 AND nome LIKE ? ORDER BY length(nome)", (f"%{nome}%",))
    return r[0] if r else None


# ---------------------------------------------------------------- metas
CAMPOS_META = {"titulo", "descricao", "alvo", "atual", "unidade", "prazo", "area", "concluida"}


def criar_meta(titulo, alvo=100, unidade="%", prazo="", area="Pessoal", descricao="", atual=0):
    return _x("INSERT INTO metas (titulo,descricao,alvo,atual,unidade,prazo,area) VALUES (?,?,?,?,?,?,?)",
              (titulo, descricao or "", float(alvo or 100), float(atual or 0), unidade or "%",
               prazo or "", area or "Pessoal"))


def editar_meta(id_, **campos):
    _upd("metas", id_, campos, CAMPOS_META)
    m = meta(id_)
    if m and m["alvo"] and m["atual"] >= m["alvo"] and not m["concluida"]:
        _x("UPDATE metas SET concluida=1 WHERE id=?", (id_,))


def meta(id_):
    r = _q("SELECT * FROM metas WHERE id=?", (id_,))
    return r[0] if r else None


def apagar_meta(id_):
    _x("DELETE FROM metas WHERE id=?", (id_,))


def listar_metas(incluir_concluidas=True):
    sql = "SELECT * FROM metas" + ("" if incluir_concluidas else " WHERE concluida=0")
    return _q(sql + " ORDER BY concluida, (prazo=''), prazo, id")


# ---------------------------------------------------------------- notas
def criar_nota(texto, titulo="", tags=""):
    return _x("INSERT INTO notas (titulo,texto,tags,criada_em,editada_em) VALUES (?,?,?,?,?)",
              (titulo or "", texto or "", tags or "", agora(), agora()))


def editar_nota(id_, **campos):
    campos["editada_em"] = agora()
    _upd("notas", id_, campos, {"titulo", "texto", "tags", "fixada", "editada_em"})


def apagar_nota(id_):
    _x("DELETE FROM notas WHERE id=?", (id_,))


def listar_notas(texto=""):
    if texto:
        return _q("SELECT * FROM notas WHERE titulo LIKE ? OR texto LIKE ? OR tags LIKE ? "
                  "ORDER BY fixada DESC, editada_em DESC", (f"%{texto}%",) * 3)
    return _q("SELECT * FROM notas ORDER BY fixada DESC, editada_em DESC")


# ---------------------------------------------------------------- diário e saúde
def diario_do_dia(data=""):
    r = _q("SELECT * FROM diario WHERE data=?", (data or hoje(),))
    return r[0] if r else {"data": data or hoje(), "humor": 0, "texto": "", "gratidao": ""}


def salvar_diario(data="", humor=None, texto=None, gratidao=None):
    d = diario_do_dia(data)
    _x("INSERT INTO diario VALUES (?,?,?,?) ON CONFLICT(data) DO UPDATE SET humor=excluded.humor, "
       "texto=excluded.texto, gratidao=excluded.gratidao",
       (d["data"], humor if humor is not None else (d["humor"] or 3),
        texto if texto is not None else d["texto"],
        gratidao if gratidao is not None else d["gratidao"]))


def diario_recente(n=14):
    return _q("SELECT * FROM diario ORDER BY data DESC LIMIT ?", (n,))


def saude_do_dia(data=""):
    r = _q("SELECT * FROM saude WHERE data=?", (data or hoje(),))
    return r[0] if r else {"data": data or hoje(), "sono_h": None, "agua_ml": 0, "peso": None,
                           "treino_min": 0, "treino_tipo": "", "passos": None}


def salvar_saude(data="", **campos):
    s = saude_do_dia(data)
    for k in ("sono_h", "agua_ml", "peso", "treino_min", "treino_tipo", "passos"):
        if campos.get(k) is not None:
            s[k] = campos[k]
    _x("INSERT INTO saude VALUES (?,?,?,?,?,?,?) ON CONFLICT(data) DO UPDATE SET sono_h=excluded.sono_h, "
       "agua_ml=excluded.agua_ml, peso=excluded.peso, treino_min=excluded.treino_min, "
       "treino_tipo=excluded.treino_tipo, passos=excluded.passos",
       (s["data"], s["sono_h"], s["agua_ml"] or 0, s["peso"], s["treino_min"] or 0,
        s["treino_tipo"] or "", s["passos"]))


def somar_agua(ml, data=""):
    s = saude_do_dia(data)
    salvar_saude(data, agua_ml=max(0, (s["agua_ml"] or 0) + int(ml)))


def saude_recente(n=14):
    return _q("SELECT * FROM saude ORDER BY data DESC LIMIT ?", (n,))


# ---------------------------------------------------------------- memória da Hope
def lembrar(fato, tipo="geral"):
    fato = fato.strip()
    ja = _q("SELECT id FROM memoria WHERE lower(fato)=lower(?)", (fato,))
    if ja:
        _x("UPDATE memoria SET atualizado_em=? WHERE id=?", (agora(), ja[0]["id"]))
        return ja[0]["id"]
    return _x("INSERT INTO memoria (fato,tipo,criado_em,atualizado_em) VALUES (?,?,?,?)",
              (fato, tipo or "geral", agora(), agora()))


def editar_memoria(id_, fato):
    _x("UPDATE memoria SET fato=?, atualizado_em=? WHERE id=?", (fato, agora(), id_))


def esquecer(id_):
    _x("DELETE FROM memoria WHERE id=?", (id_,))


def memorias(texto=""):
    if texto:
        return _q("SELECT * FROM memoria WHERE fato LIKE ? ORDER BY atualizado_em DESC", (f"%{texto}%",))
    return _q("SELECT * FROM memoria ORDER BY tipo, atualizado_em DESC")


# ---------------------------------------------------------------- rotinas do agente (caminhos que deram certo)
def salvar_rotina(app, pedido, passos):
    app = (app or "").strip().lower()
    ja = _q("SELECT id, usos FROM rotinas WHERE app=? AND passos=?", (app, passos))
    if ja:
        _x("UPDATE rotinas SET usos=?, pedido=?, atualizado_em=? WHERE id=?", (ja[0]["usos"] + 1, pedido, agora(),
                                                                           ja[0]["id"]))
        return ja[0]["id"]
    rid = _x("INSERT INTO rotinas (app,pedido,passos,atualizado_em) VALUES (?,?,?,?)", (app, pedido, passos, agora()))
    # guarda no máximo 8 por app (as mais usadas/recentes)
    sobra = _q("SELECT id FROM rotinas WHERE app=? ORDER BY usos DESC, atualizado_em DESC LIMIT -1 OFFSET 8", (app,))
    for r in sobra:
        _x("DELETE FROM rotinas WHERE id=?", (r["id"],))
    return rid


def rotinas_do_app(app):
    return _q("SELECT * FROM rotinas WHERE app=? ORDER BY usos DESC, atualizado_em DESC LIMIT 3",
              ((app or "").strip().lower(),))


def todas_rotinas():
    return _q("SELECT * FROM rotinas ORDER BY atualizado_em DESC LIMIT 40")


def apagar_rotina(id_):
    _x("DELETE FROM rotinas WHERE id=?", (id_,))


# ---------------------------------------------------------------- histórico de ações (o que a Hope fez)
def registrar_passo(pedido, ferramenta, ok, resumo):
    _x("INSERT INTO passos (quando,pedido,ferramenta,ok,resumo) VALUES (?,?,?,?,?)",
       (agora(), (pedido or "")[:200], ferramenta, 1 if ok else 0, (resumo or "")[:200]))
    _x("DELETE FROM passos WHERE id NOT IN (SELECT id FROM passos ORDER BY id DESC LIMIT 300)")


def passos_recentes(n=60):
    return _q("SELECT * FROM passos ORDER BY id DESC LIMIT ?", (n,))


# ---------------------------------------------------------------- lugares
def salvar_lugar(nome, lat, lon):
    _x("INSERT INTO lugares VALUES (?,?,?,?) ON CONFLICT(nome) DO UPDATE SET lat=excluded.lat, lon=excluded.lon",
       (nome.strip().lower(), float(lat), float(lon), agora()))


def lugares():
    return _q("SELECT * FROM lugares ORDER BY nome")


def lugar(nome):
    r = _q("SELECT * FROM lugares WHERE nome=?", ((nome or "").strip().lower(),))
    return r[0] if r else None


def apagar_lugar(nome):
    _x("DELETE FROM lugares WHERE nome=?", ((nome or "").strip().lower(),))
    _x("UPDATE lembretes_lugar SET ativo=0 WHERE lugar=?", ((nome or "").strip().lower(),))


def criar_lembrete_lugar(lugar_, texto, ao="chegar"):
    return _x("INSERT INTO lembretes_lugar (lugar,texto,ao,criado_em) VALUES (?,?,?,?)",
              ((lugar_ or "").strip().lower(), texto, ao, agora()))


def lembretes_lugar(ativos=True):
    return _q("SELECT * FROM lembretes_lugar" + (" WHERE ativo=1" if ativos else "") + " ORDER BY id DESC")


def concluir_lembrete_lugar(id_):
    _x("UPDATE lembretes_lugar SET ativo=0 WHERE id=?", (id_,))


# ---------------------------------------------------------------- chat
def salvar_msg(papel, conteudo):
    return _x("INSERT INTO chat (papel,conteudo,criado_em) VALUES (?,?,?)", (papel, conteudo, agora()))


def historico(n=30):
    return list(reversed(_q("SELECT * FROM chat ORDER BY id DESC LIMIT ?", (n,))))


def limpar_chat():
    _x("DELETE FROM chat")


# ---------------------------------------------------------------- visão geral
def panorama():
    """Resumo compacto do dia, usado na tela inicial e no contexto da IA."""
    h = hoje()
    fim_semana = (date.today() + timedelta(days=7)).isoformat()
    fin = resumo_mes()
    return {
        "hoje": h,
        "tarefas_hoje": listar_tarefas("hoje"),
        "atrasadas": len(listar_tarefas("atrasadas")),
        "pendentes": len(listar_tarefas("pendentes")),
        "eventos_hoje": eventos_entre(h, h),
        "proximos_eventos": eventos_entre((date.today() + timedelta(days=1)).isoformat(), fim_semana),
        "habitos": listar_habitos(),
        "financas": {k: fin[k] for k in ("entradas", "saidas", "saldo_mes", "saldo_total", "total_a_pagar")},
        "contas_proximas": contas_a_pagar(7),
        "metas": listar_metas(False),
        "saude": saude_do_dia(),
        "diario": diario_do_dia(),
    }


def exportar(caminho):
    tabelas = ["config", "tarefas", "eventos", "transacoes", "orcamentos", "habitos", "habito_check", "rotinas",
               "lugares", "lembretes_lugar",
               "metas", "notas", "diario", "saude", "memoria", "capturas", "chat"]
    dados = {t: _q(f"SELECT * FROM {t}") for t in tabelas}
    dados["config"] = [c for c in dados["config"] if c["chave"] != "api_key"]  # a chave não vai no backup
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump({"app": "hope", "versao": 1, "exportado_em": agora(), "dados": dados}, f,
                  ensure_ascii=False, indent=1)
    return caminho


def importar(caminho):
    with open(caminho, encoding="utf-8") as f:
        dados = json.load(f)["dados"]
    with _lock:
        for t, linhas in dados.items():
            if t == "config":
                linhas = [l for l in linhas if l["chave"] != "api_key"]
            _con.execute(f"DELETE FROM {t}" + (" WHERE chave<>'api_key'" if t == "config" else ""))
            for l in linhas:
                cols = ",".join(l)
                _con.execute(f"INSERT OR REPLACE INTO {t} ({cols}) VALUES ({','.join('?' * len(l))})",
                             tuple(l.values()))
        _con.commit()
