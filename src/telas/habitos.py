from datetime import date, timedelta

from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label

import db
from telas.base import Tela
from ui import (C, Abas, Anel, Barra, Btn, Card, DIAS_CURTOS, aviso, br_data, btn, em, formulario, linha,
                lista_rolavel, texto, vazio)

SUGESTOES = [("💧", "Beber 2L de água"), ("🏃", "Exercício"), ("📖", "Ler 20 min"), ("🧘", "Meditar"),
             ("😴", "Dormir antes das 23h"), ("🥗", "Comer bem"), ("📵", "Menos celular"), ("✍️", "Escrever no diário")]


def form_habito(h=None, ao_fim=None):
    h = h or {}

    def salvar(v):
        if not v["nome"]:
            return "Dê um nome para o hábito."
        meta = int(v["meta_semana"] or 7)
        if h.get("id"):
            db.editar_habito(h["id"], nome=v["nome"], icone=v["icone"], meta_semana=meta)
        else:
            db.criar_habito(v["nome"], v["icone"], meta)
        ao_fim and ao_fim()

    def apagar():
        db.apagar_habito(h["id"])
        ao_fim and ao_fim()

    formulario("Editar hábito" if h.get("id") else "Novo hábito", [
        {"nome": "nome", "rotulo": "Hábito", "valor": h.get("nome", ""), "dica": "Ex.: ler 20 minutos"},
        {"nome": "icone", "rotulo": "Emoji", "valor": h.get("icone", ""), "dica": "Ex.: 📖"},
        {"nome": "meta_semana", "rotulo": "Vezes por semana", "tipo": "numero", "valor": h.get("meta_semana", 7)},
    ], salvar, apagar if h.get("id") else None)


def form_meta(m=None, ao_fim=None):
    m = m or {}

    def salvar(v):
        if not v["titulo"]:
            return "Dê um nome para a meta."
        dados = dict(titulo=v["titulo"], descricao=v["descricao"], alvo=v["alvo"] or 100, atual=v["atual"] or 0,
                     unidade=v["unidade"] or "%", prazo=v["prazo"], area=v["area"])
        if m.get("id"):
            dados["concluida"] = 1 if dados["atual"] >= dados["alvo"] else 0
            db.editar_meta(m["id"], **dados)
        else:
            db.criar_meta(**dados)
        ao_fim and ao_fim()

    def apagar():
        db.apagar_meta(m["id"])
        ao_fim and ao_fim()

    formulario("Editar meta" if m.get("id") else "Nova meta", [
        {"nome": "titulo", "rotulo": "Meta", "valor": m.get("titulo", ""), "dica": "Ex.: juntar reserva de emergência"},
        {"nome": "atual", "rotulo": "Onde estou", "tipo": "numero", "valor": m.get("atual", 0)},
        {"nome": "alvo", "rotulo": "Aonde quero chegar", "tipo": "numero", "valor": m.get("alvo", 100)},
        {"nome": "unidade", "rotulo": "Unidade", "valor": m.get("unidade", "%"), "dica": "%, R$, kg, livros..."},
        {"nome": "prazo", "rotulo": "Prazo", "tipo": "data", "valor": m.get("prazo", "")},
        {"nome": "area", "rotulo": "Área", "tipo": "escolha", "valor": m.get("area", "Pessoal"),
         "opcoes": ["Pessoal", "Saúde", "Finanças", "Carreira", "Estudos", "Relacionamentos", "Lazer"]},
        {"nome": "descricao", "rotulo": "Por que isso importa", "tipo": "longo", "valor": m.get("descricao", "")},
    ], salvar, apagar if m.get("id") else None)


def cartao_habito(h, ao_mudar, compacto=False):
    c = Card(padding=[dp(14), dp(12)], spacing=dp(8))

    def alterna():
        db.marcar_habito(h["id"], db.hoje(), not h["feito_hoje"])
        if not h["feito_hoje"]:
            aviso(f"{em(h['icone'] or '🔥')}  Sequência: {db.sequencia(h['id'])} dia(s)!")
        ao_mudar()

    topo = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
    topo.add_widget(Label(text=em(h["icone"] or "⭐"), markup=True, font_size=sp(24), size_hint_x=None, width=dp(34)))
    nome = BoxLayout(orientation="vertical")
    l1 = Label(text=h["nome"], font_size=sp(15), bold=True, color=C["texto"], halign="left", valign="middle",
               shorten=True)
    l1.bind(size=lambda l, s: setattr(l, "text_size", s))
    l2 = Label(text=f"{em('🔥')} {h['sequencia']} dia(s)  ·  {h['semana']}/{h['meta_semana']} na semana",
               markup=True, font_size=sp(12), color=C["sub"], halign="left", valign="middle")
    l2.bind(size=lambda l, s: setattr(l, "text_size", s))
    nome.add_widget(l1)
    nome.add_widget(l2)
    topo.add_widget(nome)
    b = Btn(text=em("✔") if h["feito_hoje"] else "", fundo=C["verde"] if h["feito_hoje"] else C["borda"], raio=22,
            size_hint=(None, None), size=(dp(44), dp(44)), font_size=sp(20))
    b.bind(on_release=lambda *_: alterna())
    topo.add_widget(b)
    c.add_widget(topo)
    if not compacto:
        dias = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(6))
        for i, feito in enumerate(h["ultimos7"]):
            d = date.today() - timedelta(days=6 - i)
            dias.add_widget(Btn(text=f"[size=10sp]{DIAS_CURTOS[d.weekday()]}[/size]", fundo=C["verde"] if feito else C["card2"],
                                raio=8, height=dp(34), color=C["texto"] if feito else C["fraco"],
                                on_release=lambda _b, d=d, f=feito: (db.marcar_habito(h["id"], d.isoformat(), not f), ao_mudar())))
        c.add_widget(dias)
        c.add_widget(btn("editar", lambda: form_habito(h, ao_mudar), [0, 0, 0, 0], alt=26, tam=12, color=C["fraco"]))
    return c


class TelaHabitos(Tela):
    titulo = "Hábitos e metas"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.aba = 0
        self.corpo.add_widget(Abas(["Hábitos", "Metas"], self._aba))
        self.sv, self.caixa = lista_rolavel()
        self.corpo.add_widget(self.sv)
        self.botao_mais(lambda: form_habito(None, self.atualizar) if self.aba == 0 else form_meta(None, self.atualizar))

    def _aba(self, i):
        self.aba = i
        self.atualizar()

    def atualizar(self):
        self.caixa.clear_widgets()
        (self._habitos if self.aba == 0 else self._metas)()

    def _habitos(self):
        hs = db.listar_habitos()
        if hs:
            feitos = sum(h["feito_hoje"] for h in hs)
            k = Card(cor=C["card"])
            row = BoxLayout(size_hint_y=None, height=dp(70), spacing=dp(14))
            row.add_widget(Anel(valor=feitos / len(hs), rotulo=f"{feitos}/{len(hs)}", cor=C["verde"]))
            col = BoxLayout(orientation="vertical")
            col.add_widget(texto("Hoje", 18, negrito=True))
            col.add_widget(texto("Tudo feito! " + em("🏆") if feitos == len(hs) else
                                 f"Faltam {len(hs) - feitos} hábito(s)", 13, "sub"))
            row.add_widget(col)
            k.add_widget(row)
            self.caixa.add_widget(k)
        for h in hs:
            self.caixa.add_widget(cartao_habito(h, self.atualizar))
        if not hs:
            self.caixa.add_widget(vazio("Comece com um hábito pequeno. Algumas ideias:", "🌱"))
            existentes = set()
            for e, n in SUGESTOES:
                if n not in existentes:
                    self.caixa.add_widget(btn(f"{em(e)}  {n}", lambda e=e, n=n: (db.criar_habito(n, e), self.atualizar())))

    def _metas(self):
        ms = db.listar_metas()
        if not ms:
            self.caixa.add_widget(vazio("Sem metas ainda. Crie uma no + ou peça para a Hope te ajudar a definir.", "🎯"))
        for m in ms:
            c = Card(padding=dp(14))
            pct = (m["atual"] / m["alvo"]) if m["alvo"] else 0
            cab = f"{em('🏆') + ' ' if m['concluida'] else ''}{m['titulo']}"
            c.add_widget(linha(texto(cab, 16, negrito=True), texto(f"{pct * 100:.0f}%", 15, "pri2", negrito=True,
                                                                   alinh="right", size_hint_x=None, width=dp(60)),
                               altura=26))
            c.add_widget(Barra(valor=pct, cor=C["verde"] if m["concluida"] else C["pri"], height=dp(10)))
            info = [f"{m['atual']:g} / {m['alvo']:g} {m['unidade']}", m["area"]]
            if m["prazo"]:
                dias = (date.fromisoformat(m["prazo"]) - date.today()).days
                info.append(f"até {br_data(m['prazo'])}" + (f" ({dias} dias)" if dias > 0 else " [color=#FF5D6C](passou)[/color]"))
            c.add_widget(texto("  ·  ".join(info), 12, "sub"))
            if m["descricao"]:
                c.add_widget(texto(m["descricao"], 13, "sub"))
            c.add_widget(linha(btn("Atualizar progresso", lambda m=m: self._progresso(m), alt=36, tam=13),
                               btn("Editar", lambda m=m: form_meta(m, self.atualizar), alt=36, tam=13, larg=80),
                               altura=36))
            self.caixa.add_widget(c)

    def _progresso(self, m):
        def salvar(v):
            if v["atual"] is None:
                return "Informe o valor."
            db.editar_meta(m["id"], atual=v["atual"], concluida=1 if v["atual"] >= m["alvo"] else 0)
            if v["atual"] >= m["alvo"]:
                aviso("Meta batida! " + em("🏆"))
            self.atualizar()
        formulario(m["titulo"], [{"nome": "atual", "rotulo": f"Onde estou agora ({m['unidade']})", "tipo": "numero",
                                  "valor": m["atual"]}], salvar)
