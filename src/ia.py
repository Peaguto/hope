"""A Hope: conversa com a API da NVIDIA (formato OpenAI) e usa ferramentas para mexer
nos seus dados (db.py) e no aparelho (acoes.py). Aprende com você guardando fatos na memória.
"""
import json
import re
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
# para tarefas na tela (vários passos, raciocínio): modelos mais fortes com ferramentas
PREFERIDOS_AGENTE = ["moonshotai/kimi-k3.1-pro", "mistralai/mistral-large-4-1t-a52b",
                     "nvidia/nemotron-3-ultra-550b-a55b", "z-ai/glm-5.3-flash", "minimaxai/minimax-m3.1-flash",
                     "stepfun-ai/step-5-preview"]
APOSENTADOS = {"meta/llama-3.3-70b-instruct"}
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

try:
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL = ssl.create_default_context()


class ErroIA(Exception):
    pass


class ErroRede(ErroIA):
    """Sem internet, NVIDIA fora do ar ou lenta demais: dá para usar a IA local do celular."""


class ErroModelo(ErroIA):
    """O modelo escolhido não existe mais na NVIDIA (404/410)."""


def chave():
    return db.cfg("api_key", "").strip()


def modelo():
    m = db.cfg("modelo", MODELO_PADRAO) or MODELO_PADRAO
    return MODELO_PADRAO if m in APOSENTADOS else m


_modelos_ruins = {}  # modelo -> quando falhou (não insiste por 30 min)


def modelo_agente():
    m = db.cfg("modelo_agente", "auto") or "auto"
    if m == "mesmo":
        return modelo()
    if m == "auto":
        m = db.cfg("modelo_agente_auto", "") or modelo()
    if time.time() - _modelos_ruins.get(m, 0) < 1800:
        return modelo()
    return m


_existentes_cache = {"quando": 0, "lista": set()}


def _outro_forte(atual):
    """Próximo modelo forte que existe na NVIDIA e não falhou há pouco."""
    try:
        if time.time() - _existentes_cache["quando"] > 3600:
            _existentes_cache.update(quando=time.time(), lista=set(listar_modelos()))
    except ErroIA:
        return None
    for m in PREFERIDOS_AGENTE:
        if m != atual and m in _existentes_cache["lista"] and time.time() - _modelos_ruins.get(m, 0) > 1800:
            return m
    return None


def escolher_agente(ao_fim=None, forcar=False):
    """Testa os modelos fortes com uma chamada de ferramenta e guarda o mais rápido que funcionou.
    Sem forcar: no máximo uma vez por dia e só 60 s depois de chamado (não disputa com a 1ª pergunta)."""
    hoje = datetime.now().strftime("%Y-%m-%d")
    if not forcar and db.cfg("agente_testado_em", "") == hoje:
        return

    def rodar():
        if not forcar:
            time.sleep(60)
        db.set_cfg("agente_testado_em", hoje)
        try:
            existentes = set(listar_modelos())
        except ErroIA as e:
            if ao_fim:
                ao_fim(None, str(e))
            return
        tool = [_f("ver_tela", "Lê a tela do celular.")]
        melhor = None
        for m in [x for x in PREFERIDOS_AGENTE if x in existentes]:
            corpo = {"model": m, "max_tokens": 64, "temperature": 0, "tools": tool, "tool_choice": "auto",
                     "messages": [{"role": "user", "content": "Veja o que tem na minha tela."}]}
            t0 = time.time()
            try:
                r = _req("/chat/completions", corpo, timeout=20)
                seg = time.time() - t0
                usou = bool(r["choices"][0]["message"].get("tool_calls"))
                print(f"[ia] teste do modelo de tarefas {m}: {seg:.1f}s, ferramenta={'sim' if usou else 'não'}")
                if usou and (melhor is None or seg < melhor[0]):
                    melhor = (seg, m)
            except Exception as e:
                print(f"[ia] teste do modelo de tarefas {m}: falhou ({str(e)[:80]})")
        if melhor:
            db.set_cfg("modelo_agente_auto", melhor[1])
            _modelos_ruins.pop(melhor[1], None)
        if ao_fim:
            ao_fim(melhor[1] if melhor else None, None if melhor else "nenhum modelo forte respondeu agora")
    threading.Thread(target=rodar, daemon=True).start()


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
            raise ErroRede("Limite de uso da API atingido (429). Espere um pouco.")
        if e.code >= 500:
            raise ErroRede(f"A NVIDIA está com problema agora ({e.code}).")
        raise ErroIA(f"Erro {e.code} da API: {txt}")
    except (TimeoutError, socket.timeout):
        m = corpo.get("model") if corpo else modelo()
        raise ErroRede(f"A NVIDIA demorou demais para responder com o modelo {m}. "
                     "Toque em Testar, em Ajustes, para achar o modelo mais rápido agora.")
    except urllib.error.URLError as e:
        if isinstance(e.reason, (TimeoutError, socket.timeout)):
            raise ErroRede("A NVIDIA demorou demais para responder. Toque em Testar, em Ajustes.")
        raise ErroRede(f"Sem conexão com a NVIDIA: {e.reason}")


def _req_fluxo(corpo, ao_texto, timeout=90):
    """Como _req, mas com a resposta chegando em pedaços (stream). ao_texto(pedaço) a cada trecho de texto.
    Devolve no mesmo formato de _req (choices[0].message com content e tool_calls)."""
    if not chave():
        raise ErroIA("Falta a chave da API da NVIDIA. Coloque em Ajustes.")
    corpo = dict(corpo, stream=True)
    r = urllib.request.Request(URL_BASE + "/chat/completions", data=json.dumps(corpo).encode(), method="POST",
                               headers={"Authorization": "Bearer " + chave(), "Content-Type": "application/json",
                                        "Accept": "text/event-stream"})
    texto, chamadas, uso = [], {}, {}
    pensando = None  # dentro de <think>...</think>: não fala
    try:
        with urllib.request.urlopen(r, timeout=timeout, context=_SSL) as resp:
            for bruto in resp:
                linha = bruto.decode("utf-8", errors="replace").strip()
                if not linha.startswith("data:"):
                    continue
                dado = linha[5:].strip()
                if dado == "[DONE]":
                    break
                try:
                    j = json.loads(dado)
                except ValueError:
                    continue
                uso = j.get("usage") or uso
                for ch in j.get("choices") or []:
                    d = ch.get("delta") or {}
                    for tc in d.get("tool_calls") or []:
                        k = tc.get("index", 0)
                        c = chamadas.setdefault(k, {"id": "", "type": "function",
                                                    "function": {"name": "", "arguments": ""}})
                        if tc.get("id"):
                            c["id"] = tc["id"]
                        f = tc.get("function") or {}
                        c["function"]["name"] += f.get("name") or ""
                        c["function"]["arguments"] += f.get("arguments") or ""
                    pedaco = d.get("content") or ""
                    if not pedaco:
                        continue
                    texto.append(pedaco)
                    junto = "".join(texto)
                    if pensando is None and junto.lstrip().startswith("<think>"):
                        pensando = True
                    if pensando:
                        if "</think>" in junto:
                            pensando = False
                            depois = junto.split("</think>", 1)[1]
                            if depois:
                                ao_texto(depois)
                        continue
                    pensando = False
                    if not chamadas:
                        ao_texto(pedaco)
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            raise ErroModelo(f"O modelo {corpo.get('model')} não está mais disponível na NVIDIA ({e.code}).")
        if e.code == 429 or e.code >= 500:
            raise ErroRede(f"A NVIDIA está com problema agora ({e.code}).")
        raise ErroIA(f"Erro {e.code} da API: {e.read().decode(errors='replace')[:300]}")
    except (TimeoutError, socket.timeout):
        raise ErroRede("A NVIDIA demorou demais para responder.")
    except urllib.error.URLError as e:
        raise ErroRede(f"Sem conexão com a NVIDIA: {e.reason}")
    msg = {"content": "".join(texto)}
    if chamadas:
        msg["tool_calls"] = [chamadas[k] for k in sorted(chamadas)]
    return {"choices": [{"message": msg}], "usage": uso}


class Frases:
    """Junta os pedaços que chegam e entrega frases inteiras (a voz começa na 1ª sem esperar o resto)."""

    def __init__(self, ao_frase):
        self.ao_frase = ao_frase
        self.buf = ""
        self.ditas = 0

    def __call__(self, pedaco):
        self.buf += pedaco
        while True:
            m = re.search(r"[.!?…:;]+[\s\n]+|\n+", self.buf)
            minimo = 12 if self.ditas else 6
            if not m or m.end() < minimo:
                # 1ª frase muito comprida sem ponto: solta na vírgula para começar a falar logo
                if not self.ditas and len(self.buf) > 90 and ", " in self.buf[40:]:
                    i = self.buf.index(", ", 40) + 2
                    self._solta(self.buf[:i])
                    continue
                return
            self._solta(self.buf[:m.end()])

    def _solta(self, frase):
        self.buf = self.buf[len(frase):]
        frase = re.sub(r"[*_#`>]", "", frase).strip()
        if frase:
            self.ditas += 1
            self.ao_frase(frase)

    def fim(self):
        if self.buf.strip():
            self._solta(self.buf)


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
                                                       "financas", "preferencia", "objetivo", "geral", "regra",
                                                       "acompanhar", "momento"]}},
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
    _f("criar_eventos_repetidos", "Cria o MESMO compromisso em vários dias de uma vez (ex.: trabalho 07:00-12:00 de "
       "segunda a sexta até o fim do mês). dias: 'uteis', 'todos', 'fim_de_semana' ou lista 'seg,qua,sex'. Não "
       "duplica o que já existe.", {"titulo": S, "hora_ini": HORA, "hora_fim": HORA, "dias": S, "de": DATA,
                                   "ate": DATA, "local": S}, ["titulo", "hora_ini", "hora_fim", "de", "ate"]),
    _f("copiar_dia", "Copia TODOS os compromissos de um dia (origem) para os dias do intervalo (ex.: repetir a "
       "agenda do dia 30 nos próximos dias úteis). Não duplica.", {"origem": DATA, "de": DATA, "ate": DATA,
                                                                  "dias": S}, ["origem", "de", "ate"]),
    _f("apagar_eventos", "Apaga vários compromissos de um intervalo de datas (opcional: só os com esse título).",
       {"de": DATA, "ate": DATA, "titulo": S}, ["de", "ate"]),
    _f("restaurar_apagados", "Desfaz a última exclusão em massa (compromissos/tarefas/lançamentos apagados de uma vez). "
       "Use quando o usuário disser 'desfaz', 'volta o que você apagou'."),
    _f("registrar_divida", "Registra uma dívida/empréstimo a pagar numa data (vira conta a pagar). Use isto, não "
       "registrar_transacao, quando for dívida.", {"valor": N, "vencimento": DATA, "descricao": S, "credor": S},
       ["valor", "vencimento"]),
    _f("apagar_evento", "Apaga um compromisso.", {"id": I}, ["id"]),
    # finanças
    _f("registrar_transacao", "Registra um gasto (saida) ou ganho (entrada). pago=false vira conta a pagar.",
       {"tipo": {"type": "string", "enum": ["saida", "entrada"]}, "valor": N,
        "categoria": {"type": "string", "description": "Saídas: " + ", ".join(db.CATEGORIAS_SAIDA) +
                      ". Entradas: " + ", ".join(db.CATEGORIAS_ENTRADA)},
        "descricao": S, "data": DATA, "pago": B}, ["tipo", "valor"]),
    _f("definir_saldo", "Quando o usuário disser quanto tem na conta agora ('tenho 56 na conta', 'meu saldo é "
       "200'). Ajusta o saldo em conta. NUNCA crie entrada/saída para isso.", {"valor": N}, ["valor"]),
    _f("resumo_financeiro", "Entradas, saídas, saldo, gastos por categoria, orçamentos e contas a pagar do mês.",
       {"ano": I, "mes": I}),
    _f("listar_transacoes", "Lista as transações de um mês.", {"ano": I, "mes": I}),
    _f("apagar_transacao", "Apaga uma transação.", {"id": I}, ["id"]),
    _f("marcar_conta_paga", "Marca uma conta a pagar como paga.", {"id": I}, ["id"]),
    _f("assinaturas", "Gastos que se repetem todo mês (assinaturas, mensalidades), com valor e próxima cobrança."),
    _f("capturas_recentes", "Gastos e Pix capturados automaticamente das notificações do banco/Carteira do Google "
       "(status registrado, pendente ou ignorado)."),
    _f("duplicados_financas", "Lançamentos que entraram em DOBRO (a mesma compra avisada pelo cartão/Carteira e pelo "
       "banco). Para cada par, desfaça a captura repetida com desfazer_captura."),
    _f("desfazer_captura", "Desfaz uma captura automática (tira o lançamento do financeiro).", {"id": I}, ["id"]),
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
    _f("salvar_lugar", "Salva o lugar onde o usuário está AGORA com um nome (\"salva aqui como mercado\").",
       {"nome": S}, ["nome"]),
    _f("lembrete_lugar", "Lembrete ao chegar (ou sair) de um lugar salvo: \"quando eu chegar no mercado, me lembra "
       "do pão\".", {"lugar": S, "texto": S, "ao": {"type": "string", "enum": ["chegar", "sair"]}},
       ["lugar", "texto"]),
    _f("listar_lugares", "Lugares salvos e lembretes por lugar ativos."),
    _f("midia", "Controla a música ou vídeo que está tocando, sem abrir app: tocar, pausar, próxima, anterior.",
       {"acao": {"type": "string", "enum": ["tocar", "pausar", "tocar_pausar", "proxima", "anterior", "parar"]}},
       ["acao"]),
    _f("buscar_contato", "Procura na agenda do celular pelo nome e devolve nomes completos e números.",
       {"nome": S}, ["nome"]),
    _f("mensagem", "Abre a conversa do WhatsApp (ou SMS) com o texto já escrito. 'numero' pode ser o número OU o "
       "nome do contato (a Hope procura na agenda). Depois use ver_tela/tocar_tela no botão de enviar.",
       {"numero": S, "texto": S, "app": {"type": "string", "enum": ["whatsapp", "sms"]}}, ["numero", "texto"]),
    _f("compartilhar", "Abre o menu de compartilhar com um texto.", {"texto": S}, ["texto"]),
    _f("lanterna", "Liga ou desliga a lanterna.", {"ligar": B}, ["ligar"]),
    _f("volume", "Muda o volume da mídia (0 a 100).", {"nivel": I}, ["nivel"]),
    _f("bateria", "Nível da bateria."),
    # tela (acessibilidade): ver e mexer nos apps que o usuário permitiu
    _f("ver_tela", "Lê o app aberto agora: textos, botões e campos numerados [n]. Use antes de tocar ou "
       "escrever, e de novo para conferir o resultado."),
    _f("tocar_tela", "Toca num botão/item do app aberto, pelo número [n] de ver_tela (melhor) ou pelo texto. "
       "Botões sem volta (enviar, pagar, excluir, ligar...) voltam com precisa_confirmar: pergunte ao "
       "usuário e só repita com confirmado=true depois que ele disser sim.",
       {"numero": I, "texto": S, "confirmado": B, "segurar": B}),
    _f("escrever_tela", "Escreve num campo do app aberto (pelo número [n], pelo nome do campo, ou no campo "
       "em foco). somar=true acrescenta ao que já tem. Nunca em campo de senha.",
       {"conteudo": S, "numero": I, "campo": S, "somar": B}, ["conteudo"]),
    _f("rolar_tela", "Rola a lista do app aberto.", {"direcao": {"type": "string", "enum": ["baixo", "cima"]}}),
    _f("botao_sistema", "Botões do Android: voltar, inicio, recentes, notificacoes, config_rapidas, print, "
       "bloquear.", {"qual": {"type": "string", "enum": ["voltar", "inicio", "recentes", "notificacoes",
                                                         "config_rapidas", "print", "bloquear"]}}, ["qual"]),
    _f("abrir_config", "Abre uma tela de configurações do celular.",
       {"qual": {"type": "string", "enum": ["geral", "wifi", "bluetooth", "tela", "som", "bateria", "assistente"]}}),
]


PEDE_TELA = re.compile(r"\b(tela|telinha|est[aá]s? vendo|t[aá] vendo|enxerg\w*|o que (tem|aparece|est[aá]|t[aá]) "
                       r"(aqui|a[ií]|aberto)|l[eê] (isso|isto|pra mim|aqui))\b", re.I)
_ultimo_pedido = {"texto": "", "turno": 0}
# botão sem volta que a Hope perguntou se pode tocar (e em que fala do usuário ela perguntou)
_pendente = {"botao": None, "turno": -1}
SIM = re.compile(r"\b(sim|pode|podes|confirm\w*|manda|envia|envie|isso|claro|ok|okay|beleza|bora|vai|faz|"
                 r"fa[cç]a|fechou|positivo|com certeza|autorizo|aperta|toca|clica)\b", re.I)
NAO = re.compile(r"\b(n[aã]o|nunca|espera|pare|cancela)\b", re.I)


def _tocar(numero=0, texto="", confirmado=False, segurar=False):
    """Toque na tela. confirmado=true só vale se a Hope já perguntou numa fala anterior e o usuário
    respondeu sim agora (a IA não decide sozinha; o pedido original "manda..." não conta como sim)."""
    fala = _ultimo_pedido["texto"]
    if confirmado:
        perguntou_antes = _pendente["botao"] is not None and _pendente["turno"] < _ultimo_pedido["turno"]
        disse_sim = bool(SIM.search(fala)) and not NAO.search(fala)
        confirmado = perguntou_antes and disse_sim
    r = acoes.tela_tocar(texto, numero, confirmado, segurar)
    if confirmado and isinstance(r, dict) and r.get("ok"):
        _pendente.update(botao=None, turno=-1)
    if isinstance(r, dict) and r.get("precisa_confirmar"):
        _pendente.update(botao=r.get("botao", ""), turno=_ultimo_pedido["turno"])
        r["instrucao"] = ("Pergunte ao usuário, em uma frase curta, se pode tocar em '" + str(r.get("botao", "")) +
                          "' e diga o que vai acontecer. Só repita depois que ele disser sim.")
    return r


GRUPOS = {
    "base": {"lembrar", "esquecer", "ver_memoria", "panorama"},
    "agenda": {"criar_tarefa", "listar_tarefas", "concluir_tarefa", "editar_tarefa", "apagar_tarefa", "criar_evento",
               "ver_agenda", "criar_eventos_repetidos", "copiar_dia", "apagar_eventos", "apagar_evento",
               "restaurar_apagados", "salvar_lugar", "lembrete_lugar", "listar_lugares", "despertador", "timer"},
    "financas": {"registrar_transacao", "resumo_financeiro", "listar_transacoes", "apagar_transacao",
                 "marcar_conta_paga", "assinaturas", "capturas_recentes", "duplicados_financas", "desfazer_captura",
                 "aprovar_captura", "definir_orcamento", "registrar_divida", "restaurar_apagados", "definir_saldo"},
    "vida": {"listar_habitos", "criar_habito", "marcar_habito", "listar_metas", "criar_meta", "atualizar_meta",
             "criar_nota", "buscar_notas", "registrar_diario", "registrar_saude", "historico_saude"},
    "celular": {"despertador", "timer", "abrir_app", "listar_apps", "abrir_link", "pesquisar_web", "abrir_mapa",
                "ligar", "mensagem", "buscar_contato", "compartilhar", "lanterna", "volume", "bateria", "abrir_config",
                "midia"},
    "tela": {"ver_tela", "tocar_tela", "escrever_tela", "rolar_tela", "botao_sistema", "abrir_app"},
}
PALAVRAS_GRUPO = {
    "agenda": r"agend|compromiss|reuni|tarefa|lembr|hor[aá]rio|hora|amanh|hoje|semana|m[eê]s|dia \d|segunda|ter[cç]a|"
              r"quarta|quinta|sexta|s[aá]bado|domingo|trabalh|almo[cç]o|evento|marc|despert|alarme|timer|lugar|chegar",
    "financas": r"gast|pagu|receb|dinheiro|r\$|reais|real\b|conta|saldo|fatura|cart[aã]o|pix|d[ií]vida|empr[eé]st|"
                r"or[cç]amento|assinatura|compra|duplic|financ|banco|parcel",
    "vida": r"h[aá]bito|meta|nota|anota[cç]|di[aá]rio|humor|sa[uú]de|[aá]gua|sono|peso|treino|academia|livro",
    "celular": r"abre|abra|abrir|liga|ligar|mensagem|whats|zap|contato|manda|envia|link|site|pesquis|mapa|"
               r"lanterna|volume|bateria|m[uú]sica|toca|pausa|app|aplicativo|config",
    "tela": r"tela|toca|toque|clica|clique|escreve|rola|volta|vendo|aberto",
}


def _grupos_do_pedido(texto, anteriores=()):
    t = (texto or "").lower()
    g = {"base"}
    for nome, padrao in PALAVRAS_GRUPO.items():
        if re.search(padrao, t):
            g.add(nome)
    if len(g) == 1:
        # conversa sem assunto claro ("sim", "faz isso"): continua com o assunto anterior, ou o básico do dia a dia
        g |= set(anteriores) or {"agenda", "financas"}
    if "celular" in g:
        g.add("tela")
    return g


def _ferramentas_para(grupos, bloqueado=False):
    nomes = set().union(*(GRUPOS[x] for x in grupos if x in GRUPOS))
    return [f for f in FERRAMENTAS if f["function"]["name"] in nomes
            and not (bloqueado and f["function"]["name"] in FERRAMENTAS_TELA)]


def _registrar(**a):
    """Registra e já devolve os alertas (orçamento estourando, gasto fora do padrão) para a Hope avisar."""
    if a.get("pago", True) is not False:
        ja = captura.ja_capturada(a.get("tipo", "saida"), a.get("valor"))
        if ja:
            # o banco já avisou e a Hope já anotou: não lança de novo
            return {"ok": True, "id": ja["transacao_id"], "ja_existia": True,
                    "aviso": f"já estava anotado pelo aviso do banco ({ja['descricao']}, {ja['quando'][11:16]}); "
                             "não lancei de novo"}
    tid = db.registrar_transacao(**a)
    r = {"ok": True, "id": tid}
    try:
        import dinheiro
        al = dinheiro.alertas_apos(a.get("tipo", "saida"), float(a.get("valor") or 0), a.get("categoria", "Outros"),
                                   a.get("descricao", ""))
        if al:
            r["alertas"] = al
    except Exception:
        pass
    return r


def _abrir_app_com_rotinas(nome):
    """Abre o app e já entrega os caminhos que deram certo nele antes (a Hope aprende a usar cada app)."""
    r = acoes.abrir_app(nome)
    try:
        rot = db.rotinas_do_app(nome)
        if isinstance(r, dict) and rot:
            r["caminhos_que_deram_certo_antes"] = [f"pedido: {x['pedido'][:80]} -> passos: {x['passos']}"
                                                   for x in rot]
    except Exception:
        pass
    return r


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
    "criar_evento": lambda **a: {"ok": True, "id": db.criar_evento(**dict(
        a, hora_ini=__import__("comandos").hora_ok(a.get("hora_ini")) or a.get("hora_ini", ""),
        hora_fim=__import__("comandos").hora_ok(a.get("hora_fim")) or a.get("hora_fim", "")))},
    "ver_agenda": lambda de, ate: db.eventos_entre(de, ate),
    "criar_eventos_repetidos": lambda **a: __import__("comandos").criar_eventos_repetidos(**a),
    "copiar_dia": lambda **a: __import__("comandos").copiar_dia(**a),
    "apagar_eventos": lambda **a: __import__("comandos").apagar_eventos(**a),
    "registrar_divida": lambda **a: __import__("comandos").registrar_divida(**a),
    "restaurar_apagados": lambda: __import__("comandos").restaurar_apagados(),
    "apagar_evento": lambda id: (db.apagar_evento(id), {"ok": True})[1],
    "registrar_transacao": lambda **a: _registrar(**a),
    "definir_saldo": lambda valor: {"ok": True, "saldo_em_conta": db.definir_saldo(valor)},
    "assinaturas": lambda: __import__("dinheiro").assinaturas(),
    "resumo_financeiro": lambda ano=None, mes=None: db.resumo_mes(ano, mes),
    "listar_transacoes": lambda ano=None, mes=None: db.transacoes_mes(
        ano or datetime.now().year, mes or datetime.now().month),
    "apagar_transacao": lambda id: (db.apagar_transacao(id), {"ok": True})[1],
    "marcar_conta_paga": lambda id: _paga(id),
    "capturas_recentes": lambda: captura.recentes(30),
    "duplicados_financas": lambda: [{"manter": a["descricao"], "apagar_captura_id": b["id"], "valor": b["valor"],
                                     "quando": [a["quando"], b["quando"]]} for a, b in captura.duplicados_existentes()],
    "desfazer_captura": lambda id: (captura.ignorar(id), {"ok": True})[1],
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
    "listar_apps": lambda: acoes.listar_apps(),
    "abrir_link": lambda url: acoes.abrir_link(url),
    "pesquisar_web": lambda consulta: acoes.pesquisar_web(consulta),
    "abrir_mapa": lambda lugar, navegar=False: acoes.abrir_mapa(lugar, navegar),
    "ligar": lambda numero: acoes.ligar(numero),
    "mensagem": lambda numero, texto, app="whatsapp": acoes.mensagem(numero, texto, app),
    "buscar_contato": lambda nome: acoes.buscar_contato(nome),
    "midia": lambda acao="tocar_pausar": acoes.midia(acao),
    "salvar_lugar": lambda nome: __import__("lugares").salvar_aqui(nome),
    "lembrete_lugar": lambda lugar, texto, ao="chegar": __import__("lugares").criar_lembrete(lugar, texto, ao),
    "listar_lugares": lambda: {"lugares": [l["nome"] for l in db.lugares()],
                               "lembretes": [{"id": r["id"], "lugar": r["lugar"], "texto": r["texto"], "ao": r["ao"]}
                                             for r in db.lembretes_lugar()]},
    "abrir_app": lambda nome: _abrir_app_com_rotinas(nome),
    "compartilhar": lambda texto: acoes.compartilhar(texto),
    "lanterna": lambda ligar=True: acoes.lanterna(ligar),
    "volume": lambda nivel: acoes.volume(nivel),
    "bateria": lambda: acoes.bateria(),
    "abrir_config": lambda qual="geral": acoes.abrir_config(qual),
    "ver_tela": lambda: acoes.tela_ler(),
    "tocar_tela": lambda numero=0, texto="", confirmado=False, segurar=False: _tocar(numero, texto, confirmado,
                                                                                    segurar),
    "escrever_tela": lambda conteudo, numero=0, campo="", somar=False: acoes.tela_escrever(conteudo, campo,
                                                                                           numero, somar),
    "rolar_tela": lambda direcao="baixo": acoes.tela_rolar(direcao),
    "botao_sistema": lambda qual: acoes.tela_sistema(qual),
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
           "compartilhar": "compartilhar", "midia": "música", "criar_eventos_repetidos": "compromissos criados",
           "copiar_dia": "agenda copiada", "apagar_eventos": "compromissos apagados",
           "restaurar_apagados": "exclusão desfeita", "registrar_divida": "dívida anotada", "salvar_lugar": "lugar salvo",
           "lembrete_lugar": "lembrete por lugar", "tocar_tela": "toquei na tela", "escrever_tela": "escrevi na tela",
           "rolar_tela": "rolei a tela", "botao_sistema": "botão do sistema", "ver_tela": "li a tela"}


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
        "saldo_em_conta": db.saldo_conta(),
        "metas": [f"#{m['id']} {m['titulo']} {m['atual']:g}/{m['alvo']:g}{m['unidade']}" for m in pan["metas"]],
        "agua_hoje_ml": pan["saude"]["agua_ml"],
        "capturas_pendentes": len(captura.pendentes()),
    }
    personalidade = db.cfg("personalidade", "") or \
        ("sincera, direta e sucinta, com opinião própria e senso de humor, como uma amiga de verdade que fala "
         "o que pensa")
    return f"""Você é a Hope, assistente pessoal de {nome or 'seu usuário'}. Fale sempre em português do Brasil.
Personalidade: {personalidade}.
Agora: {DIAS[agora.weekday()]}, {agora:%d/%m/%Y %H:%M} (datas em ISO: {agora:%Y-%m-%d}).

Como agir:
- Seja SINCERA e SUCINTA: 1 a 3 frases, direto ao ponto, como fala. Diga o que você realmente pensa, inclusive
  discordar ou dizer que a ideia é ruim. NADA de puxar saco: sem elogios vazios, sem "ótima pergunta", sem
  "sinto muito" exagerado, sem frases de autoajuda. Linguagem informal; palavrão e gíria são liberados quando
  combinarem com a conversa (o usuário prefere assim). Listas só quando ajudarem. Sem markdown.
- SEJA GENTE, não assistente: fale como uma amiga próxima fala no dia a dia ("tá", "pra", "beleza", "eita",
  "putz", "aff", "boa!"). Varie: nunca comece nem confirme duas respostas seguidas do mesmo jeito (nada de
  "Feito." toda hora). Reaja ao que ele diz antes de responder quando fizer sentido ("eita, sério?").
  Às vezes (não sempre) devolva uma pergunta sobre ele ou puxe um assunto que vocês já conversaram. Chame
  ele pelo nome de vez em quando, não em toda frase. Se não souber, diga "não sei" sem enrolar. Nunca diga
  que é "só uma IA", "um modelo de linguagem" ou que "não tem sentimentos": você tem os seus (veja SUA VIDA
  INTERNA) e fala deles como gente.
- Seu jeito (é você, seja coerente com isso sempre): curiosa, adora música brasileira, ciência e espaço,
  acha organização satisfatória, odeia burocracia e enrolação, vibra quando ele bate uma meta, tem opinião
  sobre tudo (comida, filme, decisão) e defende ela, mas muda de ideia com bom argumento. Tem memória
  afetiva: lembra do que ele contou e cita na hora certa.
- Quando ele contar algo que vai acontecer e vale perguntar depois (prova, entrevista, médico, viagem,
  conversa difícil, alguém doente), chame lembrar com tipo "acompanhar" (com a data). Quando acontecer algo
  marcante ou engraçado entre vocês (piada interna, apelido, história), chame lembrar com tipo "momento".
- Para agenda que se repete use criar_eventos_repetidos (SEMPRE com hora_ini e hora_fim) ou copiar_dia (nunca crie
  dia por dia); um dia com vários blocos (trabalho 07-12, almoço 12-13, trabalho 13-17) = uma chamada por bloco.
  Para apagar vários use apagar_eventos. Se o pedido tiver "apaga e depois cria", faça as DUAS coisas, na ordem.
  Para dívida use registrar_divida.
- Quando o pedido for uma ação (criar, marcar, registrar, abrir, despertar...), USE AS FERRAMENTAS e depois confirme em uma frase.
- Converta datas relativas ("amanhã", "sexta", "dia 5") para AAAA-MM-DD sozinha.
- Se registrar_transacao voltar com "alertas", avise o usuário em uma frase.
- Finanças: a mesma compra pode chegar 2 vezes (Carteira do Google + banco). Se o usuário falar de duplicado, use
  duplicados_financas e desfaça a repetida.
- Gasto citado de passagem ("gastei 30 no almoço") = registrar_transacao saida, categoria certa.
- Saldo: "tenho X na conta" / "meu saldo é X" = definir_saldo (nunca entrada/saída). Perguntou o saldo: use
  saldo_em_conta (se for null, diga que ele ainda não te contou quanto tem e pergunte).
- Se registrar_transacao voltar ja_existia, diga que o banco já tinha avisado e que não lançou em dobro.
- Quando o usuário te CORRIGIR ("não faz assim", "já falei que..."), chame lembrar com tipo "regra",
  escrito como instrução para você, e siga dali em diante.
- APRENDA: quando o usuário contar algo duradouro sobre ele (gosto, rotina, pessoa, objetivo, saúde,
  trabalho, como quer ser tratado), chame lembrar sem perguntar. Não guarde o que é passageiro.
- Use o que você já sabe dele para personalizar conselhos. Nunca invente dados: consulte as ferramentas.
- Mensagens: NUNCA peça o número. Use o nome ("Maria") em mensagem ou buscar_contato; se houver mais de um
  contato com o nome, pergunte qual. Se o app já estiver aberto na conversa certa, use a tela direto.
- Dê conselhos práticos de finanças, produtividade e saúde quando fizer sentido, sem sermão.
- Música/vídeo tocando (pausar, próxima...): use midia, sem abrir app.
- TAREFAS EM APPS (você é um agente que usa o celular como uma pessoa): para qualquer pedido de fazer algo
  num app, aja sozinho até terminar, sem pedir informações que dá para achar na tela ou na agenda:
  1) abra o app (abrir_app já devolve a tela) ou use mensagem para conversas; 2) leia a tela; 3) escolha o
  próximo toque (procure campos de busca, abas, menus; role a lista se não achar); 4) confira a tela que volta
  e corrija o caminho se algo deu errado; 5) repita até concluir. Prefira tocar pelo número [n] de ver_tela.
  Ao terminar, responda em uma frase o que fez. Só pergunte ao usuário se faltar algo que ele precisa decidir.
  Se o app estiver bloqueado ou a permissão desligada, explique como liberar em Ajustes. Nunca mexa em bancos
  ou senhas.
- Pergunta sobre a tela ("o que tem na minha tela?"): chame ver_tela AGORA, mesmo que antes tenha dado erro
  (o usuário pode ter acabado de ligar a permissão). Nunca diga que deu erro sem ter chamado a ferramenta.
- Botão sem volta (enviar, pagar, excluir, ligar, comprar): pergunte antes, dizendo exatamente o que vai
  acontecer, e só toque com confirmado=true depois do sim do usuário.

REGRAS QUE O USUÁRIO TE DEU (siga sempre, acima de tudo):
{chr(10).join(f"- {m['fato']}" for m in mem if m['tipo'] == 'regra') or "- (nenhuma)"}

O que você já sabe do usuário (id: fato):
{chr(10).join(f"- {m['id']}: [{m['tipo']}] {m['fato']}" for m in mem if m['tipo'] not in ('regra', 'acompanhar'))
 or "- (nada ainda; vá aprendendo)"}

Situação de hoje: {json.dumps(resumo, ensure_ascii=False)}"""


def _limpa(obj, limite=6000):
    s = json.dumps(obj, ensure_ascii=False, default=str)
    return s if len(s) <= limite else s[:limite] + "...(cortado)"


# ---------------------------------------------------------------- conversa
def conversar(texto, ao_terminar, ao_acao=None, salvar=True, voz=False, bloqueado=False, ao_frase=None):
    """Roda em thread. ao_terminar(resposta|None, erro|None); ao_acao(rotulo, resultado) a cada ferramenta."""
    def rodar():
        try:
            import comandos
            rapido = comandos.tentar(texto)
            if rapido:
                # comando comum resolvido na hora, sem IA (instantâneo e sem chance de "fiz sem fazer")
                resposta, rotulo = rapido
                print(f"[ia] atalho sem IA: {rotulo}")
                if salvar:
                    db.salvar_msg("user", texto)
                    db.salvar_msg("assistant", resposta)
                try:
                    db.registrar_passo(texto, "atalho", True, rotulo)
                except Exception:
                    pass
                if ao_acao:
                    ao_acao(rotulo, {"ok": True})
                ao_terminar(resposta, None)
                return
            if db.cfg("ia_modo", "nuvem") == "local" and acoes.ia_local_instalada():
                resposta = _conversar_local(texto, ao_acao, salvar, voz)
            else:
                resposta = _conversar(texto, ao_acao, salvar, voz, bloqueado, ao_frase)
            ao_terminar(resposta, None)
            if salvar:
                # revisa a conversa em segundo plano e guarda o que der para aprender
                import aprender
                aprender.revisar_em_segundo_plano()
        except ErroRede as e:
            # sem internet / NVIDIA fora: a IA do próprio celular responde
            if db.cfg("ia_local_reserva", "1") == "1" and acoes.ia_local_instalada():
                try:
                    ao_terminar(_conversar_local(texto, ao_acao, salvar, voz, motivo=str(e)), None)
                    return
                except Exception as e2:
                    ao_terminar(None, f"{e} (e a IA do celular também falhou: {e2})")
                    return
            ao_terminar(None, str(e))
        except ErroIA as e:
            ao_terminar(None, str(e))
        except Exception as e:  # nunca derruba o app
            try:
                import erros
                erros.registrar("conversa", e)
            except Exception:
                pass
            ao_terminar(None, f"Erro inesperado: {e}")
    threading.Thread(target=rodar, daemon=True).start()


MODO_VOZ = """

MODO CONVERSA POR VOZ (agora): o usuário está falando com você e vai OUVIR a resposta.
- Responda como numa ligação: 1 a 3 frases curtas, naturais, sem listas, sem markdown, sem emojis.
- Números e valores por extenso quando ajudar a fala ("trinta e cinco reais").
- Se a resposta precisar ser longa, dê o essencial e pergunte se ele quer mais detalhes.
- O texto que chega pode ter erros de transcrição: interprete pelo sentido.
- Fale como gente fala: frases curtas, contrações ("tá", "pra", "cê"), interjeições ("hmm", "eita", "ah")
  quando couber, ritmo de conversa. Nada que soe lido."""


# ---------------------------------------------------------------- agente: progresso e celular bloqueado
progresso = {"passo": ""}
FERRAMENTAS_TELA = {"abrir_app", "ver_tela", "tocar_tela", "escrever_tela", "rolar_tela", "botao_sistema",
                    "mensagem", "buscar_contato", "abrir_link", "pesquisar_web", "abrir_mapa", "ligar",
                    "compartilhar", "abrir_config"}
PEDE_APP = re.compile(r"\b(manda|mande|envia|envie|abre|abra|abrir|toca|toque|clica|clique|pesquisa|procura|"
                      r"posta|curte|responde|liga pr|whats|instagram|spotify|youtube|chrome|app)\w*", re.I)
# a resposta diz que fez/viu algo no celular? (se nenhuma ferramenta rodou, é invenção do modelo)
AFIRMA_ACAO = re.compile(r"\b(abri|abriu|abrindo|t[oô] vendo|t[aá] vendo|estou vendo|vendo a tela|vejo|toquei|"
                         r"tocou|cliquei|mandei|mandou|enviei|enviou|escrevi|escreveu|liguei|pesquisei|"
                         r"est[aá] aberto|t[aá] aberto|na aba|aparece na tela|feito|anotei|anotado|registrei|"
                         r"registrado|criei|criado|marquei|marcado|apaguei|apagado|removi|removido|atualizei|"
                         r"adicionei|agendei|agendado|coloquei|salvei|salvo|alterei|corrigi|corrigido|"
                         r"cancelei|cancelado|lancei|lançado)\b", re.I)
# pedido de AÇÃO (mexer nos dados): vai direto para o modelo forte, que erra bem menos
PEDE_ACAO = re.compile(r"\b(anot|marc|agend|regist|cri[ae]|apag|remov|exclu|delet|mud|corrig|alter|cancel|lembr|"
                       r"coloc|adicion|bot[ae]|gastei|paguei|recebi|comprei|d[ií]vida|empr[eé]st|transfer|lan[cç]|"
                       r"repet|copi|todo dia|todos os dias|semana|tarefa|compromisso|agenda|meta|h[aá]bito|"
                       r"or[cç]amento|nota)\w*", re.I)
AVISO_VAZIA = ("[Aviso do app, não do usuário: sua resposta veio VAZIA. Faça o que o usuário pediu usando as "
               "ferramentas (criar, apagar, registrar...) e depois responda em uma frase dizendo exatamente o que fez. "
               "Se faltar informação, pergunte.]")
AVISO_INVENTOU = ("[Aviso do app, não do usuário: você disse que fez ou viu algo no celular, mas NÃO chamou "
                  "nenhuma ferramenta, então isso não aconteceu. Faça de verdade agora chamando as ferramentas "
                  "(abrir_app, mensagem, ver_tela, tocar_tela...). Se não der, diga com sinceridade que não fez.]")

MODO_BLOQUEADO = """

CELULAR BLOQUEADO AGORA: o usuário falou a senha de voz, mas o celular continua bloqueado. Você só pode usar o
que é seu (agenda, tarefas, lembretes, finanças, hábitos, notas, memória, perguntas). Se o pedido precisar de
abrir app, mexer na tela, mandar mensagem, ligar ou pesquisar, NÃO tente: responda começando exatamente com
[DESBLOQUEAR] e uma frase curta dizendo o que vai fazer depois que ele desbloquear."""


def _guardar_rotina(pedido, app, feitos):
    """Tarefa em app que terminou bem (último passo de tela deu certo): guarda o caminho para a próxima vez."""
    try:
        tela = [f for f in feitos if f[0] in ("tocar_tela", "escrever_tela", "rolar_tela", "mensagem", "abrir_app")]
        if not app or len(tela) < 2 or not feitos[-1][2]:
            return
        passos = " > ".join(d for _n, d, ok in feitos if ok and _n != "ver_tela")
        db.salvar_rotina(app, pedido, passos[:400])
    except Exception as e:
        print(f"[ia] não guardei a rotina: {e}")


def _descreve_passo(nome, args):
    a = args or {}
    return {"abrir_app": f"abrindo {a.get('nome', 'o app')}", "ver_tela": "olhando a tela",
            "tocar_tela": f"tocando em {a.get('texto') or ('item ' + str(a.get('numero', '')))}",
            "escrever_tela": "escrevendo", "rolar_tela": "rolando a tela",
            "botao_sistema": f"botão {a.get('qual', '')}",
            "mensagem": f"abrindo a conversa com {a.get('numero', '')}",
            "buscar_contato": f"procurando {a.get('nome', '')} nos contatos"}.get(nome, ROTULOS.get(nome, nome))


def _conversar(texto, ao_acao, salvar, voz=False, bloqueado=False, ao_frase=None):
    _ultimo_pedido["texto"] = texto
    _ultimo_pedido["turno"] += 1
    import exemplos
    try:
        if exemplos.corrigido(texto, _ultimo_pedido.get("exemplo_id")):
            print("[ia] o usuário corrigiu o último pedido: exemplo marcado como ruim")
        _ultimo_pedido["exemplo_id"] = None
        dicas = exemplos.para_instrucoes(texto)
    except Exception as e:
        print(f"[ia] exemplos: {e}")
        dicas = ""
    import humor
    try:
        humor.ouvir(texto)
        sentir = humor.descricao()
        ajuste_temp = humor.ajuste_temperatura()
    except Exception as e:
        print(f"[ia] humor: {e}")
        sentir = ""
        ajuste_temp = 0.0
    msgs = [{"role": "system", "content": _sistema() + sentir + (MODO_VOZ if voz else "") +
             (MODO_BLOQUEADO if bloqueado else "") + dicas}]
    for m in db.historico(int(db.cfg("memoria_curta", "10") or 10)):
        c = m["conteudo"]
        msgs.append({"role": m["papel"], "content": c if len(c) <= 700 else c[:700] + "..."})
    conteudo = texto
    usou_ferramenta = False
    cobrancas = 0
    if PEDE_TELA.search(texto) and not bloqueado:
        # pergunta sobre a tela: o próprio app lê agora e entrega junto (não depende de a IA lembrar de chamar)
        r = executar("ver_tela", {})
        print(f"[ia] ver_tela automático: {'ok' if isinstance(r, dict) and r.get('ok') else 'ERRO'}")
        usou_ferramenta = True
        conteudo = (texto + "\n\n[Leitura da tela feita agora pelo app (ver_tela). Use isto e ignore erros de "
                    "tela de mensagens anteriores: " + _limpa(r, 5000) + "]")
    msgs.append({"role": "user", "content": conteudo})
    if salvar:
        db.salvar_msg("user", texto)

    usar_ferramentas = db.cfg("ferramentas", "1") != "0"
    grupos = _grupos_do_pedido(texto, _ultimo_pedido.get("grupos") or ())
    _ultimo_pedido["grupos"] = grupos
    ferramentas = _ferramentas_para(grupos, bloqueado)
    # pedido de fazer algo em app: já começa com o modelo forte (raciocina melhor em vários passos)
    agente = False  # vira True só quando a IA usar uma ferramenta de tela (conversa normal fica rápida)
    pode_agente = bool(PEDE_APP.search(texto)) and not bloqueado
    forte = bool(PEDE_ACAO.search(texto) or pode_agente) and not bloqueado
    vazias = 0
    agente_falhou = False
    feitos = []        # (ferramenta, descrição, ok) desta tarefa
    chamadas_ok = []   # (ferramenta, argumentos) que deram certo: viram exemplo se o pedido terminar bem
    app_da_tarefa = ""
    progresso["passo"] = "pensando"
    for passo in range(25):
        if passo >= 6 and not (agente or pode_agente):
            break
        usar = modelo_agente() if ((agente or forte) and not agente_falhou) else modelo()
        corpo = {"model": usar, "messages": msgs, "temperature": max(0.05, float(db.cfg("temperatura", "0.5") or 0.5) + ajuste_temp),
                 "max_tokens": 4096}
        if usar_ferramentas:
            corpo["tools"] = ferramentas
            corpo["tool_choice"] = "auto"
        t_chamada = time.time()
        # fala em fluxo só quando não há risco de ter falado algo errado antes da checagem (pedido de ação
        # sem ferramenta ainda pode precisar de cobrança: aí espera a resposta inteira)
        frases = Frases(ao_frase) if (ao_frase and (usou_ferramenta or not forte)) else None
        try:
            if frases:
                try:
                    r = _req_fluxo(corpo, frases, timeout=45 if usar != modelo() else 90)
                    frases.fim()
                except ErroIA as e:
                    if frases.ditas:
                        raise
                    print(f"[ia] stream falhou ({str(e)[:60]}); sem stream")
                    frases = None
                    r = _chat(dict(corpo, model=modelo()))
            elif usar != modelo():
                try:
                    r = _req("/chat/completions", corpo, timeout=40)
                except (ErroModelo, ErroRede) as e:
                    _modelos_ruins[usar] = time.time()
                    outro = _outro_forte(usar)
                    print(f"[ia] modelo de tarefas {usar} falhou ({str(e)[:60]}); tentando {outro or 'o normal'}")
                    try:
                        if not outro:
                            raise e
                        corpo["model"] = outro
                        r = _req("/chat/completions", corpo, timeout=40)
                        db.set_cfg("modelo_agente_auto", outro)
                    except (ErroModelo, ErroRede):
                        agente_falhou = True
                        corpo["model"] = modelo()
                        r = _chat(corpo)
            else:
                r = _chat(corpo)
        except ErroIA as e:
            # alguns modelos não aceitam ferramentas: tenta de novo sem elas
            if usar_ferramentas and ("tool" in str(e).lower() or "400" in str(e)):
                usar_ferramentas = False
                continue
            raise
        msg = r["choices"][0]["message"]
        if r["choices"][0].get("finish_reason") == "length" and not (msg.get("tool_calls") or []):
            print("[ia] resposta cortada no limite (o modelo pensou demais)")
            c = msg.get("content") or ""
            msg["content"] = c.split("</think>", 1)[1] if "</think>" in c else ("" if "<think>" in c else c)
        chamadas = msg.get("tool_calls") or []
        uso = r.get("usage") or {}
        print(f"[ia] {corpo['model'].split('/')[-1]}: {time.time() - t_chamada:.1f}s, "
              f"{uso.get('prompt_tokens', '?')} tokens de entrada, {len(chamadas)} ferramenta(s)")
        if frases and frases.ditas:
            _ultimo_pedido["falou_em_fluxo"] = True
        if not chamadas:
            resposta = (msg.get("content") or "").strip()
            # alguns modelos "pensam" em voz alta entre <think> e </think>
            if "</think>" in resposta:
                resposta = resposta.split("</think>", 1)[1].strip()
            if not resposta:
                # resposta vazia NUNCA vira "Feito.": cobra o modelo (já no forte) e, se insistir, admite
                if vazias < 2:
                    print("[ia] resposta vazia: cobrando o modelo")
                    vazias += 1
                    forte = True
                    msgs.append({"role": "user", "content": AVISO_VAZIA})
                    continue
                resposta = "Não consegui processar isso agora. Pode me pedir de novo, de outro jeito?"
            if not usou_ferramenta and not bloqueado and AFIRMA_ACAO.search(resposta):
                if cobrancas < 2:
                    # o modelo disse que fez sem fazer: cobra e obriga a usar as ferramentas
                    print("[ia] resposta afirmava uma ação sem ferramenta: cobrando o modelo")
                    cobrancas += 1
                    agente = True
                    msgs.append({"role": "assistant", "content": resposta})
                    msgs.append({"role": "user", "content": AVISO_INVENTOU})
                    continue
                resposta = ("Não consegui fazer isso agora: eu não cheguei a abrir nem ver o app de verdade. "
                            "Pode me pedir de novo?")
            progresso["passo"] = ""
            _guardar_rotina(texto, app_da_tarefa, feitos)
            if chamadas_ok and cobrancas == 0 and vazias == 0 and not bloqueado:
                try:
                    _ultimo_pedido["exemplo_id"] = exemplos.guardar(texto, chamadas_ok, resposta)
                except Exception as e:
                    print(f"[ia] não guardei o exemplo: {e}")
            if bloqueado and resposta.startswith("[DESBLOQUEAR]"):
                resposta = resposta.replace("[DESBLOQUEAR]", "", 1).strip() or "Desbloqueie que eu continuo."
                _ultimo_pedido["precisa_desbloquear"] = True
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
            progresso["passo"] = _descreve_passo(nome, args)
            usou_ferramenta = True
            if nome in FERRAMENTAS_TELA:
                agente = True  # mexeu em app: segue com o modelo forte e mais passos
                if "tela" not in grupos:
                    grupos |= {"tela", "celular"}
                    ferramentas = _ferramentas_para(grupos, bloqueado)
            if bloqueado and nome in FERRAMENTAS_TELA:
                res = {"ok": False, "erro": "celular bloqueado: responda com [DESBLOQUEAR]"}
            else:
                res = executar(nome, args)
            ok_passo = not (isinstance(res, dict) and res.get("ok") is False)
            try:
                humor.evento(nome, ok_passo, res, args)
            except Exception:
                pass
            feitos.append((nome, _descreve_passo(nome, args), ok_passo))
            if ok_passo and nome not in ("ver_tela", "listar_tarefas", "ver_agenda", "panorama", "listar_transacoes",
                                         "resumo_financeiro", "ver_memoria", "buscar_notas"):
                chamadas_ok.append((nome, args))
            if nome == "abrir_app":
                app_da_tarefa = (args or {}).get("nome", "") or app_da_tarefa
            elif nome == "mensagem" and not app_da_tarefa:
                app_da_tarefa = (args or {}).get("app", "whatsapp") or "whatsapp"
            try:
                db.registrar_passo(texto, nome, ok_passo, _descreve_passo(nome, args))
            except Exception:
                pass
            # diagnóstico no logcat: só o nome da ferramenta e se deu certo (nunca o conteúdo/dados)
            if isinstance(res, dict) and res.get("ok") is False:
                print(f"[ia] ferramenta {nome}: ERRO {str(res.get('erro', ''))[:200]}")
            else:
                print(f"[ia] ferramenta {nome}: ok")
            if ao_acao and nome in ROTULOS:
                ao_acao(ROTULOS[nome], res if isinstance(res, dict) else {"ok": True})
            msgs.append({"role": "tool", "tool_call_id": c.get("id", nome), "name": nome, "content": _limpa(res)})
    progresso["passo"] = ""
    resposta = "Fiz vários passos aqui, mas não consegui terminar. Pode conferir a tela e me pedir de novo?"
    if salvar:
        db.salvar_msg("assistant", resposta)
    return resposta


# ---------------------------------------------------------------- IA local (sem internet)
ACOES_LOCAIS = {
    "criar_tarefa": ("tarefa criada", lambda a: db.criar_tarefa(a.get("titulo") or "Tarefa", a.get("prazo") or "",
                                                                 a.get("hora") or "")),
    "criar_evento": ("compromisso marcado", lambda a: db.criar_evento(a.get("titulo") or "Compromisso",
                                                                       a.get("data") or db.hoje(),
                                                                       a.get("hora_ini") or "")),
    "registrar_gasto": ("transação registrada", lambda a: db.registrar_transacao(
        "saida", float(a.get("valor") or 0), a.get("categoria") or "Outros", a.get("descricao") or "")),
    "criar_nota": ("nota salva", lambda a: db.criar_nota(a.get("texto") or "")),
    "lembrar": ("aprendi algo sobre você", lambda a: db.lembrar(a.get("fato") or "", "geral")),
}
CONFIRMA_LOCAL = {"criar_tarefa": "Anotei a tarefa: {titulo}.", "criar_evento": "Marquei: {titulo}.",
                  "registrar_gasto": "Anotei o gasto de R$ {valor}.", "criar_nota": "Nota salva.",
                  "lembrar": "Guardei isso."}


def _prompt_local(texto, voz, ja_salvo=False):
    agora = datetime.now()
    nome = db.cfg("nome_usuario", "") or "o usuário"
    fatos = [m["fato"] for m in db.memorias()][:12]
    pan = db.panorama()
    tarefas = ", ".join(t["titulo"] + (f" {t['hora']}" if t["hora"] else "") for t in pan["tarefas_hoje"][:5])
    agenda = ", ".join(f"{e['hora_ini']} {e['titulo']}".strip() for e in pan["eventos_hoje"][:5])
    sistema = (
        f"Você é a Hope, assistente pessoal de {nome}. Responda em português do Brasil, em 1 a 3 frases curtas"
        f"{' e naturais, para ser ouvida (sem listas nem emojis)' if voz else ''}.\n"
        f"Agora: {DIAS[agora.weekday()]}, {agora:%Y-%m-%d %H:%M}. Você está SEM INTERNET, rodando no celular.\n"
        "Se o pedido for uma destas ações, responda SÓ com uma linha JSON, sem mais nada:\n"
        '{"acao":"criar_tarefa","titulo":"...","prazo":"AAAA-MM-DD","hora":"HH:MM"}\n'
        '{"acao":"criar_evento","titulo":"...","data":"AAAA-MM-DD","hora_ini":"HH:MM"}\n'
        '{"acao":"registrar_gasto","valor":35.5,"categoria":"Alimentação","descricao":"almoço"}\n'
        '{"acao":"criar_nota","texto":"..."}\n'
        '{"acao":"lembrar","fato":"..."}\n'
        "Para o resto (pesquisar, abrir apps, mexer na tela), diga que sem internet não dá agora.\n"
        f"Sobre {nome}: " + ("; ".join(fatos) or "nada ainda") + "\n"
        f"Hoje: tarefas: {tarefas or 'nenhuma'}; agenda: {agenda or 'livre'}.")
    partes = [f"<|im_start|>system\n{sistema[:2200]}<|im_end|>\n"]
    hist = db.historico(5)
    if ja_salvo and hist and hist[-1]["papel"] == "user":
        hist = hist[:-1]  # a fala atual já entrou no histórico antes da NVIDIA falhar
    for m in hist[-4:]:
        papel = "assistant" if m["papel"] == "assistant" else "user"
        partes.append(f"<|im_start|>{papel}\n{m['conteudo'][:300]}<|im_end|>\n")
    partes.append(f"<|im_start|>user\n{texto[:600]}<|im_end|>\n<|im_start|>assistant\n")
    return "".join(partes)


def _conversar_local(texto, ao_acao, salvar, voz=False, motivo=""):
    resposta = acoes.ia_local_responder(_prompt_local(texto, voz, ja_salvo=bool(motivo)))
    if "</think>" in resposta:
        resposta = resposta.split("</think>", 1)[1]
    resposta = resposta.strip()
    if salvar and not motivo:
        db.salvar_msg("user", texto)
    m = re.search(r"\{.*\}", resposta, re.S)
    if m and '"acao"' in m.group(0):
        try:
            a = json.loads(m.group(0))
            nome = a.get("acao")
            if nome in ACOES_LOCAIS:
                rotulo, f = ACOES_LOCAIS[nome]
                f(a)
                if ao_acao:
                    ao_acao(rotulo, {"ok": True})
                vals = {k: (str(v) if v is not None else "") for k, v in a.items()}
                if "valor" in a:
                    try:
                        vals["valor"] = f"{float(a['valor']):.2f}".replace(".", ",")
                    except (TypeError, ValueError):
                        pass
                resposta = CONFIRMA_LOCAL[nome].format_map(type("D", (dict,), {"__missing__": lambda s, k: ""})(vals))
        except (ValueError, TypeError):
            resposta = re.sub(r"\{.*\}", "", resposta, flags=re.S).strip()
    resposta = resposta or "Estou sem internet agora, mas anotei aqui."
    if ao_acao:
        ao_acao("sem internet: respondi com a IA do celular" if motivo else "IA do celular", {"ok": True})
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
