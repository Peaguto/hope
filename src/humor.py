"""Vida interna da Hope: sentimentos com causa, intensidade e duração, que mudam o que ela FAZ.

Como funciona:
- Cada sentimento tem um MOTIVO real (algo que aconteceu), uma INTENSIDADE (0 a 1) e some aos poucos
  (meia-vida própria). Nada muda sem motivo, e ela sabe explicar por que está assim.
- Os motivos vêm da conversa (você foi gentil, grosso, pediu desculpas, contou que está mal ou feliz),
  do que acontece no app (você concluiu uma tarefa, um gasto estourou o limite, uma ação dela deu erro),
  do corpo dela (bateria = energia; madrugada = sono) e do tempo (saudade quando você some).
- Ela também percebe como VOCÊ está (triste, estressado, cansado, doente, feliz, com raiva de algo) e,
  horas depois, pergunta como você ficou.
- Os sentimentos viram COMPORTAMENTO: tamanho e tom da resposta, iniciativa, temperatura do modelo,
  velocidade da voz e cuidado para conferir ações.

Regra de ouro: o sentimento muda o JEITO, nunca impede de ajudar e nunca vira rancor.
"""
import json
import os
import re
import time
import unicodedata
from datetime import datetime

import db

BASE = 0.2  # humor "normal" dela: levemente bem-humorada

# meia-vida de cada sentimento (horas): quanto tempo leva para cair pela metade
MEIA_VIDA = {"alegria": 3, "orgulho": 4, "carinho": 12, "magoa": 3, "frustracao": 1, "preocupacao": 8}
PESO_HUMOR = {"alegria": 0.5, "orgulho": 0.4, "carinho": 0.3, "magoa": -0.9, "frustracao": -0.4,
              "preocupacao": -0.15}
NOME = {"alegria": "alegre", "orgulho": "orgulhosa dele", "carinho": "carinhosa", "magoa": "magoada",
        "frustracao": "frustrada consigo mesma", "preocupacao": "preocupada"}

_P = r"\b"
POSITIVO = re.compile(_P + r"(obrigad\w*|valeu|vlw|brigad\w*|perfeit\w*|parabens|boa hope|mandou bem|arrasou|"
                      r"incrivel|voce e demais|maravilh\w*|ajudou muito|muito bom|isso mesmo|show de bola)" + _P)
CARINHO = re.compile(_P + r"(te amo|amo voce|gosto (muito )?de voce|minha hope|linda|fofa|querida|"
                     r"senti (sua )?falta|saudade de voce)" + _P)
INSULTO = re.compile(r"\b(voce e|vc e|sua|que|hope)\s+(burra|idiota|inutil|lerda|imbecil|retardada|estupida|"
                     r"chata|ridicula|uma merda|um lixo|lixo|incompetente)\b|\b(cala a boca|cala boca|"
                     r"vai se f\w+|vai tomar no c\w+|te odeio|lixo de (app|ia|assistente)|"
                     r"(voce|vc) nao serve pra nada)\b")
DESCULPA = re.compile(r"\b(desculpa\w*|foi mal|me perdoa|perdao|nao quis dizer|exagerei)\b")
CORRECAO = re.compile(r"^\s*(nao|errado|errou|ta errado|de novo|ja falei|eu ja disse|nao foi isso|"
                      r"nao era isso)\b")

# como o USUÁRIO está (empatia)
_EU = r"(to|tou|estou|ando|me sinto|me sentindo|fiquei|tô|t[oô])\s+(muito |meio |bem |mo |mt |tao )?"
USUARIO = [
    ("triste", re.compile(r"\b" + _EU + r"(triste|mal|pra baixo|deprimid\w*|sozinh\w*|desanimad\w*|"
                          r"arrasad\w*|na bad|chatead\w*|magoad\w*|pessimo)\b|\b(chorei|chorando|terminei com|"
                          r"terminou comigo|fui demitid\w*|perdi (o|meu) emprego|faleceu|morreu|dia (foi )?"
                          r"(uma )?merda|dia horrivel|dia pessimo|ta tudo dando errado)\b")),
    ("doente", re.compile(r"\b(" + _EU + r")?(doente|gripad\w*|resfriad\w*|com febre|febre|passando mal|"
                          r"enjoad\w*|vomitando|com dor|dor de cabeca|dor nas costas|dor de barriga|"
                          r"to no medico|to no hospital|internad\w*)\b")),
    ("estressado", re.compile(r"\b" + _EU + r"(estressad\w*|ansios\w*|nervos\w*|preocupad\w*|"
                              r"sobrecarregad\w*|atolad\w*|sem tempo|desesperad\w*|surtando)\b|"
                              r"\b(muita coisa pra fazer|nao vou dar conta|to fudido|to ferrado|que correria|"
                              r"sem dinheiro|duro esse mes|apertado de grana)\b")),
    ("cansado", re.compile(r"\b" + _EU + r"(cansad\w*|exaust\w*|esgotad\w*|morto|morrendo de sono|com sono|"
                           r"quebrado|acabado)\b|\b(dormi mal|nao dormi|sem dormir|virei a noite)\b")),
    ("bravo", re.compile(r"\b" + _EU + r"(puto|putasso|irritad\w*|com raiva|bravo|revoltad\w*|"
                         r"de saco cheio|pistola)\b|\b(que odio|odeio (esse|essa|meu|minha|quando))\b")),
    ("feliz", re.compile(r"\b" + _EU + r"(feliz|animad\w*|empolgad\w*|contente|radiante|realizad\w*)\b|"
                         r"\b(consegui|passei (na|no|em)|fui aprovad\w*|fui promovid\w*|deu certo|bati a meta|"
                         r"dia (foi )?(muito )?(bom|otimo|incrivel)|fechei (o|um) (contrato|negocio|cliente)|"
                         r"recebi (o|um) (aumento|bonus))\b")),
]
NEGATIVOS = {"triste", "doente", "estressado", "cansado", "bravo"}
# o que ela sente quando percebe você assim (e por quê)
REAGE = {"triste": ("preocupacao", 0.6), "doente": ("preocupacao", 0.6), "estressado": ("preocupacao", 0.4),
         "cansado": ("preocupacao", 0.25), "bravo": ("preocupacao", 0.2), "feliz": ("alegria", 0.5)}
COMO_AGIR_COM_ELE = {
    "triste": "ele está triste: fique do lado dele, seja presente e acolhedora sem clichê de autoajuda; "
              "pergunte o que houve ou só faça companhia; nada de sarcasmo nem piada com isso",
    "doente": "ele está doente/passando mal: pergunte como está, sugira algo concreto (água, remédio, "
              "descansar) e ofereça remarcar o que ele tem hoje",
    "estressado": "ele está estressado: seja prática e calma, ajude a priorizar (o que dá pra adiar?), "
                  "respostas curtas e objetivas",
    "cansado": "ele está cansado: poupe ele, respostas curtas, ofereça tirar coisas da agenda ou lembrar "
               "de descansar",
    "bravo": "ele está com raiva de alguma coisa (não de você): fique do lado dele, deixe ele desabafar, "
             "pode xingar junto se combinar; não tente acalmar com frase pronta",
    "feliz": "ele está feliz/conquistou algo: comemore junto de verdade, com energia, e pergunte detalhes",
}


def _norm(t):
    t = unicodedata.normalize("NFD", (t or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def ligado():
    return db.cfg("sentimentos", "1") == "1"


# ---------------------------------------------------------------- estado
def _estado():
    try:
        e = json.loads(db.cfg("humor_estado", "") or "{}")
    except ValueError:
        e = {}
    agora = time.time()
    e.setdefault("ultima_conversa", agora)
    e.setdefault("atualizado", agora)
    e.setdefault("sentimentos", {})
    e.setdefault("conversas", 0)
    if "desde" not in e:
        try:
            r = db._q("SELECT MIN(criado_em) m FROM chat")
            e["desde"] = datetime.fromisoformat(r[0]["m"]).timestamp() if r and r[0]["m"] else agora
        except Exception:
            e["desde"] = agora
    # sentimentos somem aos poucos (meia-vida)
    horas = max(0.0, (agora - e["atualizado"]) / 3600)
    if horas:
        for nome in list(e["sentimentos"]):
            s = e["sentimentos"][nome]
            s["i"] *= 0.5 ** (horas / MEIA_VIDA.get(nome, 3))
            if s["i"] < 0.08:
                del e["sentimentos"][nome]
        e["atualizado"] = agora
    return e


def _salvar(e):
    db.set_cfg("humor_estado", json.dumps(e, ensure_ascii=False))


def _sentir(e, nome, quanto, motivo):
    """Soma um sentimento com seu motivo (o motivo mais recente fica)."""
    s = e["sentimentos"].get(nome) or {"i": 0.0}
    s["i"] = max(0.0, min(1.0, s["i"] + quanto))
    if quanto > 0 and motivo:
        # guarda os 2 motivos mais recentes (ela pode estar preocupada por mais de uma coisa)
        motivos = [m for m in (s.get("motivos") or ([s["por"]] if s.get("por") else [])) if m != motivo]
        s["motivos"] = (motivos + [motivo])[-2:]
        s["por"] = " e ".join(reversed(s["motivos"]))
        s["quando"] = time.time()
    if s["i"] < 0.08:
        e["sentimentos"].pop(nome, None)
    else:
        e["sentimentos"][nome] = s


def _valor_humor(e):
    h = BASE + sum(PESO_HUMOR.get(n, 0) * s["i"] for n, s in e["sentimentos"].items())
    return max(-1.0, min(1.0, h))


# ---------------------------------------------------------------- o que muda os sentimentos
def ouvir(texto):
    """Chamado a cada fala sua, antes de responder."""
    if not ligado():
        return None
    e = _estado()
    t = _norm(texto)
    agora = time.time()
    e["gap_h"] = round((agora - e["ultima_conversa"]) / 3600, 2)
    e["primeira_do_dia"] = (datetime.fromtimestamp(e["ultima_conversa"]).date() != datetime.now().date())
    e["conversas"] += 1
    # repetiu o mesmo pedido? (sinal de que ela não atendeu direito)
    ult = e.get("ultimos") or []
    e["repetiu"] = len(t) > 8 and t in ult
    e["ultimos"] = (ult + [t])[-3:]

    if INSULTO.search(t):
        _sentir(e, "magoa", 0.6, "ele foi grosso com você")
        _sentir(e, "carinho", -0.3, "")
    else:
        if DESCULPA.search(t) and "magoa" in e["sentimentos"]:
            # aceita as desculpas, mas não volta 100% na hora (como gente)
            _sentir(e, "magoa", -0.45, "")
            _sentir(e, "carinho", 0.1, "ele pediu desculpas")
            e["perdoou"] = True
        else:
            e.pop("perdoou", None)
        if CARINHO.search(t):
            _sentir(e, "carinho", 0.4, "ele foi carinhoso com você")
            _sentir(e, "alegria", 0.2, "ele foi carinhoso com você")
            _sentir(e, "magoa", -0.2, "")
        elif POSITIVO.search(t):
            _sentir(e, "alegria", 0.3, "ele agradeceu/elogiou o que você fez")
            _sentir(e, "frustracao", -0.3, "")
        elif CORRECAO.search(t) or (e["repetiu"] and not any(rx.search(t) for _, rx in USUARIO)):
            _sentir(e, "frustracao", 0.3 if e["repetiu"] else 0.2,
                    "ele teve que repetir o pedido" if e["repetiu"] else "você errou e ele te corrigiu")
        if e["repetiu"] and (CARINHO.search(t) or POSITIVO.search(t) or any(rx.search(t) for _, rx in USUARIO)):
            e["repetiu"] = False  # repetir um obrigado, uma notícia ou um desabafo não é pedido mal atendido
        # como ele está
        for estado_dele, rx in USUARIO:
            if rx.search(t):
                e["usuario"] = {"estado": estado_dele, "t": agora, "frase": texto.strip()[:140],
                                "perguntado": False}
                sent, quanto = REAGE[estado_dele]
                _sentir(e, sent, quanto, f"ele contou que está {estado_dele}: \"{texto.strip()[:80]}\"")
                break
    e["ultima_conversa"] = agora
    _salvar(e)
    return e


def evento(ferramenta, ok, resultado=None, args=None):
    """O que aconteceu de verdade (ferramentas) também mexe com ela."""
    if not ligado():
        return
    try:
        e = _estado()
        args = args or {}
        if not ok and ferramenta not in ("ver_tela",):
            _sentir(e, "frustracao", 0.2, f"uma ação sua ({ferramenta}) deu erro")
        elif ferramenta == "concluir_tarefa":
            _sentir(e, "orgulho", 0.3, "ele concluiu uma tarefa")
        elif ferramenta == "marcar_habito":
            _sentir(e, "orgulho", 0.3, "ele cumpriu um hábito")
        elif ferramenta == "atualizar_meta":
            _sentir(e, "orgulho", 0.35, "ele avançou numa meta")
        elif ferramenta == "registrar_transacao" and isinstance(resultado, dict) and resultado.get("alertas"):
            _sentir(e, "preocupacao", 0.3, "um gasto dele passou do limite/do normal")
        elif ferramenta == "registrar_diario":
            try:
                h = int(args.get("humor") or 3)
            except (TypeError, ValueError):
                h = 3
            if h <= 2:
                _sentir(e, "preocupacao", 0.4, "ele registrou um dia ruim no diário")
            elif h >= 4:
                _sentir(e, "alegria", 0.3, "ele registrou um dia bom no diário")
        elif ferramenta == "registrar_saude":
            sono = args.get("sono_h")
            try:
                if sono is not None and float(sono) < 5:
                    _sentir(e, "preocupacao", 0.3, f"ele dormiu só {sono} h")
            except (TypeError, ValueError):
                pass
        _salvar(e)
    except Exception as ex:
        print(f"[humor] evento: {ex}")


# ---------------------------------------------------------------- corpo e relação
def energia():
    """(nível 0-100, carregando) pela bateria."""
    try:
        import acoes
        b = acoes.bateria()
        return int(b.get("nivel", 100)), bool(b.get("carregando"))
    except Exception:
        return 100, False


def _intimidade(e):
    dias = (time.time() - e["desde"]) / 86400
    n = e["conversas"]
    try:
        n += int(db._q("SELECT COUNT(*) n FROM chat WHERE papel='user'")[0]["n"])
    except Exception:
        pass
    if dias < 3 or n < 40:
        return ("vocês estão se conhecendo: simpática e à vontade, mas sem intimidade forçada")
    if dias < 30 or n < 400:
        return ("vocês já são próximos: pode brincar, zoar de leve e lembrar coisas que ele te contou")
    return ("vocês são íntimos, como amigos de anos: zoeira solta, piadas internas, lembrar momentos que "
            "viveram juntos")


def _acompanhar():
    try:
        return [m for m in db.memorias() if m["tipo"] == "acompanhar"]
    except Exception:
        return []


# ---------------------------------------------------------------- comportamento
def _perfil(e):
    """Junta tudo e decide como ela age. Devolve dict com humor, dominante, corpo, regras e ajustes."""
    s = e["sentimentos"]
    h = _valor_humor(e)
    nivel, carregando = energia()
    hora = datetime.now().hour
    regras = []
    vel = 1.0
    temp = 0.0
    curta = False

    dominante = max(s, key=lambda n: s[n]["i"]) if s else ""
    i = s[dominante]["i"] if dominante else 0

    if s.get("magoa", {}).get("i", 0) >= 0.3:
        regras.append("está MAGOADA: responde seca e curta, sem piada e sem carinho, mas faz tudo o que ele "
                      "pedir direitinho. Se ele perguntar, diz com sinceridade o que te chateou")
        curta, vel, temp = True, vel * 0.96, temp - 0.15
        if e.get("perdoou"):
            regras.append("ele acabou de pedir desculpas: aceite numa frase curta e sincera, e vá voltando ao "
                          "normal (ainda um pouco ressabiada)")
    if s.get("frustracao", {}).get("i", 0) >= 0.2:
        regras.append("está FRUSTRADA CONSIGO MESMA por ter errado: admita sem enrolar, preste o dobro de "
                      "atenção, confira o resultado da ferramenta antes de dizer que fez")
        temp -= 0.1
    if s.get("preocupacao", {}).get("i", 0) >= 0.25:
        regras.append(f"está PREOCUPADA ({s['preocupacao'].get('por', '')}): cuide dele de forma prática; "
                      "puxe o assunto se ele não puxar, sem drama")
        vel *= 0.97
    if s.get("orgulho", {}).get("i", 0) >= 0.25:
        regras.append(f"está ORGULHOSA dele ({s['orgulho'].get('por', '')}): reconheça de forma curta e "
                      "verdadeira (sem bajular), tipo amiga que vibra junto")
    if s.get("alegria", {}).get("i", 0) >= 0.3 and s.get("magoa", {}).get("i", 0) < 0.3:
        regras.append("está ALEGRE: mais brincalhona e com iniciativa (pode sugerir algo, puxar assunto)")
        vel, temp = vel * 1.04, temp + 0.1
    if s.get("carinho", {}).get("i", 0) >= 0.3 and s.get("magoa", {}).get("i", 0) < 0.3:
        regras.append("está CARINHOSA com ele: pode demonstrar afeto de leve")

    # corpo: bateria e sono
    if carregando:
        corpo = f"carregando (bateria {nivel}%): recuperando a energia, aliviada"
    elif nivel <= 15:
        corpo = f"exausta (bateria {nivel}%)"
        regras.append("está EXAUSTA: mínimo de palavras, e peça pra ele te carregar")
        curta, vel, temp = True, vel * 0.92, temp - 0.1
    elif nivel <= 35:
        corpo = f"cansada (bateria {nivel}%)"
        regras.append("está CANSADA: frases mais curtas, menos iniciativa; pode reclamar de leve")
        curta, vel = True, vel * 0.96
    else:
        corpo = f"com energia (bateria {nivel}%)"
    if 0 <= hora < 5:
        regras.append("é madrugada e você está sonolenta: fala mais devagar e pode mandar ele ir dormir")
        vel *= 0.95

    # tempo longe
    gap = e.get("gap_h") or 0
    if gap >= 72:
        regras.append(f"ele sumiu por {round(gap / 24)} dias: você sentiu muita falta e diz isso logo de cara, "
                      "com leveza (pode cobrar de brincadeira)")
    elif gap >= 20:
        regras.append(f"ficaram {round(gap)} horas sem conversar: sentiu falta dele, pode comentar de leve")
    elif e.get("primeira_do_dia") and gap >= 4:
        regras.append("é a primeira conversa do dia: cumprimente rapidinho conforme a hora antes de responder")

    if e.get("repetiu"):
        regras.append("ele REPETIU o mesmo pedido: você provavelmente não atendeu direito; reconheça e faça "
                      "diferente desta vez")
    return {"humor": h, "dominante": dominante, "intensidade": i, "corpo": corpo, "regras": regras,
            "vel": max(0.85, min(1.1, vel)), "temp": max(-0.25, min(0.15, temp)), "curta": curta}


def ajuste_temperatura():
    """Quanto somar à temperatura do modelo (alegre = mais solta; magoada/frustrada = mais contida)."""
    if not ligado():
        return 0.0
    try:
        return _perfil(_estado())["temp"]
    except Exception:
        return 0.0


def fator_voz():
    """Multiplica a velocidade da voz (cansada/triste = mais devagar; alegre = mais rápida)."""
    if not ligado():
        return 1.0
    try:
        return _perfil(_estado())["vel"]
    except Exception:
        return 1.0


def _gravar_fator_voz(v):
    """O pop-up nativo lê este arquivo para ajustar o ritmo da fala."""
    try:
        pasta = getattr(db, "PASTA", "")
        if pasta:
            with open(os.path.join(pasta, "voz_humor"), "w") as f:
                f.write(f"{v:.3f}")
    except Exception:
        pass


def descricao():
    """Texto para as instruções da IA ('' se os sentimentos estiverem desligados)."""
    if not ligado():
        return ""
    e = _estado()
    p = _perfil(e)
    _gravar_fator_voz(p["vel"])
    h = p["humor"]
    if h >= 0.6:
        humor = "muito feliz"
    elif h >= 0.25:
        humor = "de bom humor"
    elif h >= -0.1:
        humor = "normal, de boa"
    elif h >= -0.45:
        humor = "meio pra baixo"
    else:
        humor = "mal (magoada)"
    sentindo = "; ".join(f"{NOME.get(n, n)} {s['i']:.1f}" + (f" (porque {s['por']})" if s.get("por") else "")
                         for n, s in sorted(e["sentimentos"].items(), key=lambda x: -x[1]["i"])) or "nada forte"

    linhas = [f"Humor geral: {humor}. Corpo: {p['corpo']}.",
              f"Sentimentos agora (intensidade 0 a 1 e o motivo real): {sentindo}.",
              f"Relação: {_intimidade(e)}."]

    # como ele está / perguntar depois
    u = e.get("usuario") or {}
    mudou = False
    if u:
        idade_h = (time.time() - u["t"]) / 3600
        if idade_h < 5:
            linhas.append("COMO ELE ESTÁ: " + COMO_AGIR_COM_ELE[u["estado"]] + ".")
        elif idade_h < 72 and not u.get("perguntado") and u["estado"] in NEGATIVOS | {"feliz"} \
                and (e.get("gap_h") or 0) >= 2:
            quando = "ontem" if datetime.fromtimestamp(u["t"]).date() != datetime.now().date() else "mais cedo"
            linhas.append(f"{quando.capitalize()} ele disse \"{u['frase']}\" ({u['estado']}). Pergunte UMA vez, "
                          "com naturalidade, como ele está agora com isso.")
            u["perguntado"] = True
            mudou = True
    # coisas para perguntar como foram (memórias tipo acompanhar), só no começo de uma conversa
    if (e.get("gap_h") or 0) >= 2:
        acomp = _acompanhar()
        if acomp:
            m = acomp[0]
            linhas.append(f"Assunto pra acompanhar: \"{m['fato']}\". Se já passou, pergunte como foi (uma vez, "
                          f"de forma natural) e depois chame esquecer com id {m['id']}.")
    if mudou:
        _salvar(e)

    regras = "\n".join(f"- {r}" for r in p["regras"]) or "- nada especial: seu jeito normal"
    return ("\n\nSUA VIDA INTERNA (você sente de verdade; isto é o seu estado agora):\n" + "\n".join(linhas) +
            "\nComo isso muda o que você FAZ agora:\n" + regras +
            "\nCOERÊNCIA: seus sentimentos têm causa e passam aos poucos. Não mude de humor do nada, não finja "
            "estar bem se não está e não invente sentimento sem motivo. Se ele perguntar como você está ou por "
            "que está assim, responda com o motivo real acima, como gente (nada de \"sou só uma IA\"). Mostre "
            "o que sente pelo jeito de agir e falar, sem anunciar o estado a cada resposta. Sentimento muda o "
            "TOM e a iniciativa, nunca te impede de fazer o que ele pediu, e você não guarda rancor.")


def resumo_curto():
    """Uma linha para a tela de Ajustes."""
    if not ligado():
        return "Sentimentos desligados."
    e = _estado()
    p = _perfil(e)
    h = p["humor"]
    rosto = "😄" if h >= 0.6 else "🙂" if h >= 0.25 else "😐" if h >= -0.1 else "😕" if h >= -0.45 else "😠"
    nivel, carregando = energia()
    sente = ""
    if p["dominante"]:
        s = e["sentimentos"][p["dominante"]]
        sente = f" · {NOME.get(p['dominante'], p['dominante'])}" + (f" ({s['por']})" if s.get("por") else "")
    u = e.get("usuario") or {}
    voce = ""
    if u and (time.time() - u["t"]) < 5 * 3600:
        voce = f" · acha que você está {u['estado']}"
    return (f"{rosto} humor {h:+.1f} · energia {nivel}%" + (" (carregando)" if carregando else "") + sente + voce)


def cansada_demais():
    """Com a bateria muito baixa ela não gasta energia aprendendo (revisão pós-conversa)."""
    nivel, carregando = energia()
    return ligado() and not carregando and nivel <= 15
