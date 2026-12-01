"""A Hope aprendendo de verdade.

1. Revisão depois de cada conversa: um segundo pedido à IA lê o que acabou de ser dito e guarda fatos,
   preferências e CORREÇÕES (que viram regras fixas de comportamento), sem depender de a IA lembrar de
   chamar "lembrar" no meio da conversa.
2. Padrões tirados dos seus próprios dados (gastos, tarefas, hábitos), calculados aqui no celular, sem
   IA: viram memórias do tipo "padrao", refeitas uma vez por dia.

Tudo vai para a tabela memoria, que você vê e corrige em Ajustes.
"""
import json
import re
import threading
from collections import Counter, defaultdict
from datetime import date, timedelta

import db

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
NOS_DIAS = ["às segundas", "às terças", "às quartas", "às quintas", "às sextas", "aos sábados", "aos domingos"]
TIPOS = {"pessoal", "rotina", "pessoas", "trabalho", "saude", "financas", "preferencia", "objetivo", "geral",
         "regra", "acompanhar", "momento"}
_trava = threading.Lock()

REVISAO = """Você revisa a conversa abaixo entre um usuário e a assistente Hope, para a Hope aprender com ele.
Extraia SÓ informações duradouras e úteis no futuro:
- fatos sobre o usuário (pessoas, rotina, trabalho, saúde, gostos, objetivos);
- preferências de como ele quer ser tratado ou atendido;
- CORREÇÕES que ele fez na Hope ("não faz isso", "eu já disse que...", "me chama de...", "prefiro...") -> tipo "regra",
  escrita como instrução para a Hope ("Não chamar o usuário de senhor").
Ignore o que é passageiro (o pedido do momento, valores de hoje, conversa fiada) e o que já está na memória.
Se uma informação nova contradiz uma memória antiga, use "substitui" com o id dela.
- algo que vai acontecer e vale a Hope perguntar depois como foi (prova, entrevista, médico, viagem, alguém doente)
  -> tipo "acompanhar", com a data no texto ("Entrevista de emprego em 2026-12-03");
- momentos marcantes ou engraçados entre o usuário e a Hope (piada interna, apelido, história) -> tipo "momento".
Responda SÓ com JSON: {"novos": [{"fato": "...", "tipo": "pessoal|rotina|pessoas|trabalho|saude|financas|preferencia|objetivo|geral|regra|acompanhar|momento", "substitui": null}]}
Sem nada novo: {"novos": []}"""


def revisar(ultimas=8):
    """Roda em segundo plano depois de uma conversa. Não levanta erro (nunca atrapalha a conversa)."""
    if not _trava.acquire(blocking=False):
        return
    try:
        if db.cfg("aprender_auto", "1") != "1":
            return
        import humor
        if humor.cansada_demais():
            print("[aprender] bateria muito baixa: hoje ela está cansada demais para aprender")
            return
        import ia
        hist = db.historico(ultimas)
        if not any(m["papel"] == "user" and len(m["conteudo"]) > 12 for m in hist[-4:]):
            return
        mem = db.memorias()
        texto = "Memória atual (id: fato):\n" + ("\n".join(f"{m['id']}: [{m['tipo']}] {m['fato']}" for m in mem)
                                                  or "(vazia)")
        texto += "\n\nConversa:\n" + "\n".join(
            f"{'Usuário' if m['papel'] == 'user' else 'Hope'}: {m['conteudo'][:500]}" for m in hist)
        corpo = {"model": ia.modelo(), "temperature": 0.1, "max_tokens": 600,
                 "messages": [{"role": "system", "content": REVISAO}, {"role": "user", "content": texto}]}
        r = ia._chat(corpo)
        out = (r["choices"][0]["message"].get("content") or "").strip()
        if "</think>" in out:
            out = out.split("</think>", 1)[1]
        m = re.search(r"\{.*\}", out, re.S)
        if not m:
            return
        novos = json.loads(m.group(0)).get("novos") or []
        ids = {x["id"] for x in mem}
        feitos = 0
        for n in novos[:6]:
            fato = (n.get("fato") or "").strip()
            if len(fato) < 6:
                continue
            tipo = n.get("tipo") if n.get("tipo") in TIPOS else "geral"
            sub = n.get("substitui")
            if isinstance(sub, int) and sub in ids:
                db.editar_memoria(sub, fato)
            else:
                db.lembrar(fato, tipo)
            feitos += 1
        if feitos:
            print(f"[aprender] revisão guardou {feitos} coisa(s)")
    except Exception as e:
        print(f"[aprender] revisão falhou: {str(e)[:120]}")
    finally:
        _trava.release()


def revisar_em_segundo_plano(espera=20):
    """Espera um pouco antes de revisar: não disputa a NVIDIA com a resposta que o usuário está esperando."""
    def rodar():
        import time
        time.sleep(espera)
        revisar()
    threading.Thread(target=rodar, daemon=True).start()


# ---------------------------------------------------------------- padrões dos seus dados
def _dinheiro(v):
    return f"R$ {v:,.0f}".replace(",", ".")


def calcular_padroes(hoje=None):
    """Frases sobre os seus padrões, só com contas (sem IA)."""
    hoje = hoje or date.today()
    ini = (hoje - timedelta(days=90)).isoformat()
    frases = []
    trans = db._q("SELECT * FROM transacoes WHERE tipo='saida' AND data>=?", (ini,))
    if len(trans) >= 8:
        por_dia = defaultdict(float)
        por_cat_dia = defaultdict(lambda: defaultdict(float))
        for t in trans:
            try:
                d = date.fromisoformat(t["data"][:10]).weekday()
            except ValueError:
                continue
            por_dia[d] += t["valor"]
            por_cat_dia[t["categoria"]][d] += t["valor"]
        if por_dia:
            dia, valor = max(por_dia.items(), key=lambda x: x[1])
            total = sum(por_dia.values())
            if total and valor / total > 0.25:
                frases.append(f"Costuma gastar mais {NOS_DIAS[dia]} ({valor / total:.0%} dos gastos dos últimos 3 meses).")
        for cat, dias in por_cat_dia.items():
            tot = sum(dias.values())
            if tot < 80:
                continue
            dia, v = max(dias.items(), key=lambda x: x[1])
            if v / tot >= 0.45 and cat not in ("Moradia", "Salário"):
                frases.append(f"Gastos com {cat} se concentram {NOS_DIAS[dia]}.")
        cats = Counter()
        for t in trans:
            cats[t["categoria"]] += t["valor"]
        top = cats.most_common(2)
        if top:
            frases.append("Maiores gastos nos últimos 3 meses: " +
                          ", ".join(f"{c} ({_dinheiro(v)})" for c, v in top) + ".")
    # tarefas que sempre atrasam (mesmo título repetido, feitas depois do prazo)
    feitas = db._q("SELECT titulo, prazo, feita_em FROM tarefas WHERE feita=1 AND prazo<>'' AND feita_em>=?", (ini,))
    atrasos = Counter()
    for t in feitas:
        if t["feita_em"][:10] > t["prazo"]:
            atrasos[re.sub(r"\d+", "", t["titulo"].lower()).strip()] += 1
    for titulo, n in atrasos.most_common(2):
        if n >= 2:
            frases.append(f"Costuma deixar \"{titulo}\" para depois do prazo ({n} vezes nos últimos 3 meses).")
    # hábitos: o mais firme e o mais esquecido
    try:
        hab = db.listar_habitos()
        if hab:
            firme = max(hab, key=lambda h: h.get("sequencia", 0))
            if firme.get("sequencia", 0) >= 5:
                frases.append(f"Está firme no hábito \"{firme['nome']}\" ({firme['sequencia']} dias seguidos).")
    except Exception:
        pass
    return frases


def atualizar_padroes(forcar=False):
    """Refaz as memórias do tipo 'padrao' (no máximo 1x por dia)."""
    hoje = date.today().isoformat()
    if not forcar and db.cfg("padroes_em", "") == hoje:
        return 0
    try:
        frases = calcular_padroes()
    except Exception as e:
        print(f"[aprender] padrões falharam: {e}")
        return 0
    for m in db.memorias():
        if m["tipo"] == "padrao":
            db.esquecer(m["id"])
    for f in frases:
        db.lembrar(f, "padrao")
    db.set_cfg("padroes_em", hoje)
    return len(frases)
