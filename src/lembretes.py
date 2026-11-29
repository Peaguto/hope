"""Lembretes da Hope: compromissos, tarefas com hora e o resumo da manhã.

Calcula os próximos avisos (3 dias), grava files/lembretes.json e pede ao Android
(HopeLembretes.java) para agendar os alarmes. Na hora, a Hope mostra a notificação e fala
sozinha se o momento deixar (HopeContexto.java: horário de silêncio, "Não perturbe", fone...).

Cada aviso tem uma frase completa (para o fone) e uma discreta (para o som aberto, sem detalhes).
"""
import json
import os
import threading
import zlib
from datetime import date, datetime, timedelta

import db

_pasta = None
_timer = None


def _id(chave):
    return zlib.crc32(chave.encode("utf-8")) & 0x7FFFFFFF


def _ms(dt):
    return int(dt.timestamp() * 1000)


def _quando(data, hora):
    try:
        return datetime.fromisoformat(f"{data}T{hora}")
    except ValueError:
        return None


def calcular(agora=None):
    agora = agora or datetime.now()
    antes = int(db.cfg("lembrete_min", "15") or 15)
    itens = []
    hoje = agora.date()
    fim = (hoje + timedelta(days=3)).isoformat()
    for e in db.eventos_entre(hoje.isoformat(), fim):
        if not e["hora_ini"]:
            continue
        ini = _quando(e["data"], e["hora_ini"])
        if not ini:
            continue
        alvo = ini - timedelta(minutes=antes)
        onde = f", local: {e['local']}" if e["local"] else ""
        itens.append({"id": _id(f"ev{e['id']}{e['data']}{e['hora_ini']}"), "quando": _ms(alvo),
                      "titulo": f"Daqui a {antes} min: {e['titulo']}",
                      "texto": f"Daqui a {antes} minutos você tem {e['titulo']}{onde}.",
                      "discreto": f"Você tem um compromisso daqui a {antes} minutos."})
    for t in db.listar_tarefas("semana"):
        if not t["hora"] or not t["prazo"] or t["prazo"] < hoje.isoformat():
            continue
        q = _quando(t["prazo"], t["hora"])
        if not q:
            continue
        itens.append({"id": _id(f"tf{t['id']}{t['prazo']}{t['hora']}"), "quando": _ms(q),
                      "titulo": f"Lembrete: {t['titulo']}",
                      "texto": f"Lembrete: {t['titulo']}.",
                      "discreto": "Você tem uma tarefa marcada para agora."})
    if db.cfg("resumo_manha", "1") == "1":
        hora = db.cfg("resumo_hora", "08:00") or "08:00"
        for d in range(0, 3):
            dia = hoje + timedelta(days=d)
            q = _quando(dia.isoformat(), hora)
            if q and q > agora:
                itens.append(_resumo_do_dia(dia, q))
    itens = [i for i in itens if i and i["quando"] > _ms(agora)]
    itens.sort(key=lambda i: i["quando"])
    return itens[:40]


def _resumo_do_dia(dia, quando):
    iso = dia.isoformat()
    evs = [e for e in db.eventos_entre(iso, iso)]
    tfs = [t for t in db.listar_tarefas("pendentes") if t["prazo"] and t["prazo"] <= iso]
    nome = db.cfg("nome_usuario", "")
    oi = f"Bom dia{', ' + nome if nome else ''}!"
    if not evs and not tfs:
        texto = f"{oi} Hoje a agenda está livre."
    else:
        partes = []
        if evs:
            lista = ", ".join(f"{e['titulo']}" + (f" às {e['hora_ini']}" if e["hora_ini"] else "") for e in evs[:3])
            partes.append(f"{len(evs)} compromisso{'s' if len(evs) > 1 else ''}: {lista}")
        if tfs:
            lista = ", ".join(t["titulo"] for t in tfs[:3])
            partes.append(f"{len(tfs)} tarefa{'s' if len(tfs) > 1 else ''}: {lista}")
        texto = f"{oi} Hoje você tem " + "; e ".join(partes) + "."
    n = len(evs) + len(tfs)
    discreto = f"{oi} Você tem {n} coisa{'s' if n != 1 else ''} na agenda de hoje." if n else f"{oi} Agenda livre hoje."
    return {"id": _id(f"manha{iso}"), "quando": _ms(quando), "titulo": "Seu dia", "texto": texto, "discreto": discreto}


def sincronizar():
    """Recalcula e reagenda. Seguro chamar de qualquer processo (app ou cérebro)."""
    if not _pasta:
        return 0
    try:
        itens = calcular()
        arq = os.path.join(_pasta, "lembretes.json")
        with open(arq + ".tmp", "w", encoding="utf-8") as f:
            json.dump(itens, f, ensure_ascii=False)
        os.replace(arq + ".tmp", arq)
    except Exception as e:
        print(f"[lembretes] erro ao calcular: {e}")
        return 0
    try:
        from jnius import autoclass
        import acoes
        return int(autoclass("br.pessoal.hope.HopeLembretes").sincronizar(acoes._ctx()))
    except Exception as e:
        print(f"[lembretes] (sem Android) {len(itens)} lembretes calculados: {e}")
        return len(itens)


def _agenda_mudou():
    """Chamado pelo db a cada mudança em tarefas/agenda; espera 1 s para juntar várias mudanças."""
    global _timer
    if _timer:
        _timer.cancel()
    _timer = threading.Timer(1.0, sincronizar)
    _timer.daemon = True
    _timer.start()


def iniciar(pasta):
    global _pasta
    _pasta = pasta
    if _agenda_mudou not in db.ouvintes_agenda:
        db.ouvintes_agenda.append(_agenda_mudou)
    threading.Thread(target=sincronizar, daemon=True).start()
