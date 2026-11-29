"""Olho no dinheiro: alertas de orçamento, gasto fora do padrão, contas vencendo e assinaturas.

Só contas feitas no celular (sem IA). Usado pela captura automática, pela Hope (ferramentas), pelos
lembretes (resumo da manhã/noite) e pela tela de Finanças.
"""
import re
from collections import defaultdict
from datetime import date, timedelta

import db


def _v(x):
    return f"R$ {x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def gasto_mes_categoria(categoria, hoje=None):
    hoje = hoje or date.today()
    ini = hoje.replace(day=1).isoformat()
    r = db._q("SELECT COALESCE(SUM(valor),0) AS s FROM transacoes WHERE tipo='saida' AND categoria=? AND data>=?",
              (categoria, ini))
    return float(r[0]["s"] or 0)


def alertas_apos(tipo, valor, categoria, descricao="", hoje=None):
    """Depois de registrar um gasto: frases de alerta (orçamento passando de 80%/100%, gasto fora do padrão)."""
    if tipo != "saida":
        return []
    hoje = hoje or date.today()
    saida = []
    orc = {o["categoria"]: o["limite"] for o in db._q("SELECT * FROM orcamentos")}
    lim = orc.get(categoria)
    if lim:
        gasto = gasto_mes_categoria(categoria, hoje)
        antes = gasto - valor
        mes = hoje.strftime("%Y%m")
        for marco, frase in [(1.0, "estourou"), (0.8, "passou de 80% do")]:
            chave = f"alerta_orc_{categoria}_{mes}_{int(marco * 100)}"
            if antes < lim * marco <= gasto and db.cfg(chave, "") != "1":
                db.set_cfg(chave, "1")
                saida.append(f"Atenção: {categoria} {frase} orçamento do mês ({_v(gasto)} de {_v(lim)}).")
                break
    # fora do padrão: bem acima do que você costuma gastar nessa categoria
    ini = (hoje - timedelta(days=90)).isoformat()
    hist = [t["valor"] for t in db._q("SELECT valor FROM transacoes WHERE tipo='saida' AND categoria=? AND data>=?",
                                      (categoria, ini))]
    if len(hist) >= 6 and valor >= 50:
        media = (sum(hist) - valor) / max(1, len(hist) - 1)
        if media > 0 and valor >= media * 3:
            saida.append(f"Esse gasto de {_v(valor)} em {categoria} está bem acima do seu normal "
                         f"(costuma ser uns {_v(media)}).")
    return saida


def contas_vencendo(dias=2, hoje=None):
    hoje = hoje or date.today()
    fim = (hoje + timedelta(days=dias)).isoformat()
    return db._q("SELECT * FROM transacoes WHERE pago=0 AND data<=? ORDER BY data", (fim,))


def _chave_desc(d):
    d = re.sub(r"\d+", "", (d or "").lower())
    d = re.sub(r"[^a-zà-ú ]", " ", d)
    return " ".join(d.split()[:3])


def assinaturas(hoje=None):
    """Gastos que se repetem todo mês (mesma descrição, valor parecido, em 2+ meses diferentes).
    Devolve [{descricao, valor, categoria, dia, proxima, meses}]."""
    hoje = hoje or date.today()
    ini = (hoje - timedelta(days=200)).isoformat()
    grupos = defaultdict(list)
    for t in db._q("SELECT * FROM transacoes WHERE tipo='saida' AND data>=? ORDER BY data", (ini,)):
        k = _chave_desc(t["descricao"])
        if len(k) >= 3:
            grupos[k].append(t)
    saida = []
    for k, ts in grupos.items():
        meses = {t["data"][:7] for t in ts}
        if len(meses) < 2 or len(ts) > len(meses) * 1.5:
            continue  # precisa ser ~1 vez por mês (almoço toda semana não é assinatura)
        valores = [t["valor"] for t in ts]
        media = sum(valores) / len(valores)
        if any(abs(v - media) > max(5, media * 0.15) for v in valores):
            continue  # valor varia demais: não é assinatura
        dia = int(sorted(ts, key=lambda t: t["data"])[-1]["data"][8:10])
        try:
            prox = hoje.replace(day=min(dia, 28))
            if prox < hoje:
                m = hoje.month % 12 + 1
                prox = prox.replace(year=hoje.year + (1 if m == 1 else 0), month=m)
        except ValueError:
            prox = hoje
        saida.append({"descricao": ts[-1]["descricao"], "valor": round(media, 2), "categoria": ts[-1]["categoria"],
                      "dia": dia, "proxima": prox.isoformat(), "meses": len(meses)})
    saida.sort(key=lambda a: a["proxima"])
    return saida


def assinaturas_proximas(dias=2, hoje=None):
    hoje = hoje or date.today()
    fim = (hoje + timedelta(days=dias)).isoformat()
    return [a for a in assinaturas(hoje) if hoje.isoformat() <= a["proxima"] <= fim]


def resumo_do_dia(hoje=None):
    """Gastos de hoje (total e maior), para o resumo da noite."""
    hoje = (hoje or date.today()).isoformat()
    ts = db._q("SELECT * FROM transacoes WHERE tipo='saida' AND data LIKE ?", (hoje + "%",))
    total = sum(t["valor"] for t in ts)
    maior = max(ts, key=lambda t: t["valor"]) if ts else None
    return total, maior, len(ts)
