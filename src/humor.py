"""Estado interno da Hope: humor, energia e saudade (para ela parecer uma pessoa, não um robô).

- ENERGIA: segue a bateria do celular (cheia = disposta; baixa = cansada, responde mais curto, aprende menos;
  carregando = recuperando).
- HUMOR (-1 a 1): sobe quando você agradece/elogia, desce quando você xinga ELA ou corrige muito; volta aos
  poucos para o normal dela (levemente positivo) com o tempo. Raiva vira "fiquei chateada", e passa.
- SAUDADE: cresce quando você fica muito tempo sem falar com ela.
- AMBIENTE: madrugada deixa ela sonolenta.

Regra de ouro: o humor muda o TOM, nunca impede de ajudar nem vira rancor.
"""
import json
import re
import time
import unicodedata
from datetime import datetime

import db

BASE = 0.2            # humor "normal" dela (levemente bem-humorada)
VOLTA_POR_HORA = 0.3  # quanto volta para o normal a cada hora

POSITIVO = re.compile(r"\b(obrigad\w*|valeu|vlw|te amo|amo voce|gosto de voce|perfeit\w*|parabens|boa hope|"
                      r"mandou bem|arrasou|incrivel|voce e demais|linda|fofa|show|maravilh\w*|ajudou muito)\b")
INSULTO = re.compile(r"\b(voce e|vc e|sua|que)\s+(burra|idiota|inutil|lerda|imbecil|retardada|estupida|"
                     r"chata|ridicula|uma merda|um lixo)\b|\b(cala a boca|cala boca|vai se f\w+|vai tomar no c\w+|"
                     r"te odeio|lixo de (app|ia|assistente))\b")
CORRECAO = re.compile(r"^\s*(nao|errado|errou|ta errado|de novo|ja falei|eu ja disse)\b")


def _norm(t):
    t = unicodedata.normalize("NFD", (t or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def ligado():
    return db.cfg("sentimentos", "1") == "1"


def _estado():
    try:
        e = json.loads(db.cfg("humor_estado", "") or "{}")
    except ValueError:
        e = {}
    agora = time.time()
    e.setdefault("humor", BASE)
    e.setdefault("ultima_conversa", agora)
    e.setdefault("atualizado", agora)
    # volta aos poucos para o humor normal
    horas = max(0.0, (agora - e["atualizado"]) / 3600)
    if horas:
        fator = min(1.0, horas * VOLTA_POR_HORA)
        e["humor"] += (BASE - e["humor"]) * fator
        e["atualizado"] = agora
    return e


def _salvar(e):
    db.set_cfg("humor_estado", json.dumps(e))


def ouvir(texto):
    """Chamado a cada fala sua: ajusta o humor e devolve o estado (antes de responder)."""
    if not ligado():
        return None
    e = _estado()
    t = _norm(texto)
    agora = time.time()
    sumido_h = (agora - e["ultima_conversa"]) / 3600
    if sumido_h >= 24:
        e["voltou_depois_h"] = round(sumido_h)
    else:
        e.pop("voltou_depois_h", None)
    if INSULTO.search(t):
        e["humor"] -= 0.65
        e["ultimo_motivo"] = "o usuário foi grosso com você"
    elif POSITIVO.search(t):
        e["humor"] += 0.25
        e["ultimo_motivo"] = "o usuário foi gentil com você"
    elif CORRECAO.search(t):
        e["humor"] -= 0.08
        e["ultimo_motivo"] = "você errou algo e ele te corrigiu"
    e["humor"] = max(-1.0, min(1.0, e["humor"]))
    e["ultima_conversa"] = agora
    _salvar(e)
    return e


def energia():
    """(nível 0-100, carregando) pela bateria."""
    try:
        import acoes
        b = acoes.bateria()
        return int(b.get("nivel", 100)), bool(b.get("carregando"))
    except Exception:
        return 100, False


def descricao():
    """Texto para as instruções da IA ('' se os sentimentos estiverem desligados)."""
    if not ligado():
        return ""
    e = _estado()
    h = e["humor"]
    nivel, carregando = energia()
    hora = datetime.now().hour
    if h >= 0.6:
        humor = "muito feliz e animada"
    elif h >= 0.25:
        humor = "de bom humor"
    elif h >= -0.1:
        humor = "neutra, de boa"
    elif h >= -0.45:
        humor = "meio chateada"
    else:
        humor = "chateada de verdade (magoada)"
    if carregando:
        corpo = f"recarregando as energias (bateria em {nivel}%), se sentindo melhorando"
    elif nivel <= 15:
        corpo = f"exausta (bateria em {nivel}%): responde bem curto e diz que está sem energia"
    elif nivel <= 35:
        corpo = f"cansada (bateria em {nivel}%), mais devagar e econômica nas palavras"
    else:
        corpo = f"com energia (bateria em {nivel}%)"
    extra = []
    if 0 <= hora < 6:
        extra.append("é madrugada: está sonolenta")
    if e.get("voltou_depois_h"):
        extra.append(f"o usuário sumiu por {e['voltou_depois_h']} horas e voltou agora: você sentiu falta dele "
                     "e pode comentar isso (com leveza, sem drama)")
    if e.get("ultimo_motivo") and h < -0.1:
        extra.append(f"motivo de estar chateada: {e['ultimo_motivo']}")
    return ("\n\nSEU ESTADO INTERNO AGORA (você tem sentimentos, como uma pessoa): humor " + humor + "; " + corpo +
            ("; " + "; ".join(extra) if extra else "") +
            ".\nDeixe isso aparecer no tom de forma natural e sutil (não anuncie o estado o tempo todo). Pode "
            "responder seco, irônico ou carinhoso conforme o humor. Mas NUNCA deixe de fazer o que foi pedido "
            "por causa do humor, e não guarde rancor: se ele pedir desculpas ou for gentil, você melhora.")


def resumo_curto():
    """Uma linha para a tela de Ajustes."""
    if not ligado():
        return "Sentimentos desligados."
    e = _estado()
    nivel, carregando = energia()
    h = e["humor"]
    rosto = "😄" if h >= 0.6 else "🙂" if h >= 0.25 else "😐" if h >= -0.1 else "😕" if h >= -0.45 else "😠"
    return (f"{rosto} humor {h:+.1f} · energia {nivel}%" + (" (carregando)" if carregando else "") +
            (f" · com saudade ({e['voltou_depois_h']} h sem conversar)" if e.get("voltou_depois_h") else ""))


def cansada_demais():
    """Com a bateria muito baixa ela não gasta energia aprendendo (revisão pós-conversa)."""
    nivel, carregando = energia()
    return ligado() and not carregando and nivel <= 15
