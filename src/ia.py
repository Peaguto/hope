"""A Hope: conversa com a API da NVIDIA (formato OpenAI) e usa ferramentas para mexer
nos seus dados (db.py) e no aparelho (acoes.py). Aprende com você guardando fatos na memória.
"""
import json
import socket
import ssl
import time
import threading
import urllib.error
import urllib.request
from datetime import datetime

import acoes
import captura
import db

URL_BASE = "https://integrate.api.nvidia.com/v1"
# A NVIDIA aposenta modelos de tempos em tempos (o llama-3.3-70b saiu em 26/08/2026).
# Ordem de preferência: rápidos e bons com ferramentas primeiro. Se o escolhido sumir,
# a Hope troca sozinha para o primeiro desta lista que ainda existir.
PREFERIDOS = ["z-ai/glm-5.3-flash", "moonshotai/kimi-k3.1-pro", "nvidia/nemotron-3.5-lightning-30b-a3b",
              "mistralai/mistral-large-4-1t-a52b", "minimaxai/minimax-m3.1-flash",
              "nvidia/nemotron-3-ultra-550b-a55b", "stepfun-ai/step-5-preview"]
MODELO_PADRAO = PREFERIDOS[0]
APOSENTADOS = {"meta/llama-3.3-70b-instruct"}
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

try:
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL = ssl.create_default_context()


class ErroIA(Exception):
    pass


class ErroModelo(ErroIA):
    """O modelo escolhido não existe mais na NVIDIA (404/410)."""


def chave():
    return db.cfg("api_key", "").strip()


def modelo():
    m = db.cfg("modelo", MODELO_PADRAO) or MODELO_PADRAO
    return MODELO_PADRAO if m in APOSENTADOS else m


def _req(caminho, corpo=None, timeout=90):
    if not chave():
        raise ErroIA("Falta a chave da API da NVIDIA. Coloque em Ajustes.")
    dados = json.dumps(corpo).encode() if corpo is not None else None
    r = urllib.request.Request(URL_BASE + caminho, data=dados, method="POST" if dados else "GET",
                               headers={"Authorization": "Bearer " + chave(),
                                        "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=timeout, context=_SSL) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        txt = e.read().decode(errors="replace")[:400]
        if e.code == 401:
            raise ErroIA("A chave da API foi recusada (401). Confira em Ajustes.")
        if e.code in (404, 410) and caminho == "/chat/completions":
            raise ErroModelo(f"O modelo {corpo.get('model') if corpo else modelo()} não está mais disponível "
                             f"na NVIDIA ({e.code}).")
        if e.code == 429:
            raise ErroIA("Limite de uso da API atingido (429). Espere um pouco.")
        raise ErroIA(f"Erro {e.code} da API: {txt}")
    except (TimeoutError, socket.timeout):
        m = corpo.get("model") if corpo else modelo()
        raise ErroIA(f"A NVIDIA demorou demais para responder com o modelo {m}. "
                     "Toque em Testar, em Ajustes, para achar o modelo mais rápido agora.")
    except urllib.error.URLError as e:
        if isinstance(e.reason, (TimeoutError, socket.timeout)):
            raise ErroIA("A NVIDIA demorou demais para responder. Toque em Testar, em Ajustes.")
        raise ErroIA(f"Sem conexão com a NVIDIA: {e.reason}")


def listar_modelos():
    r = _req("/models", timeout=30)
    return sorted(m["id"] for m in r.get("data", []))


def trocar_modelo(atual):
    """Escolhe o primeiro modelo preferido que ainda existe e salva. Devolve o novo ou None."""
    try:
        existentes = set(listar_modelos())
    except ErroIA:
        return None
    for m in PREFERIDOS:
        if m in existentes and m != atual:
            db.set_cfg("modelo", m)
            return m
    return None


def testar_modelos(ao_progresso, ao_fim, limite=25):
    """Testa os modelos preferidos que existem hoje, mede o tempo e escolhe o mais rápido.
    ao_progresso(modelo, segundos ou None, erro); ao_fim(melhor ou None, erro_geral). Roda em thread."""
    def rodar():
        try:
            existentes = set(listar_modelos())
        except ErroIA as e:
            ao_fim(None, str(e))
            return
        candidatos = [m for m in PREFERIDOS if m in existentes]
        atual = modelo()
        if atual in existentes and atual not in candidatos:
            candidatos.insert(0, atual)
        resultados = []
        for m in candidatos:
            corpo = {"model": m, "max_tokens": 32, "temperature": 0,
                     "messages": [{"role": "user", "content": "Responda só com a palavra: ok"}]}
            t0 = time.time()
            try:
                _req("/chat/completions", corpo, timeout=limite)
                seg = time.time() - t0
                resultados.append((seg, m))
                ao_progresso(m, seg, None)
            except ErroIA as e:
                ao_progresso(m, None, str(e)[:80])
        if not resultados:
            ao_fim(None, "Nenhum modelo respondeu agora. A NVIDIA pode estar sobrecarregada; tente mais tarde.")
            return
        melhor = min(resultados)[1]
        db.set_cfg("modelo", melhor)
        ao_fim(melhor, None)
    threading.Thread(target=rodar, daemon=True).start()


def _chat(corpo):
    """Chama a IA; se o modelo foi aposentado, troca sozinha e tenta de novo uma vez."""
    try:
        return _req("/chat/completions", corpo)
    except ErroModelo as e:
        novo = trocar_modelo(corpo.get("model"))
        if not novo:
            raise ErroIA(f"{e} Escolha outro modelo em Ajustes.")
        corpo = dict(corpo, model=novo)
        return _req("/chat/completions", corpo)


# ---------------------------------------------------------------- ferramentas
def _f(nome, desc, props=None, obrig=()):
    return {"type": "function", "function": {
        "name": nome, "description": desc,
        "parameters": {"type": "object", "properties": props or {}, "required": list(obrig)}}}


S = {"type": "string"}
N = {"type": "number"}
I = {"type": "integer"}
B = {"type": "boolean"}
DATA = {"type": "string", "description": "data AAAA-MM-DD"}
HORA = {"type": "string", "description": "hora HH:MM (24h)"}

FERRAMENTAS = [
    # memória
    _f("lembrar", "Guarda um fato duradouro sobre o usuário (gostos, rotina, pessoas, objetivos, saúde, "
       "trabalho, preferências de como ele quer ser tratado). Use sempre que aprender algo novo e útil.",
       {"fato": S, "tipo": {"type": "string", "enum": ["pessoal", "rotina", "pessoas", "trabalho", "saude",
                                                       "financas", "preferencia", "objetivo", "geral"]}},
       ["fato"]),
    _f("esquecer", "Apaga um fato da memória pelo id (quando o usuário pedir ou o fato ficou errado).",
       {"id": I}, ["id"]),
    _f("ver_memoria", "Lista o que você já sabe do usuário, opcionalmente filtrando por texto.", {"texto": S}),
    # tarefas e agenda
    _f("criar_tarefa", "Cria uma tarefa.", {"titulo": S, "prazo": DATA, "hora": HORA,
       "prioridade": {"type": "integer", "description": "0 baixa, 1 normal, 2 alta, 3 urgente"},
       "notas": S, "projeto": S, "repetir": {"type": "string", "enum": ["", "diaria", "semanal", "mensal"]}},
       ["titulo"]),
    _f("listar_tarefas", "Lista tarefas.", {"filtro": {"type": "string",
       "enum": ["pendentes", "hoje", "atrasadas", "semana", "feitas", "todas"]}, "texto": S}),
    _f("concluir_tarefa", "Marca uma tarefa como feita (ou desfaz com feita=false).", {"id": I, "feita": B}, ["id"]),
    _f("editar_tarefa", "Muda campos de uma tarefa.", {"id": I, "titulo": S, "prazo": DATA, "hora": HORA,
       "prioridade": I, "notas": S, "projeto": S}, ["id"]),
    _f("apagar_tarefa", "Apaga uma tarefa.", {"id": I}, ["id"]),
    _f("criar_evento", "Cria um compromisso na agenda.", {"titulo": S, "data": DATA, "hora_ini": HORA,
       "hora_fim": HORA, "local": S, "notas": S}, ["titulo", "data"]),
    _f("ver_agenda", "Compromissos entre duas datas.", {"de": DATA, "ate": DATA}, ["de", "ate"]),
    _f("apagar_evento", "Apaga um compromisso.", {"id": I}, ["id"]),
    # finanças
    _f("registrar_transacao", "Registra um gasto (saida) ou ganho (entrada). pago=false vira conta a pagar.",
       {"tipo": {"type": "string", "enum": ["saida", "entrada"]}, "valor": N,
        "categoria": {"type": "string", "description": "Saídas: " + ", ".join(db.CATEGORIAS_SAIDA) +
                      ". Entradas: " + ", ".join(db.CATEGORIAS_ENTRADA)},
        "descricao": S, "data": DATA, "pago": B}, ["tipo", "valor"]),
    _f("resumo_financeiro", "Entradas, saídas, saldo, gastos por categoria, orçamentos e contas a pagar do mês.",
       {"ano": I, "mes": I}),
    _f("listar_transacoes", "Lista as transações de um mês.", {"ano": I, "mes": I}),
    _f("apagar_transacao", "Apaga uma transação.", {"id": I}, ["id"]),
    _f("marcar_conta_paga", "Marca uma conta a pagar como paga.", {"id": I}, ["id"]),
    _f("capturas_recentes", "Gastos e Pix capturados automaticamente das notificações do banco/Carteira do Google "
       "(status registrado, pendente ou ignorado)."),
    _f("aprovar_captura", "Confirma uma captura pendente, opcionalmente mudando categoria e descrição.",
       {"id": I, "categoria": S, "descricao": S}, ["id"]),
    _f("definir_orcamento", "Define o limite mensal de gasto de uma categoria (0 remove).",
       {"categoria": S, "limite": N}, ["categoria", "limite"]),
    # hábitos e metas
    _f("listar_habitos", "Hábitos com o que foi feito hoje, nos últimos 7 dias e a sequência."),
    _f("criar_habito", "Cria um hábito.", {"nome": S, "icone": {"type": "string", "description": "um emoji"},
       "meta_semana": I}, ["nome"]),
    _f("marcar_habito", "Marca (ou desmarca) um hábito como feito num dia. Use o nome.",
       {"nome": S, "data": DATA, "feito": B}, ["nome"]),
    _f("listar_metas", "Lista metas e progresso."),
    _f("criar_meta", "Cria uma meta.", {"titulo": S, "alvo": N, "atual": N, "unidade": S, "prazo": DATA,
       "area": S, "descricao": S}, ["titulo"]),
    _f("atualizar_meta", "Atualiza o progresso de uma meta.", {"id": I, "atual": N, "alvo": N}, ["id"]),
    # notas, diário, saúde
    _f("criar_nota", "Salva uma nota.", {"texto": S, "titulo": S, "tags": S}, ["texto"]),
    _f("buscar_notas", "Procura nas notas.", {"texto": S}),
    _f("registrar_diario", "Registra o diário do dia (humor 1 a 5).", {"data": DATA, "humor": I, "texto": S,
       "gratidao": S}),
    _f("registrar_saude", "Registra saúde do dia. agua_ml é somado ao que já tem.",
       {"data": DATA, "sono_h": N, "agua_ml": I, "peso": N, "treino_min": I, "treino_tipo": S, "passos": I}),
    _f("historico_saude", "Últimos dias de saúde e diário."),
    _f("panorama", "Visão geral de hoje: tarefas, agenda, hábitos, finanças, metas e saúde."),
    # aparelho
    _f("despertador", "Cria um despertador no relógio do celular.", {"hora": I, "minuto": I, "rotulo": S},
       ["hora", "minuto"]),
    _f("timer", "Inicia um timer no celular.", {"segundos": I, "rotulo": S}, ["segundos"]),
    _f("abrir_app", "Abre um app instalado pelo nome.", {"nome": S}, ["nome"]),
    _f("listar_apps", "Lista os apps instalados."),
    _f("abrir_link", "Abre um site.", {"url": S}, ["url"]),
    _f("pesquisar_web", "Abre uma pesquisa no Google.", {"consulta": S}, ["consulta"]),
    _f("abrir_mapa", "Mostra um lugar no mapa ou inicia navegação.", {"lugar": S, "navegar": B}, ["lugar"]),
    _f("ligar", "Abre o discador com um número.", {"numero": S}, ["numero"]),
    _f("mensagem", "Prepara uma mensagem de WhatsApp ou SMS (o usuário confirma o envio).",
       {"numero": S, "texto": S, "app": {"type": "string", "enum": ["whatsapp", "sms"]}}, ["numero", "texto"]),
    _f("compartilhar", "Abre o menu de compartilhar com um texto.", {"texto": S}, ["texto"]),
    _f("lanterna", "Liga ou desliga a lanterna.", {"ligar": B}, ["ligar"]),
    _f("volume", "Muda o volume da mídia (0 a 100).", {"nivel": I}, ["nivel"]),
    _f("bateria", "Nível da bateria."),
    _f("abrir_config", "Abre uma tela de configurações do celular.",
       {"qual": {"type": "string", "enum": ["geral", "wifi", "bluetooth", "tela", "som", "bateria", "assistente"]}}),
]


def _habito_por_nome(nome, data="", feito=True):
    h = db.achar_habito(nome)
    if not h:
        return {"ok": False, "erro": f"não existe hábito parecido com '{nome}'",
                "habitos": [x["nome"] for x in db.listar_habitos()]}
    db.marcar_habito(h["id"], data, feito if feito is not None else True)
    return {"ok": True, "habito": h["nome"], "sequencia": db.sequencia(h["id"])}


def _saude(**a):
    agua = a.pop("agua_ml", None)
    data = a.pop("data", "") or ""
    if agua:
        db.somar_agua(agua, data)
    db.salvar_saude(data, **a)
    return {"ok": True, "hoje": db.saude_do_dia(data)}


def _paga(id_):
    db.editar_transacao(id_, pago=1)
    return {"ok": True}


EXECUTORES = {
    "lembrar": lambda fato, tipo="geral": {"ok": True, "id": db.lembrar(fato, tipo)},
    "esquecer": lambda id: (db.esquecer(id), {"ok": True})[1],
    "ver_memoria": lambda texto="": db.memorias(texto),
    "criar_tarefa": lambda **a: {"ok": True, "id": db.criar_tarefa(**a)},
    "listar_tarefas": lambda filtro="pendentes", texto="": db.listar_tarefas(filtro, texto),
    "concluir_tarefa": lambda id, feita=True: {"ok": bool(db.concluir_tarefa(id, feita))},
    "editar_tarefa": lambda id, **a: (db.editar_tarefa(id, **a), {"ok": True})[1],
    "apagar_tarefa": lambda id: (db.apagar_tarefa(id), {"ok": True})[1],
    "criar_evento": lambda **a: {"ok": True, "id": db.criar_evento(**a)},
    "ver_agenda": lambda de, ate: db.eventos_entre(de, ate),
    "apagar_evento": lambda id: (db.apagar_evento(id), {"ok": True})[1],
    "registrar_transacao": lambda **a: {"ok": True, "id": db.registrar_transacao(**a)},
    "resumo_financeiro": lambda ano=None, mes=None: db.resumo_mes(ano, mes),
    "listar_transacoes": lambda ano=None, mes=None: db.transacoes_mes(
        ano or datetime.now().year, mes or datetime.now().month),
    "apagar_transacao": lambda id: (db.apagar_transacao(id), {"ok": True})[1],
    "marcar_conta_paga": lambda id: _paga(id),
    "capturas_recentes": lambda: captura.recentes(30),
    "aprovar_captura": lambda id, categoria=None, descricao=None: (captura.aprovar(id, categoria, descricao),
                                                                   {"ok": True})[1],
    "definir_orcamento": lambda categoria, limite: (db.definir_orcamento(categoria, limite), {"ok": True})[1],
    "listar_habitos": lambda: db.listar_habitos(),
    "criar_habito": lambda **a: {"ok": True, "id": db.criar_habito(**a)},
    "marcar_habito": lambda nome, data="", feito=True: _habito_por_nome(nome, data, feito),
    "listar_metas": lambda: db.listar_metas(),
    "criar_meta": lambda **a: {"ok": True, "id": db.criar_meta(**a)},
    "atualizar_meta": lambda id, **a: (db.editar_meta(id, **a), {"ok": True, "meta": db.meta(id)})[1],
    "criar_nota": lambda **a: {"ok": True, "id": db.criar_nota(**a)},
    "buscar_notas": lambda texto="": db.listar_notas(texto)[:20],
    "registrar_diario": lambda data="", **a: (db.salvar_diario(data, **a), {"ok": True})[1],
    "registrar_saude": lambda **a: _saude(**a),
    "historico_saude": lambda: {"saude": db.saude_recente(), "diario": db.diario_recente()},
    "panorama": lambda: db.panorama(),
    "despertador": lambda hora, minuto, rotulo="Hope": acoes.despertador(hora, minuto, rotulo),
    "timer": lambda segundos, rotulo="Hope": acoes.timer(segundos, rotulo),
    "abrir_app": lambda nome: acoes.abrir_app(nome),
    "listar_apps": lambda: acoes.listar_apps(),
    "abrir_link": lambda url: acoes.abrir_link(url),
    "pesquisar_web": lambda consulta: acoes.pesquisar_web(consulta),
    "abrir_mapa": lambda lugar, navegar=False: acoes.abrir_mapa(lugar, navegar),
    "ligar": lambda numero: acoes.ligar(numero),
    "mensagem": lambda numero, texto, app="whatsapp": acoes.mensagem(numero, texto, app),
    "compartilhar": lambda texto: acoes.compartilhar(texto),
    "lanterna": lambda ligar=True: acoes.lanterna(ligar),
    "volume": lambda nivel: acoes.volume(nivel),
    "bateria": lambda: acoes.bateria(),
    "abrir_config": lambda qual="geral": acoes.abrir_config(qual),
}

# nomes amigáveis para mostrar no chat o que a Hope fez
ROTULOS = {"lembrar": "aprendi algo sobre você", "criar_tarefa": "tarefa criada", "concluir_tarefa": "tarefa concluída",
           "criar_evento": "compromisso marcado", "registrar_transacao": "transação registrada",
           "marcar_habito": "hábito marcado", "criar_habito": "hábito criado", "criar_meta": "meta criada",
           "atualizar_meta": "meta atualizada", "criar_nota": "nota salva", "registrar_diario": "diário salvo",
           "registrar_saude": "saúde registrada", "despertador": "despertador", "timer": "timer",
           "abrir_app": "abrir app", "mensagem": "mensagem", "ligar": "ligação", "lanterna": "lanterna",
           "esquecer": "esqueci", "apagar_tarefa": "tarefa apagada", "definir_orcamento": "orçamento",
           "marcar_conta_paga": "conta paga", "editar_tarefa": "tarefa editada", "apagar_evento": "compromisso apagado",
           "apagar_transacao": "transação apagada", "volume": "volume", "abrir_mapa": "mapa",
           "abrir_link": "link", "pesquisar_web": "pesquisa", "abrir_config": "configurações",
           "compartilhar": "compartilhar"}


def executar(nome, args):
    f = EXECUTORES.get(nome)
    if not f:
        return {"ok": False, "erro": f"ferramenta desconhecida: {nome}"}
    try:
        return f(**(args or {}))
    except TypeError as e:
        return {"ok": False, "erro": f"argumentos inválidos: {e}"}
    except Exception as e:
        return {"ok": False, "erro": str(e)}


# ---------------------------------------------------------------- contexto
def _sistema():
    agora = datetime.now()
    nome = db.cfg("nome_usuario", "")
    mem = db.memorias()
    pan = db.panorama()
    resumo = {
        "tarefas_hoje": [f"#{t['id']} {t['titulo']}" + (f" {t['hora']}" if t["hora"] else "") for t in pan["tarefas_hoje"]],
        "atrasadas": pan["atrasadas"], "pendentes": pan["pendentes"],
        "agenda_hoje": [f"#{e['id']} {e['hora_ini']} {e['titulo']}".strip() for e in pan["eventos_hoje"]],
        "habitos": [f"{h['nome']}: {'feito' if h['feito_hoje'] else 'falta'} (seq {h['sequencia']})" for h in pan["habitos"]],
        "financas_mes": {k: round(v, 2) for k, v in pan["financas"].items()},
        "metas": [f"#{m['id']} {m['titulo']} {m['atual']:g}/{m['alvo']:g}{m['unidade']}" for m in pan["metas"]],
        "agua_hoje_ml": pan["saude"]["agua_ml"],
        "capturas_pendentes": len(captura.pendentes()),
    }
    personalidade = db.cfg("personalidade", "") or \
        "calorosa, direta e bem-humorada, como uma amiga muito organizada"
    return f"""Você é a Hope, assistente pessoal de {nome or 'seu usuário'}. Fale sempre em português do Brasil.
Personalidade: {personalidade}.
Agora: {DIAS[agora.weekday()]}, {agora:%d/%m/%Y %H:%M} (datas em ISO: {agora:%Y-%m-%d}).

Como agir:
- Respostas curtas e naturais (2 a 4 frases), como fala; listas só quando ajudarem. Sem markdown pesado.
- Quando o pedido for uma ação (criar, marcar, registrar, abrir, despertar...), USE AS FERRAMENTAS e depois confirme em uma frase.
- Converta datas relativas ("amanhã", "sexta", "dia 5") para AAAA-MM-DD sozinha.
- Gasto citado de passagem ("gastei 30 no almoço") = registrar_transacao saida, categoria certa.
- APRENDA: quando o usuário contar algo duradouro sobre ele (gosto, rotina, pessoa, objetivo, saúde,
  trabalho, como quer ser tratado), chame lembrar sem perguntar. Não guarde o que é passageiro.
- Use o que você já sabe dele para personalizar conselhos. Nunca invente dados: consulte as ferramentas.
- Para mensagens e ligações, só prepare; o usuário confirma no app. Peça o número se não souber.
- Dê conselhos práticos de finanças, produtividade e saúde quando fizer sentido, sem sermão.

O que você já sabe do usuário (id: fato):
{chr(10).join(f"- {m['id']}: [{m['tipo']}] {m['fato']}" for m in mem) or "- (nada ainda; vá aprendendo)"}

Situação de hoje: {json.dumps(resumo, ensure_ascii=False)}"""


def _limpa(obj, limite=6000):
    s = json.dumps(obj, ensure_ascii=False, default=str)
    return s if len(s) <= limite else s[:limite] + "...(cortado)"


# ---------------------------------------------------------------- conversa
def conversar(texto, ao_terminar, ao_acao=None, salvar=True, voz=False):
    """Roda em thread. ao_terminar(resposta|None, erro|None); ao_acao(rotulo, resultado) a cada ferramenta."""
    def rodar():
        try:
            resposta = _conversar(texto, ao_acao, salvar, voz)
            ao_terminar(resposta, None)
        except ErroIA as e:
            ao_terminar(None, str(e))
        except Exception as e:  # nunca derruba o app
            ao_terminar(None, f"Erro inesperado: {e}")
    threading.Thread(target=rodar, daemon=True).start()


MODO_VOZ = """

MODO CONVERSA POR VOZ (agora): o usuário está falando com você e vai OUVIR a resposta.
- Responda como numa ligação: 1 a 3 frases curtas, naturais, sem listas, sem markdown, sem emojis.
- Números e valores por extenso quando ajudar a fala ("trinta e cinco reais").
- Se a resposta precisar ser longa, dê o essencial e pergunte se ele quer mais detalhes.
- O texto que chega pode ter erros de transcrição: interprete pelo sentido."""


def _conversar(texto, ao_acao, salvar, voz=False):
    msgs = [{"role": "system", "content": _sistema() + (MODO_VOZ if voz else "")}]
    for m in db.historico(int(db.cfg("memoria_curta", "20") or 20)):
        msgs.append({"role": m["papel"], "content": m["conteudo"]})
    msgs.append({"role": "user", "content": texto})
    if salvar:
        db.salvar_msg("user", texto)

    usar_ferramentas = db.cfg("ferramentas", "1") != "0"
    for _ in range(6):
        corpo = {"model": modelo(), "messages": msgs, "temperature": float(db.cfg("temperatura", "0.5") or 0.5),
                 "max_tokens": 1024}
        if usar_ferramentas:
            corpo["tools"] = FERRAMENTAS
            corpo["tool_choice"] = "auto"
        try:
            r = _chat(corpo)
        except ErroIA as e:
            # alguns modelos não aceitam ferramentas: tenta de novo sem elas
            if usar_ferramentas and ("tool" in str(e).lower() or "400" in str(e)):
                usar_ferramentas = False
                continue
            raise
        msg = r["choices"][0]["message"]
        chamadas = msg.get("tool_calls") or []
        if not chamadas:
            resposta = (msg.get("content") or "").strip()
            # alguns modelos "pensam" em voz alta entre <think> e </think>
            if "</think>" in resposta:
                resposta = resposta.split("</think>", 1)[1].strip()
            resposta = resposta or "Feito."
            if salvar:
                db.salvar_msg("assistant", resposta)
            return resposta
        msgs.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": chamadas})
        for c in chamadas:
            nome = c["function"]["name"]
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            res = executar(nome, args)
            if ao_acao and nome in ROTULOS:
                ao_acao(ROTULOS[nome], res if isinstance(res, dict) else {"ok": True})
            msgs.append({"role": "tool", "tool_call_id": c.get("id", nome), "name": nome, "content": _limpa(res)})
    resposta = "Fiz várias coisas aqui, mas me perdi no meio. Pode conferir e me pedir de novo?"
    if salvar:
        db.salvar_msg("assistant", resposta)
    return resposta


def pedir(texto, ao_terminar):
    """Pedido avulso (análises das telas), sem ferramentas e sem entrar no histórico do chat."""
    def rodar():
        try:
            corpo = {"model": modelo(), "temperature": 0.6, "max_tokens": 900,
                     "messages": [{"role": "system", "content": _sistema()}, {"role": "user", "content": texto}]}
            r = _chat(corpo)
            out = (r["choices"][0]["message"].get("content") or "").strip()
            if "</think>" in out:
                out = out.split("</think>", 1)[1].strip()
            ao_terminar(out, None)
        except ErroIA as e:
            ao_terminar(None, str(e))
        except Exception as e:
            ao_terminar(None, f"Erro inesperado: {e}")
    threading.Thread(target=rodar, daemon=True).start()
