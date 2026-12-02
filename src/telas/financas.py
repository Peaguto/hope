from datetime import date

from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout

import captura
import db
import ia
from telas.base import Item, Tela, marcador
from ui import dinheiro as dinheiro_fmt
from ui import (C, MESES, Barra, Card, Grafico, Janela, aviso, br_data, btn, dinheiro, em, espaco, formulario,
                linha, lista_rolavel, menu, texto, vazio)

EMOJI_CAT = {"Alimentação": "🍔", "Mercado": "🛒", "Transporte": "🚗", "Moradia": "🏠", "Contas": "💡",
             "Saúde": "💊", "Lazer": "🎮", "Compras": "🛍️", "Educação": "📚", "Assinaturas": "📺", "Pets": "🐶",
             "Presentes": "🎁", "Outros": "📦", "Salário": "💼", "Freela": "💻", "Vendas": "🏷️",
             "Investimentos": "📈", "Presente": "🎁"}


def form_transacao(tipo="saida", t=None, ao_fim=None):
    t = t or {}
    tipo = t.get("tipo", tipo)
    cats = db.CATEGORIAS_SAIDA if tipo == "saida" else db.CATEGORIAS_ENTRADA

    def salvar(v):
        if not v["valor"] or v["valor"] <= 0:
            return "Informe o valor."
        dados = dict(tipo=tipo, valor=v["valor"], categoria=v["categoria"], descricao=v["descricao"],
                     data=v["data"] or db.hoje(), pago=1 if v["pago"] else 0)
        if t.get("id"):
            db.editar_transacao(t["id"], **dados)
        else:
            db.registrar_transacao(**dados)
        ao_fim and ao_fim()

    def apagar():
        db.apagar_transacao(t["id"])
        ao_fim and ao_fim()

    formulario(("Editar " if t.get("id") else "Novo ") + ("gasto" if tipo == "saida" else "ganho"), [
        {"nome": "valor", "rotulo": "Valor (R$)", "tipo": "numero", "valor": t.get("valor", ""), "dica": "0,00"},
        {"nome": "descricao", "rotulo": "Descrição", "valor": t.get("descricao", ""), "dica": "Ex.: almoço"},
        {"nome": "categoria", "rotulo": "Categoria", "tipo": "escolha", "opcoes": cats,
         "valor": t.get("categoria", cats[0])},
        {"nome": "data", "rotulo": "Data (ou vencimento)", "tipo": "data", "valor": t.get("data", db.hoje())},
        {"nome": "pago", "rotulo": "Já foi pago / recebido", "tipo": "bool", "valor": t.get("pago", 1)},
    ], salvar, apagar if t.get("id") else None)


class TelaFinancas(Tela):
    titulo = "Finanças"

    def __init__(self, **kw):
        super().__init__(**kw)
        d = date.today()
        self.ano, self.mes = d.year, d.month
        self.acao_topo(em("🎯"), self.orcamentos)
        self.sv, self.caixa = lista_rolavel()
        self.corpo.add_widget(self.sv)
        self.botao_mais(lambda: menu("Adicionar", [(em("💸") + "  Gasto", lambda: form_transacao("saida", None, self.atualizar)),
                                                  (em("💰") + "  Ganho", lambda: form_transacao("entrada", None, self.atualizar)),
                                                  (em("🧾") + "  Conta a pagar", self._conta)]))

    def _conta(self):
        form_transacao("saida", {"pago": 0, "data": db.hoje()}, self.atualizar)

    def mudar_mes(self, d):
        m = self.mes + d
        self.ano += (m - 1) // 12
        self.mes = (m - 1) % 12 + 1
        self.atualizar()

    def atualizar(self):
        c = self.caixa
        c.clear_widgets()
        r = db.resumo_mes(self.ano, self.mes)
        c.add_widget(linha(btn("‹", lambda: self.mudar_mes(-1), larg=44),
                           texto(f"{MESES[self.mes - 1].capitalize()} {self.ano}", 17, negrito=True, alinh="center"),
                           btn("›", lambda: self.mudar_mes(1), larg=44), altura=40))
        # resumo
        k = Card(cor=C["pri"], raio=20, padding=dp(18))
        k.add_widget(texto("Saldo do mês", 13, [1, 1, 1, 0.75]))
        k.add_widget(texto(dinheiro(r["saldo_mes"]), 30, negrito=True))
        k.add_widget(linha(texto(f"[color=#B9FFE0]{em('⬆')} {dinheiro(r['entradas'])}[/color]", 14),
                           texto(f"[color=#FFD0D5]{em('⬇')} {dinheiro(r['saidas'])}[/color]", 14, alinh="right"), altura=22))
        if r.get("saldo_conta") is not None:
            k.add_widget(texto(f"Saldo em conta: {dinheiro(r['saldo_conta'])}", 13, [1, 1, 1, 0.85]))
        else:
            k.add_widget(texto(f"Saldo geral: {dinheiro(r['saldo_total'])}  ·  diga à Hope quanto tem na conta",
                               12, [1, 1, 1, 0.7]))
        c.add_widget(k)
        c.add_widget(btn(em("✨") + "  Analisar meu mês com a Hope", self.analisar, "card"))
        c.add_widget(btn(em("📄") + "  Conferir a fatura do cartão (PDF ou foto)", self.conferir_fatura, "card"))
        # assinaturas e mensalidades (gastos que se repetem todo mês)
        try:
            import dinheiro as olho_dinheiro  # (não confundir com a função dinheiro() que formata valores)
            ass = olho_dinheiro.assinaturas()
        except Exception:
            ass = []
        if ass:
            k2 = Card()
            k2.add_widget(texto(em("🔁") + f"  Assinaturas e mensalidades · {dinheiro_fmt(sum(a['valor'] for a in ass))}"
                                "/mês", 14, negrito=True))
            for a in ass[:8]:
                k2.add_widget(linha(texto(a["descricao"], 13), texto(f"{dinheiro_fmt(a['valor'])} · dia {a['dia']}", 13,
                                                                      alinh="right"), altura=22))
            c.add_widget(k2)
        # capturas das notificações esperando confirmação
        pend = captura.pendentes()
        if pend:
            c.add_widget(texto(em("💳") + f"  Capturados das notificações ({len(pend)})", 15, negrito=True))
            for p in pend:
                ent = p["tipo"] == "entrada"
                c.add_widget(Item(p["descricao"], f"{p['categoria']} · {p['quando'][8:10]}/{p['quando'][5:7]} "
                                                  f"{p['quando'][11:16]} · toque para revisar",
                                  marcador(False, lambda p=p: (captura.aprovar(p["id"]), aviso("Anotado"), self.atualizar())),
                                  ("+ " if ent else "- ") + dinheiro(p["valor"]),
                                  cor_direita="verde" if ent else "texto", ao_tocar=lambda p=p: self._revisar(p)))
        # contas a pagar
        if r["a_pagar"]:
            c.add_widget(texto(f"Contas a pagar · {dinheiro(r['total_a_pagar'])}", 15, negrito=True))
            for t in sorted(r["a_pagar"], key=lambda x: x["data"]):
                venc = t["data"] < db.hoje()
                c.add_widget(Item(t["descricao"] or t["categoria"],
                                  ("[color=#FF5D6C]venceu " if venc else "vence ") + br_data(t["data"]) +
                                  ("[/color]" if venc else ""),
                                  marcador(False, lambda t=t: self._pagar(t)), dinheiro(t["valor"]), cor_direita="amarelo",
                                  ao_tocar=lambda t=t: form_transacao("saida", t, self.atualizar)))
        # gráfico da semana (só no mês atual)
        if (self.ano, self.mes) == (date.today().year, date.today().month):
            g = Card()
            dias = db.gastos_ultimos_dias(7)
            g.add_widget(texto("Gastos dos últimos 7 dias", 14, negrito=True))
            g.add_widget(Grafico(dados=[(["seg", "ter", "qua", "qui", "sex", "sáb", "dom"][date.fromisoformat(d).weekday()], v)
                                        for d, v in dias], destaque=6))
            c.add_widget(g)
        # categorias e orçamento
        if r["por_categoria"]:
            cat = Card()
            cat.add_widget(texto("Para onde foi o dinheiro", 14, negrito=True))
            mx = max(r["por_categoria"].values())
            for nome, v in r["por_categoria"].items():
                lim = r["orcamentos"].get(nome)
                cat.add_widget(linha(texto(em(EMOJI_CAT.get(nome, "📦")) + "  " + nome, 14),
                                     texto(dinheiro(v) + (f" [color=#9AA1AE]/ {dinheiro(lim)}[/color]" if lim else ""),
                                           14, alinh="right"), altura=22))
                passou = lim and v > lim
                cat.add_widget(Barra(valor=(v / lim) if lim else v / mx,
                                     cor=C["vermelho"] if passou else (C["amarelo"] if lim and v > lim * 0.8 else C["pri"])))
            c.add_widget(cat)
        # orçamentos sem gasto
        # transações
        ts = [t for t in db.transacoes_mes(self.ano, self.mes) if t["pago"]]
        c.add_widget(texto("Movimentações", 15, negrito=True))
        if not ts:
            c.add_widget(vazio("Nada registrado neste mês. Toque no + ou diga à Hope \"gastei 30 no almoço\".", "💸"))
        for t in ts:
            ent = t["tipo"] == "entrada"
            c.add_widget(Item(t["descricao"] or t["categoria"], f"{t['categoria']}  ·  {br_data(t['data'])}",
                              texto(em(EMOJI_CAT.get(t["categoria"], "📦")), 20, alinh="center", size_hint_x=None,
                                    width=dp(30)),
                              ("+ " if ent else "- ") + dinheiro(t["valor"]), cor_direita="verde" if ent else "texto",
                              ao_tocar=lambda t=t: form_transacao(t["tipo"], t, self.atualizar)))

    def conferir_fatura(self):
        """Você escolhe a fatura; a IA lê e a Hope mostra o que ainda não foi anotado."""
        import threading
        import fatura
        from kivy.clock import Clock
        j = Janela("Conferir a fatura")
        t = texto("Escolha o PDF ou a foto da fatura...", 14)
        j.card.add_widget(t)
        lista = texto("", 13, "sub")
        j.card.add_widget(lista)
        j.card.add_widget(btn("Fechar", j.dismiss))
        j.open()

        def escolhido(caminho, tipo):
            if not caminho:
                Clock.schedule_once(lambda dt: setattr(t, "text", tipo))
                return
            Clock.schedule_once(lambda dt: setattr(t, "text", "Lendo a fatura com a IA (pode levar até 1 minuto)..."))

            def rodar():
                try:
                    dados = fatura.ler(fatura.imagens(caminho, tipo))
                    ja, falta = fatura.conferir(dados["itens"])
                except Exception as e:
                    msg = str(e)
                    Clock.schedule_once(lambda dt: setattr(t, "text", f"[color=#FF5D6C]{msg}[/color]"))
                    return

                def ui(dt):
                    total = dados.get("total")
                    t.text = (f"Li {len(dados['itens'])} lançamentos" + (f" (total {dinheiro_fmt(total)})"
                              if isinstance(total, (int, float)) else "") +
                              f". {len(ja)} já estavam anotados; faltam {len(falta)}.")
                    lista.text = "\n".join(f"• {i['data'][8:10]}/{i['data'][5:7]} {i['descricao']} — "
                                           f"{dinheiro_fmt(i['valor'])}" for i in falta[:15])
                    if falta:
                        def anotar_tudo():
                            n = fatura.anotar(falta)
                            aviso(f"Anotei {n} lançamento(s) " + em("✔"))
                            j.dismiss()
                            self.atualizar()
                        j.card.add_widget(btn(f"Anotar os {len(falta)} que faltam", anotar_tudo, "pri"))
                Clock.schedule_once(ui)
            threading.Thread(target=rodar, daemon=True).start()
        fatura.escolher(escolhido)

    def _revisar(self, p):
        cats = db.CATEGORIAS_SAIDA if p["tipo"] == "saida" else db.CATEGORIAS_ENTRADA

        def salvar(v):
            captura.aprovar(p["id"], v["categoria"], v["descricao"])
            self.atualizar()
        j = formulario("Revisar captura", [
            {"nome": "descricao", "rotulo": "Descrição", "valor": p["descricao"]},
            {"nome": "categoria", "rotulo": "Categoria", "tipo": "escolha", "opcoes": cats,
             "valor": p["categoria"] if p["categoria"] in cats else "Outros"},
        ], salvar, extra=texto(f"Aviso original: {p['titulo']} — {p['texto']}", 12, "sub"))
        j.card.add_widget(btn("Não é gasto, ignorar", lambda: (captura.ignorar(p["id"]), j.dismiss(), self.atualizar()),
                              [0, 0, 0, 0], alt=34, tam=13, color=C["vermelho"]))

    def _pagar(self, t):
        db.editar_transacao(t["id"], pago=1)
        aviso("Conta paga " + em("✅"))
        self.atualizar()

    def orcamentos(self):
        orc = db.resumo_mes()["orcamentos"]
        campos = [{"nome": c, "rotulo": em(EMOJI_CAT.get(c, "📦")) + "  " + c, "tipo": "numero",
                   "valor": orc.get(c, ""), "dica": "sem limite"} for c in db.CATEGORIAS_SAIDA]

        def salvar(v):
            for cat, lim in v.items():
                db.definir_orcamento(cat, lim or 0)
            self.atualizar()
        formulario("Limite mensal por categoria", campos, salvar)

    def analisar(self):
        j = Janela("Análise da Hope")
        t = texto("Pensando... " + em("🤔"), 15)
        j.card.add_widget(t)
        j.card.add_widget(btn("Fechar", j.dismiss))
        j.open()
        r = db.resumo_mes(self.ano, self.mes)
        dados = {k: r[k] for k in ("entradas", "saidas", "saldo_mes", "saldo_total", "total_a_pagar",
                                   "por_categoria", "orcamentos")}

        def fim(txt, erro):
            from kivy.clock import Clock
            Clock.schedule_once(lambda dt: setattr(t, "text", erro or txt))
        ia.pedir(f"Analise minhas finanças de {MESES[self.mes - 1]}/{self.ano}: {dados}. "
                 "Diga em poucas linhas o que chama atenção, onde posso economizar e uma meta prática "
                 "para o próximo mês. Use o que sabe sobre mim.", fim)
