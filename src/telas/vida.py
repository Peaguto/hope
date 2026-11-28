from datetime import date, timedelta

from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout

import db
import ia
from telas.base import Item, Tela
from ui import (C, Abas, Barra, Btn, Campo, Card, Grafico, Janela, aviso, br_data, btn, em, formulario, linha,
                lista_rolavel, num, texto, vazio)

HUMORES = [("😞", "Péssimo"), ("😕", "Ruim"), ("😐", "Ok"), ("🙂", "Bem"), ("😄", "Ótimo")]
META_AGUA = 2000


def form_nota(n=None, ao_fim=None):
    n = n or {}

    def salvar(v):
        if not v["texto"] and not v["titulo"]:
            return "A nota está vazia."
        if n.get("id"):
            db.editar_nota(n["id"], titulo=v["titulo"], texto=v["texto"], tags=v["tags"], fixada=1 if v["fixada"] else 0)
        else:
            i = db.criar_nota(v["texto"], v["titulo"], v["tags"])
            if v["fixada"]:
                db.editar_nota(i, fixada=1)
        ao_fim and ao_fim()

    def apagar():
        db.apagar_nota(n["id"])
        ao_fim and ao_fim()

    formulario("Editar nota" if n.get("id") else "Nova nota", [
        {"nome": "titulo", "rotulo": "Título", "valor": n.get("titulo", "")},
        {"nome": "texto", "rotulo": "Texto", "tipo": "longo", "valor": n.get("texto", "")},
        {"nome": "tags", "rotulo": "Etiquetas", "valor": n.get("tags", ""), "dica": "ideias, trabalho..."},
        {"nome": "fixada", "rotulo": "Fixar no topo", "tipo": "bool", "valor": n.get("fixada", 0)},
    ], salvar, apagar if n.get("id") else None)


class TelaVida(Tela):
    titulo = "Vida"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.aba = 0
        self.busca = ""
        self.corpo.add_widget(Abas(["Notas", "Diário", "Saúde"], self._aba))
        self.sv, self.caixa = lista_rolavel()
        self.corpo.add_widget(self.sv)
        self.mais = self.botao_mais(lambda: form_nota(None, self.atualizar))

    def _aba(self, i):
        self.aba = i
        self.mais.opacity = 1 if i == 0 else 0
        self.mais.disabled = i != 0
        self.atualizar()

    def atualizar(self):
        self.caixa.clear_widgets()
        [self._notas, self._diario, self._saude][self.aba]()

    # ---------------------------------------------------------- notas
    def _notas(self):
        b = Campo(hint_text="Buscar nas notas...", text=self.busca)
        b.bind(on_text_validate=lambda w: (setattr(self, "busca", w.text.strip()), self.atualizar()))
        self.caixa.add_widget(b)
        ns = db.listar_notas(self.busca)
        if not ns:
            self.caixa.add_widget(vazio("Nenhuma nota. Dica: diga à Hope \"anota que...\"", "📝"))
        for n in ns:
            prim = n["titulo"] or (n["texto"].split("\n")[0][:60])
            resto = n["texto"].replace("\n", " ")[:90] if n["titulo"] else n["texto"].replace("\n", " ")[60:150]
            sub = "  ·  ".join(x for x in [br_data(n["editada_em"][:10]), n["tags"], resto] if x)
            self.caixa.add_widget(Item((em("📌") + " " if n["fixada"] else "") + prim, sub,
                                       ao_tocar=lambda n=n: form_nota(n, self.atualizar)))

    # ---------------------------------------------------------- diário
    def _diario(self):
        d = db.diario_do_dia()
        c = Card(padding=dp(16))
        c.add_widget(texto("Como você está hoje?", 17, negrito=True))
        row = BoxLayout(size_hint_y=None, height=dp(62), spacing=dp(6))
        for i, (e, nome) in enumerate(HUMORES, 1):
            b = Btn(text=f"{em(e)}\n[size=10sp]{nome}[/size]", fundo=C["pri"] if d["humor"] == i else C["card2"],
                    height=dp(62), font_size=sp(24), halign="center")
            b.bind(on_release=lambda _b, i=i: (db.salvar_diario(humor=i), self.atualizar()))
            row.add_widget(b)
        c.add_widget(row)
        c.add_widget(texto("Sobre o dia", 13, "sub"))
        t = Campo(text=d["texto"], multiline=True, hint_text="O que aconteceu, o que sentiu...")
        c.add_widget(t)
        c.add_widget(texto("Sou grato(a) por", 13, "sub"))
        g = Campo(text=d["gratidao"], hint_text="3 coisas boas de hoje")
        c.add_widget(g)
        c.add_widget(linha(btn("Salvar", lambda: (db.salvar_diario(texto=t.text, gratidao=g.text), aviso("Diário salvo")),
                               "pri"),
                           btn(em("✨") + " Refletir com a Hope", lambda: self._refletir(t.text, g.text))))
        self.caixa.add_widget(c)
        ant = [x for x in db.diario_recente(30) if x["data"] != db.hoje()]
        if ant:
            hs = {x["data"]: x["humor"] for x in db.diario_recente(30)}
            k = Card()
            k.add_widget(texto("Humor dos últimos 14 dias", 14, negrito=True))
            dias = [(date.today() - timedelta(days=13 - i)) for i in range(14)]
            k.add_widget(Grafico(dados=[(str(x.day), hs.get(x.isoformat(), 0)) for x in dias], cor=C["rosa"], height=dp(110)))
            self.caixa.add_widget(k)
            self.caixa.add_widget(texto("Dias anteriores", 15, negrito=True))
            for x in ant:
                self.caixa.add_widget(Item(f"{em(HUMORES[x['humor'] - 1][0]) if x['humor'] else ''}  {br_data(x['data'])}",
                                           (x["texto"] or x["gratidao"]).replace("\n", " ")[:120],
                                           ao_tocar=lambda x=x: self._ver_dia(x)))

    def _ver_dia(self, x):
        j = Janela(br_data(x["data"]).capitalize())
        if x["humor"]:
            j.card.add_widget(texto(em(HUMORES[x["humor"] - 1][0]) + "  " + HUMORES[x["humor"] - 1][1], 16))
        if x["texto"]:
            j.card.add_widget(texto(x["texto"], 14))
        if x["gratidao"]:
            j.card.add_widget(texto("Gratidão: " + x["gratidao"], 13, "sub"))
        j.card.add_widget(btn("Fechar", j.dismiss))
        j.open()

    def _refletir(self, txt, grat):
        db.salvar_diario(texto=txt, gratidao=grat)
        j = Janela("Hope")
        l = texto("Lendo seu dia... " + em("💭"), 15)
        j.card.add_widget(l)
        j.card.add_widget(btn("Fechar", j.dismiss))
        j.open()
        ia.pedir(f"Este é meu diário de hoje. Humor {db.diario_do_dia()['humor']}/5. Texto: {txt!r}. Gratidão: {grat!r}. "
                 "Responda com carinho e de forma breve: uma reflexão, uma pergunta para eu pensar e, se fizer sentido, "
                 "uma sugestão pequena para amanhã.",
                 lambda r, e: Clock.schedule_once(lambda dt: setattr(l, "text", e or r)))

    # ---------------------------------------------------------- saúde
    def _saude(self):
        s = db.saude_do_dia()
        agua = s["agua_ml"] or 0
        c = Card(padding=dp(16))
        c.add_widget(linha(texto(em("💧") + "  Água hoje", 17, negrito=True),
                           texto(f"{agua} / {META_AGUA} ml", 15, "azul", negrito=True, alinh="right"), altura=28))
        c.add_widget(Barra(valor=agua / META_AGUA, cor=C["azul"], height=dp(12)))
        c.add_widget(linha(*[btn(f"+{ml}", lambda ml=ml: (db.somar_agua(ml), self.atualizar()), alt=40)
                             for ml in (200, 300, 500)],
                           btn("-200", lambda: (db.somar_agua(-200), self.atualizar()), alt=40, larg=64), altura=40))
        self.caixa.add_widget(c)

        k = Card(padding=dp(16))
        k.add_widget(texto("Registro de hoje", 17, negrito=True))
        campos = {}
        for nome, rot, dica in [("sono_h", "Sono (horas)", "7,5"), ("peso", "Peso (kg)", "70,0"),
                                ("treino_min", "Treino (min)", "30"), ("treino_tipo", "Tipo de treino", "corrida, academia..."),
                                ("passos", "Passos", "8000")]:
            v = s.get(nome)
            w = Campo(text="" if v in (None, 0, "") else (f"{v:g}" if isinstance(v, float) else str(v)), hint_text=dica,
                      input_filter=None if nome == "treino_tipo" else "float")
            campos[nome] = w
            k.add_widget(linha(texto(rot, 14, "sub", size_hint_x=0.45), w))

        def salvar():
            dados = {}
            for nome, w in campos.items():
                if nome == "treino_tipo":
                    dados[nome] = w.text.strip()
                elif w.text.strip():
                    x = num(w.text, None)
                    dados[nome] = int(x) if nome in ("treino_min", "passos") and x is not None else x
            db.salvar_saude(**dados)
            aviso("Saúde salva " + em("💪"))
            self.atualizar()
        k.add_widget(btn("Salvar", salvar, "pri"))
        self.caixa.add_widget(k)

        hist = db.saude_recente(14)
        if hist:
            m = {h["data"]: h for h in hist}
            dias = [(date.today() - timedelta(days=6 - i)) for i in range(7)]
            g = Card()
            g.add_widget(texto("Sono da semana (h)", 14, negrito=True))
            g.add_widget(Grafico(dados=[(str(d.day), (m.get(d.isoformat()) or {}).get("sono_h") or 0) for d in dias],
                                 cor=C["pri2"], height=dp(110)))
            g.add_widget(texto("Água da semana (ml)", 14, negrito=True))
            g.add_widget(Grafico(dados=[(str(d.day), (m.get(d.isoformat()) or {}).get("agua_ml") or 0) for d in dias],
                                 cor=C["azul"], height=dp(110)))
            pesos = [h for h in hist if h["peso"]]
            if pesos:
                g.add_widget(texto(f"Peso mais recente: {pesos[0]['peso']:g} kg ({br_data(pesos[0]['data'])})", 13, "sub"))
            self.caixa.add_widget(g)
