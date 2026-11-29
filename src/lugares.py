"""Lembretes por lugar: salva lugares ("mercado", "casa") e avisa ao chegar ou sair deles.

A parte que vigia fica no Android (HopeLugares.java, alerta de proximidade de 150 m, sem Google).
Aqui ficam os lugares e lembretes (banco) e a sincronização com o Android.
"""
import json
import os

import db

_pasta = None


def iniciar(pasta):
    global _pasta
    _pasta = pasta
    sincronizar()


def _classe():
    import acoes
    return acoes._classe("HopeLugares")


def onde_estou():
    """(lat, lon) agora, ou None."""
    try:
        import acoes
        if not acoes.ANDROID:
            return (-19.9167, -43.9345)  # PC: posição de exemplo
        r = str(_classe().ondeEstou(acoes._ctx()) or "")
        if "|" in r:
            a, b = r.split("|")
            return float(a), float(b)
    except Exception as e:
        print(f"[lugares] sem localização: {e}")
    return None


def salvar_aqui(nome):
    pos = onde_estou()
    if not pos:
        return {"ok": False, "erro": "Não consegui a sua localização. Libere a localização em Ajustes > Permissões "
                                     "e ligue o GPS."}
    db.salvar_lugar(nome, *pos)
    sincronizar()
    return {"ok": True, "feito": f"lugar '{nome}' salvo aqui"}


def criar_lembrete(lugar, texto, ao="chegar"):
    if not db.lugar(lugar):
        return {"ok": False, "erro": f"não conheço o lugar '{lugar}'. Peça para o usuário, quando estiver lá, dizer "
                                     f"\"salva aqui como {lugar}\".", "lugares": [l["nome"] for l in db.lugares()]}
    rid = db.criar_lembrete_lugar(lugar, texto, "sair" if ao == "sair" else "chegar")
    sincronizar()
    return {"ok": True, "id": rid, "aviso": "funciona com a localização ligada \"o tempo todo\""}


def sincronizar():
    """Marca os que já dispararam, grava files/lugares.json e recria os alertas no Android."""
    if not _pasta:
        return 0
    try:
        import acoes
        if acoes.ANDROID:
            for s in str(_classe().disparados(acoes._ctx()) or "").split(","):
                if s.strip().isdigit():
                    db.concluir_lembrete_lugar(int(s))
        itens = []
        for r in db.lembretes_lugar():
            l = db.lugar(r["lugar"])
            if l:
                itens.append({"id": r["id"], "lugar": r["lugar"], "lat": l["lat"], "lon": l["lon"],
                              "texto": r["texto"], "ao": r["ao"]})
        arq = os.path.join(_pasta, "lugares.json")
        with open(arq + ".tmp", "w", encoding="utf-8") as f:
            json.dump(itens, f, ensure_ascii=False)
        os.replace(arq + ".tmp", arq)
        if acoes.ANDROID:
            return int(_classe().sincronizar(acoes._ctx()))
        return len(itens)
    except Exception as e:
        print(f"[lugares] erro: {e}")
        return 0
