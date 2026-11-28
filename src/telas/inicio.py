from datetime import datetime

from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout

import db
import ia
from telas.base import Item, Tela, marcador
from telas.hope import Orbe, abrir_rapido
from telas.tarefas import item_tarefa
from ui import C, DIAS_CURTOS, MESES, Barra, Btn, Card, br_data, btn, dinheiro, em, linha, lista_rolavel, texto


def saudacao():
    h = datetime.now().hour
    return "Bom dia" if h < 12 else ("Boa tarde" if h < 18 else "Boa noite")


class TelaInicio(Tela):
    titulo = ""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.acao_topo(em("⚙️"), lambda: self.app.ir("ajustes"))
        self.sv, self.caixa = lista_rolavel(12)
        self.corpo.add_widget(self.sv)
        self.briefing = ""

    def atualizar(self):
        c = self.caixa
        c.clear_widgets()
        nome = db.cfg("nome_usuario", "")
        agora = datetime.now()
        self.l_titulo.text = f"{saudacao()}{', ' + nome if nome else ''}"
        c.add_widget(texto(f"{DIAS_CURTOS[agora.weekday()]}, {agora.day} de {MESES[agora.month - 1]}", 14, "sub"))
        p = db.panorama()

        # barra "fale com a Hope"
        fale = Btn(text="", fundo=C["card"], height=dp(60), raio=30)
        caixa_f = BoxLayout(spacing=dp(12), padding=[dp(10), dp(6)])
        o = Orbe(44)
        o.pos_hint = {"center_y": 0.5}
        caixa_f.add_widget(o)
        caixa_f.add_widget(texto("Fale com a Hope...", 15, "sub"))
        fale.add_widget(caixa_f)
        fale.bind(pos=lambda *_: setattr(caixa_f, "pos", fale.pos), size=lambda *_: setattr(caixa_f, "size", fale.size))
        fale.bind(on_release=lambda *_: abrir_rapido(True))
        c.add_widget(fale)

        # resumo do dia pela IA
        b = Card(cor=C["card"])
        b.add_widget(linha(texto(em("✨") + "  Resumo do dia", 15, negrito=True),
                           btn("gerar" if not self.briefing else em("🔁"), self.gerar_briefing, "card2", larg=70, alt=32, tam=13),
                           altura=32))
        self.l_brief = texto(self.briefing or "Peça para a Hope montar seu plano de hoje com base em tudo que você tem.",
                             14, "texto" if self.briefing else "sub")
        b.add_widget(self.l_brief)
        c.add_widget(b)

        # números rápidos
        fin = p["financas"]
        nums = BoxLayout(size_hint_y=None, height=dp(78), spacing=dp(10))
        for rot, val, cor, tela in [("Tarefas hoje", str(len(p["tarefas_hoje"])), "pri2", "tarefas"),
                                    ("Saldo do mês", dinheiro(fin["saldo_mes"]), "verde" if fin["saldo_mes"] >= 0 else "vermelho", "financas"),
                                    ("Hábitos", f"{sum(h['feito_hoje'] for h in p['habitos'])}/{len(p['habitos'])}", "amarelo", "habitos")]:
            k = Btn(text=f"[size=12sp][color=#9AA1AE]{rot}[/color][/size]\n[size=18sp][b]{val}[/b][/size]",
                    fundo=C["card"], height=dp(78), raio=16, halign="center", color=C[cor])
            k.bind(on_release=lambda _b, t=tela: self.app.ir(t))
            nums.add_widget(k)
        c.add_widget(nums)

        # agenda e tarefas de hoje
        k = Card()
        k.add_widget(linha(texto("Hoje", 16, negrito=True),
                           btn("ver tudo", lambda: self.app.ir("tarefas"), [0, 0, 0, 0], larg=80, alt=28, tam=13), altura=28))
        if p["atrasadas"]:
            k.add_widget(texto(f"[color=#FF5D6C]{p['atrasadas']} tarefa(s) atrasada(s)[/color]", 13))
        for e in p["eventos_hoje"]:
            k.add_widget(Item(e["titulo"], " · ".join(x for x in [e["hora_ini"] or "dia todo", e["local"]] if x),
                              texto(em("📌"), 18, size_hint_x=None, width=dp(30)), cor=C["card2"], altura=54))
        for t in p["tarefas_hoje"][:6]:
            it = item_tarefa(t, self.atualizar)
            it.cor = C["card2"]
            k.add_widget(it)
        if not p["eventos_hoje"] and not p["tarefas_hoje"]:
            k.add_widget(texto("Nada marcado pra hoje.", 14, "sub"))
        c.add_widget(k)

        # hábitos
        if p["habitos"]:
            k = Card()
            k.add_widget(texto("Hábitos de hoje", 16, negrito=True))
            for h in p["habitos"]:
                k.add_widget(Item(f"{em(h['icone'] or '⭐')}  {h['nome']}", f"{em('🔥')} {h['sequencia']} dia(s)",
                                  marcador(h["feito_hoje"],
                                           lambda h=h: (db.marcar_habito(h["id"], "", not h["feito_hoje"]), self.atualizar())),
                                  cor=C["card2"], altura=54))
            c.add_widget(k)

        # água
        s = p["saude"]
        k = Card()
        k.add_widget(linha(texto(em("💧") + f"  Água: {s['agua_ml'] or 0} ml", 15, negrito=True),
                           btn("+250", lambda: (db.somar_agua(250), self.atualizar()), "azul", larg=70, alt=32, tam=13),
                           altura=32))
        k.add_widget(Barra(valor=(s["agua_ml"] or 0) / 2000, cor=C["azul"]))
        c.add_widget(k)

        # contas
        if p["contas_proximas"]:
            k = Card()
            k.add_widget(texto(em("🧾") + "  Contas nos próximos 7 dias", 15, negrito=True))
            for t in p["contas_proximas"]:
                k.add_widget(linha(texto(f"{t['descricao'] or t['categoria']} · {br_data(t['data'])}", 14),
                                   texto(dinheiro(t["valor"]), 14, "amarelo", alinh="right", size_hint_x=0.4), altura=24))
            c.add_widget(k)

        # metas
        if p["metas"]:
            k = Card()
            k.add_widget(texto(em("🎯") + "  Metas", 15, negrito=True))
            for m in p["metas"][:4]:
                pct = m["atual"] / m["alvo"] if m["alvo"] else 0
                k.add_widget(linha(texto(m["titulo"], 14), texto(f"{pct * 100:.0f}%", 13, "pri2", alinh="right",
                                                                 size_hint_x=None, width=dp(50)), altura=22))
                k.add_widget(Barra(valor=pct))
            c.add_widget(k)

        if not ia.chave():
            aviso_k = Card(cor=C["card2"])
            aviso_k.add_widget(texto(em("🔑") + "  Coloque sua chave da NVIDIA para ativar a Hope.", 14))
            aviso_k.add_widget(btn("Abrir ajustes", lambda: self.app.ir("ajustes"), "pri"))
            c.add_widget(aviso_k)

    def gerar_briefing(self):
        self.l_brief.text = "[color=#9AA1AE]Montando seu dia... " + em("☕") + "[/color]"

        def fim(r, e):
            def ui(dt):
                self.briefing = e or r
                self.l_brief.text = self.briefing
                self.l_brief.color = C["texto"]
            Clock.schedule_once(ui)
        ia.pedir("Monte meu resumo de hoje: o que tenho de compromissos e tarefas, o que priorizar (no máximo 3), "
                 "um alerta de finanças se houver e um incentivo para os hábitos. Seja breve e use o que sabe sobre mim.",
                 fim)


__all__ = ["TelaInicio", "sp"]
