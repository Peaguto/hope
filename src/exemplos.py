"""Biblioteca pessoal de exemplos: a Hope aprendendo com o que deu certo (e com o que você corrigiu).

Cada pedido seu que a Hope resolveu com ferramentas vira um exemplo (pedido -> o que ela fez). Se a sua próxima
fala for uma correção ("não, errado, não era isso"), o exemplo é marcado como ruim. Num pedido parecido, os
exemplos bons entram nas instruções da IA ("da última vez, isto deu certo: faça igual").

É o jeito de "treinar" sem mexer no modelo: funciona com a NVIDIA e com a IA do celular, e vale na hora.
"""
import json
import re
import unicodedata

import db

PARADAS = {"para", "pra", "pro", "que", "uma", "uns", "umas", "com", "sem", "por", "isso", "esse", "essa", "minha",
           "meu", "voce", "hope", "favor", "porfavor", "aqui", "agora", "tambem", "mais", "como", "fala", "falar"}
CORRECAO = re.compile(r"^\s*(?:hope[,\s]+)?(nao|errado|errou|ta errado|esta errado|nao era|nao foi|corrige|corrija|"
                      r"desfaz|desfaca|cancela|apaga isso|nada a ver)\b", re.I)


def _criar_tabela():
    db._x("CREATE TABLE IF NOT EXISTS exemplos (id INTEGER PRIMARY KEY, pedido TEXT, passos TEXT, resposta TEXT, "
          "ok INTEGER DEFAULT 1, usos INTEGER DEFAULT 0, criado_em TEXT)")


def _palavras(t):
    t = unicodedata.normalize("NFD", (t or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return {w for w in re.findall(r"[a-z]{3,}", t) if w not in PARADAS}


def guardar(pedido, chamadas, resposta):
    """chamadas: [(nome, args)] que deram certo. Devolve o id do exemplo."""
    if not chamadas or len(pedido) < 8:
        return None
    _criar_tabela()
    passos = json.dumps([[n, a] for n, a in chamadas][:8], ensure_ascii=False)[:1500]
    db._x("DELETE FROM exemplos WHERE id NOT IN (SELECT id FROM exemplos ORDER BY id DESC LIMIT 400)")
    return db._x("INSERT INTO exemplos (pedido,passos,resposta,criado_em) VALUES (?,?,?,?)",
                 (pedido[:400], passos, (resposta or "")[:300], db.agora()))


def corrigido(texto, exemplo_id):
    """A fala do usuário é uma correção do último pedido? Marca o exemplo como ruim."""
    if exemplo_id and CORRECAO.search(unicodedata.normalize("NFD", texto.lower()).encode("ascii", "ignore").decode()):
        _criar_tabela()
        db._x("UPDATE exemplos SET ok=0 WHERE id=?", (exemplo_id,))
        return True
    return False


def parecidos(pedido, n=3, minimo=0.3):
    """Exemplos bons mais parecidos com o pedido (semelhança de palavras)."""
    _criar_tabela()
    p = _palavras(pedido)
    if len(p) < 2:
        return []
    achados = []
    for e in db._q("SELECT * FROM exemplos WHERE ok=1 ORDER BY id DESC LIMIT 400"):
        q = _palavras(e["pedido"])
        if not q:
            continue
        nota = len(p & q) / len(p | q)
        if nota >= minimo:
            achados.append((nota, e))
    achados.sort(key=lambda x: -x[0])
    return [e for _, e in achados[:n]]


def para_instrucoes(pedido):
    """Trecho para as instruções da IA, ou ''."""
    ex = parecidos(pedido)
    if not ex:
        return ""
    linhas = []
    for e in ex:
        try:
            lista = json.loads(e["passos"])
            # exemplo ruim antigo: compromisso repetido sem horário não serve de modelo
            if any(n == "criar_eventos_repetidos" and not (a or {}).get("hora_ini") for n, a in lista):
                continue
            passos = "; ".join(f"{n}({json.dumps(a, ensure_ascii=False)[:160]})" for n, a in lista)
        except ValueError:
            continue
        linhas.append(f"- \"{e['pedido'][:160]}\" -> {passos}")
    if not linhas:
        return ""
    return ("\n\nPEDIDOS PARECIDOS QUE JÁ DERAM CERTO COM ESTE USUÁRIO (faça do mesmo jeito, ajustando datas, "
            "valores e nomes):\n" + "\n".join(linhas))
