"""Conferir a fatura do cartão: você escolhe o PDF ou a foto, a IA (modelo de visão da NVIDIA) lê os
lançamentos e a Hope compara com o que ela já anotou, mostrando o que falta.

A imagem da fatura vai para a NVIDIA (a mesma API que você já usa para conversar); nada é salvo lá pela Hope.
"""
import base64
import json
import re
from datetime import date, timedelta

import db

PEDIDO = 4711
VISAO_PREFERIDOS = ["meta/llama-4-maverick-17b-128e-instruct", "nvidia/nemotron-nano-12b-v2-vl",
                    "qwen/qwen3.5-vl-72b-instruct", "meta/llama-4-scout-17b-16e-instruct",
                    "google/gemma-3-27b-it", "microsoft/phi-4-multimodal-instruct"]
LEITURA = """Esta é uma fatura de cartão de crédito brasileira. Extraia TODOS os lançamentos (compras, parcelas,
tarifas, estornos). Responda SÓ com JSON:
{"vencimento": "AAAA-MM-DD ou null", "total": 0.0,
 "itens": [{"data": "AAAA-MM-DD", "descricao": "...", "valor": 0.0, "parcela": "2/5 ou null"}]}
Valores positivos para gastos e negativos para estornos/pagamentos. Use o ano do vencimento quando a data não tiver ano."""


def escolher(ao_escolher):
    """Abre o seletor de arquivos do Android (PDF ou imagem). ao_escolher(caminho, tipo) ou (None, erro)."""
    import acoes
    if not acoes.ANDROID:
        ao_escolher(None, "No PC, a leitura de fatura fica para o celular.")
        return
    from android import activity  # type: ignore
    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    String = autoclass("java.lang.String")

    def resultado(req, res, dados):
        if req != PEDIDO:
            return
        activity.unbind(on_activity_result=resultado)
        if res != -1 or dados is None or dados.getData() is None:
            ao_escolher(None, "Nenhum arquivo escolhido.")
            return
        r = str(acoes._classe("HopeArquivo").copiar(acoes._ctx(), dados.getData().toString()) or "")
        if "|" not in r:
            ao_escolher(None, "Não consegui abrir o arquivo.")
            return
        caminho, tipo = r.split("|", 1)
        ao_escolher(caminho, tipo)

    activity.bind(on_activity_result=resultado)
    i = Intent(Intent.ACTION_OPEN_DOCUMENT)
    i.addCategory(Intent.CATEGORY_OPENABLE)
    i.setType("*/*")
    i.putExtra(Intent.EXTRA_MIME_TYPES, [String("application/pdf"), String("image/*")])
    acoes._ctx().startActivityForResult(i, PEDIDO)


def imagens(caminho, tipo):
    import acoes
    A = acoes._classe("HopeArquivo")
    if "pdf" in (tipo or "") or caminho.endswith(".pdf"):
        r = str(A.paginasPdf(acoes._ctx(), caminho, 4) or "")
        return [p for p in r.split("\n") if p]
    return [str(A.reduzir(acoes._ctx(), caminho))]


def modelo_visao():
    import ia
    m = db.cfg("modelo_visao", "")
    if m:
        return m
    try:
        existentes = set(ia.listar_modelos())
    except Exception:
        return VISAO_PREFERIDOS[0]
    for m in VISAO_PREFERIDOS:
        if m in existentes:
            db.set_cfg("modelo_visao", m)
            return m
    outros = sorted(m for m in existentes if re.search(r"(vl|vision|maverick|scout|multimodal)", m))
    if outros:
        db.set_cfg("modelo_visao", outros[0])
        return outros[0]
    return VISAO_PREFERIDOS[0]


def ler(paginas):
    """Manda as páginas para o modelo de visão e devolve {vencimento, total, itens}."""
    import ia
    partes = [{"type": "text", "text": LEITURA}]
    for p in paginas[:4]:
        with open(p, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        partes.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
    m = modelo_visao()
    corpo = {"model": m, "temperature": 0, "max_tokens": 3000, "messages": [{"role": "user", "content": partes}]}
    try:
        r = ia._req("/chat/completions", corpo, timeout=120)
    except ia.ErroModelo:
        db.set_cfg("modelo_visao", "")
        raise ia.ErroIA(f"O modelo de visão {m} não está disponível. Tente de novo (escolho outro).")
    out = (r["choices"][0]["message"].get("content") or "").strip()
    if "</think>" in out:
        out = out.split("</think>", 1)[1]
    achou = re.search(r"\{.*\}", out, re.S)
    if not achou:
        raise ia.ErroIA("Não consegui ler os lançamentos dessa fatura.")
    dados = json.loads(achou.group(0))
    itens = []
    for it in dados.get("itens") or []:
        try:
            itens.append({"data": str(it.get("data") or "")[:10], "descricao": str(it.get("descricao") or ""),
                          "valor": float(it.get("valor") or 0), "parcela": it.get("parcela")})
        except (TypeError, ValueError):
            continue
    return {"vencimento": dados.get("vencimento"), "total": dados.get("total"), "itens": itens}


def conferir(itens):
    """Separa os lançamentos da fatura em já anotados e faltando (mesmo valor, data até 4 dias de diferença)."""
    gastos = [i for i in itens if i["valor"] > 0]
    if not gastos:
        return [], []
    datas = []
    for i in gastos:
        try:
            datas.append(date.fromisoformat(i["data"]))
        except ValueError:
            pass
    ini = (min(datas) - timedelta(days=6)).isoformat() if datas else "0000"
    fim = (max(datas) + timedelta(days=6)).isoformat() if datas else "9999"
    anotadas = db._q("SELECT * FROM transacoes WHERE tipo='saida' AND data BETWEEN ? AND ?", (ini, fim))
    usadas = set()
    ja, falta = [], []
    for i in gastos:
        par = None
        for t in anotadas:
            if t["id"] in usadas or abs(t["valor"] - i["valor"]) > 0.01:
                continue
            try:
                perto = abs((date.fromisoformat(t["data"][:10]) - date.fromisoformat(i["data"])).days) <= 4
            except ValueError:
                perto = True
            if perto:
                par = t
                break
        if par:
            usadas.add(par["id"])
            ja.append(i)
        else:
            falta.append(i)
    return ja, falta


def anotar(faltando):
    import captura
    n = 0
    for i in faltando:
        desc = i["descricao"] + (f" ({i['parcela']})" if i.get("parcela") else "")
        db.registrar_transacao("saida", i["valor"], captura.categoria(i["descricao"]), desc,
                               i["data"] or db.hoje())
        n += 1
    return n
