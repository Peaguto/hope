"""Peças visuais reaproveitadas por todas as telas (tema escuro)."""
import calendar
from datetime import date, timedelta

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Line, RoundedRectangle
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ColorProperty, ListProperty, NumericProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner, SpinnerOption
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget


def hexc(h, a=1):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)] + [a]


C = {
    "fundo": hexc("0F1115"), "card": hexc("1A1D24"), "card2": hexc("232733"), "borda": hexc("2E3340"),
    "texto": hexc("ECEEF2"), "sub": hexc("9AA1AE"), "fraco": hexc("626A79"),
    "pri": hexc("7C6CFF"), "pri2": hexc("A79BFF"), "verde": hexc("35C98A"), "vermelho": hexc("FF5D6C"),
    "amarelo": hexc("FFC34D"), "azul": hexc("4DA8FF"), "rosa": hexc("FF7AC6"),
}
PRIORIDADES = [("Baixa", C["fraco"]), ("Normal", C["azul"]), ("Alta", C["amarelo"]), ("Urgente", C["vermelho"])]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
         "outubro", "novembro", "dezembro"]
DIAS_CURTOS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]


def em(x):
    """Emoji com a fonte de emoji (Labels com markup)."""
    return f"[font=Emoji]{x}[/font]" if x else ""


def br_data(iso, curto=False):
    if not iso:
        return ""
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    h = date.today()
    if d == h:
        return "hoje"
    if d == h + timedelta(days=1):
        return "amanhã"
    if d == h - timedelta(days=1):
        return "ontem"
    if curto or abs((d - h).days) < 7:
        return f"{DIAS_CURTOS[d.weekday()]} {d.day:02d}/{d.month:02d}"
    return f"{d.day:02d}/{d.month:02d}/{d.year}"


def dinheiro(v):
    s = f"{abs(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-" if v < 0 else "") + "R$ " + s


def num(txt, padrao=0.0):
    try:
        return float(str(txt).replace("R$", "").replace(".", "").replace(",", ".").strip()) \
            if "," in str(txt) else float(str(txt).strip())
    except (TypeError, ValueError):
        return padrao


Builder.load_string("""
#:import C ui.C
#:import dp kivy.metrics.dp

<Card>:
    orientation: 'vertical'
    size_hint_y: None
    height: self.minimum_height
    padding: dp(14)
    spacing: dp(8)
    canvas.before:
        Color:
            rgba: self.cor
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(self.raio)]

<Texto>:
    size_hint_y: None
    height: self.texture_size[1]
    text_size: self.width, None
    markup: True
    color: C['texto']
    font_size: '15sp'
    halign: 'left'
    valign: 'middle'

<Titulo@Texto>:
    font_size: '20sp'
    bold: True

<Sub@Texto>:
    font_size: '13sp'
    color: C['sub']

<Btn>:
    background_normal: ''
    background_down: ''
    background_color: 0, 0, 0, 0
    markup: True
    size_hint_y: None
    height: dp(44)
    font_size: '15sp'
    bold: True
    color: C['texto']
    canvas.before:
        Color:
            rgba: [c * (0.8 if self.state == 'down' else 1) for c in self.fundo[:3]] + [self.fundo[3]]
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(self.raio)]

<Campo>:
    background_normal: ''
    background_active: ''
    background_color: C['card2']
    foreground_color: C['texto']
    hint_text_color: C['fraco']
    cursor_color: C['pri2']
    selection_color: C['pri'][:3] + [0.4]
    padding: dp(12), dp(11)
    font_size: '15sp'
    size_hint_y: None
    height: dp(44) if not self.multiline else dp(120)
    write_tab: False

<Opcao>:
    background_normal: ''
    background_color: C['card2']
    color: C['texto']
    height: dp(42)

<Escolha>:
    background_normal: ''
    background_down: ''
    background_color: C['card2']
    color: C['texto']
    size_hint_y: None
    height: dp(44)
    option_cls: 'Opcao'

<Rolagem>:
    do_scroll_x: False
    bar_width: dp(3)
    bar_color: C['pri'][:3] + [0.6]
    bar_inactive_color: 0, 0, 0, 0
    effect_cls: 'ScrollEffect'
""")


class Card(BoxLayout):
    cor = ColorProperty(C["card"])
    raio = NumericProperty(16)


class Texto(Label):
    pass


class Btn(Button):
    fundo = ColorProperty(C["card2"])
    raio = NumericProperty(12)


class Campo(TextInput):
    def __init__(self, **kw):
        kw.setdefault("multiline", False)  # o padrão do Kivy é várias linhas
        super().__init__(**kw)


class Opcao(SpinnerOption):
    pass


class Escolha(Spinner):
    pass


class Rolagem(ScrollView):
    pass


def lista_rolavel(espaco=10, pad=(14, 8, 14, 90)):
    """Devolve (scrollview, caixa) — coloque os itens na caixa."""
    sv = Rolagem()
    caixa = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(espaco),
                      padding=[dp(p) for p in pad])
    caixa.bind(minimum_height=caixa.setter("height"))
    sv.add_widget(caixa)
    return sv, caixa


def linha(*widgets, altura=44, espaco=8):
    b = BoxLayout(size_hint_y=None, height=dp(altura), spacing=dp(espaco))
    for w in widgets:
        if w.size_hint_y is None:
            w.pos_hint = {"center_y": 0.5}  # centraliza textos mais baixos que a linha
        b.add_widget(w)
    return b


def texto(t, tam=15, cor="texto", negrito=False, alinh="left", **kw):
    return Texto(text=t, font_size=sp(tam), color=C[cor] if isinstance(cor, str) else cor,
                 bold=negrito, halign=alinh, **kw)


def btn(t, ao_tocar=None, cor="card2", larg=None, alt=44, tam=15, **kw):
    b = Btn(text=t, fundo=C[cor] if isinstance(cor, str) else cor, height=dp(alt), font_size=sp(tam), **kw)
    if larg:
        b.size_hint_x = None
        b.width = dp(larg)
    if ao_tocar:
        b.bind(on_release=lambda *_: ao_tocar())
    return b


def espaco(h=8):
    return Widget(size_hint_y=None, height=dp(h))


class Barra(Widget):
    """Barra de progresso arredondada (valor de 0 a 1)."""
    valor = NumericProperty(0)
    cor = ColorProperty(C["pri"])

    def __init__(self, **kw):
        kw.setdefault("size_hint_y", None)
        kw.setdefault("height", dp(8))
        super().__init__(**kw)
        self.bind(pos=self._d, size=self._d, valor=self._d, cor=self._d)

    def _d(self, *_):
        self.canvas.clear()
        with self.canvas:
            Color(*C["card2"])
            RoundedRectangle(pos=self.pos, size=self.size, radius=[self.height / 2])
            Color(*self.cor)
            w = max(self.height, self.width * max(0, min(1, self.valor))) if self.valor > 0 else 0
            if w:
                RoundedRectangle(pos=self.pos, size=(w, self.height), radius=[self.height / 2])


class Grafico(Widget):
    """Gráfico de barras simples: dados = [(rotulo, valor), ...]."""
    dados = ListProperty([])
    cor = ColorProperty(C["pri"])
    destaque = NumericProperty(-1)

    def __init__(self, **kw):
        kw.setdefault("size_hint_y", None)
        kw.setdefault("height", dp(130))
        super().__init__(**kw)
        self._rot = []
        self.bind(pos=self._d, size=self._d, dados=self._d)

    def _d(self, *_):
        self.canvas.clear()
        for l in self._rot:
            self.remove_widget(l)
        self._rot = []
        if not self.dados:
            return
        mx = max(v for _, v in self.dados) or 1
        n = len(self.dados)
        larg = self.width / n
        base = self.y + dp(20)
        alt = self.height - dp(26)
        with self.canvas:
            for i, (r, v) in enumerate(self.dados):
                Color(*(self.cor if i == self.destaque or self.destaque < 0 else C["card2"]))
                h = max(dp(3), alt * v / mx) if v else dp(3)
                RoundedRectangle(pos=(self.x + i * larg + larg * 0.18, base), size=(larg * 0.64, h), radius=[dp(4)])
        for i, (r, v) in enumerate(self.dados):
            l = Label(text=r, font_size=sp(11), color=C["sub"], size=(larg, dp(18)),
                      pos=(self.x + i * larg, self.y))
            self.add_widget(l)
            self._rot.append(l)


class Anel(Widget):
    """Anel de progresso (0 a 1) com texto no meio."""
    valor = NumericProperty(0)
    cor = ColorProperty(C["pri"])
    rotulo = StringProperty("")

    def __init__(self, **kw):
        kw.setdefault("size_hint", (None, None))
        kw.setdefault("size", (dp(64), dp(64)))
        super().__init__(**kw)
        self._l = Label(markup=True, font_size=sp(13), bold=True, color=C["texto"], halign="center")
        self.add_widget(self._l)
        self.bind(pos=self._d, size=self._d, valor=self._d, rotulo=self._d)

    def _d(self, *_):
        self.canvas.before.clear()
        cx, cy = self.center
        r = min(self.width, self.height) / 2 - dp(4)
        with self.canvas.before:
            Color(*C["card2"])
            Line(circle=(cx, cy, r), width=dp(4))
            Color(*self.cor)
            if self.valor > 0:
                Line(circle=(cx, cy, r, 0, 360 * min(1, self.valor)), width=dp(4), cap="round")
        self._l.text = self.rotulo
        self._l.size = self.size
        self._l.pos = self.pos


# ---------------------------------------------------------------- janelas
class Janela(ModalView):
    def __init__(self, titulo="", **kw):
        kw.setdefault("size_hint", (0.94, None))
        kw.setdefault("auto_dismiss", True)
        super().__init__(background="", background_color=[0, 0, 0, 0], overlay_color=[0, 0, 0, 0.6], **kw)
        self.card = Card(cor=C["card"], raio=20, padding=dp(18), spacing=dp(10))
        self.card.bind(height=lambda *_: setattr(self, "height", min(self.card.height, Window.height * 0.9)))
        if titulo:
            self.card.add_widget(texto(titulo, 19, negrito=True))
        self.add_widget(self.card)


def confirmar(msg, ao_sim, sim="Sim", perigo=False):
    j = Janela()
    j.card.add_widget(texto(msg, 16))
    j.card.add_widget(espaco(4))

    def ok():
        j.dismiss()
        ao_sim()
    j.card.add_widget(linha(btn("Cancelar", j.dismiss), btn(sim, ok, "vermelho" if perigo else "pri")))
    j.open()


def aviso(msg, seg=2.2):
    """Toast discreto no rodapé."""
    l = Label(text=msg, markup=True, font_size=sp(14), color=C["texto"], size_hint=(None, None),
              halign="center", padding=(dp(16), dp(10)))
    l.texture_update()  # texture_size já inclui o padding
    largura = min(Window.width - dp(32), l.texture_size[0] + dp(2))
    l.text_size = (largura, None)  # text_size também inclui o padding: não descontar de novo
    l.texture_update()
    l.size = (largura, l.texture_size[1])
    l.pos = ((Window.width - l.width) / 2, dp(96))
    with l.canvas.before:
        Color(*C["card2"])
        rr = RoundedRectangle(pos=l.pos, size=l.size, radius=[dp(14)])
    l.bind(pos=lambda *_: setattr(rr, "pos", l.pos))
    l.opacity = 0
    Window.add_widget(l)
    Animation(opacity=1, d=0.15).start(l)
    Clock.schedule_once(lambda dt: (Animation(opacity=0, d=0.3) + Animation(d=0)).start(l), seg)
    Clock.schedule_once(lambda dt: Window.remove_widget(l), seg + 0.4)


class Calendario(BoxLayout):
    """Calendário mensal. ao_escolher(iso). marcados: função (ini, fim) -> set de iso."""

    def __init__(self, ao_escolher, selecionado="", marcados=None, **kw):
        super().__init__(orientation="vertical", size_hint_y=None, spacing=dp(6), **kw)
        self.ao_escolher = ao_escolher
        self.marcados = marcados
        d = date.fromisoformat(selecionado) if selecionado else date.today()
        self.sel = selecionado or ""
        self.ano, self.mes = d.year, d.month
        self.desenhar()

    def mudar(self, delta):
        m = self.mes + delta
        self.ano += (m - 1) // 12
        self.mes = (m - 1) % 12 + 1
        self.desenhar()

    def desenhar(self):
        self.clear_widgets()
        topo = linha(btn("‹", lambda: self.mudar(-1), larg=44),
                     texto(f"{MESES[self.mes - 1].capitalize()} {self.ano}", 16, negrito=True, alinh="center"),
                     btn("›", lambda: self.mudar(1), larg=44), altura=40)
        self.add_widget(topo)
        g = GridLayout(cols=7, size_hint_y=None, spacing=dp(3), row_default_height=dp(38),
                       row_force_default=True)
        g.bind(minimum_height=g.setter("height"))
        for d in DIAS_CURTOS:
            g.add_widget(Label(text=d, font_size=sp(11), color=C["sub"]))
        semanas = calendar.Calendar(0).monthdatescalendar(self.ano, self.mes)
        marc = self.marcados(semanas[0][0].isoformat(), semanas[-1][-1].isoformat()) if self.marcados else set()
        h = date.today()
        for sem in semanas:
            for d in sem:
                iso = d.isoformat()
                cor = C["pri"] if iso == self.sel else (C["card2"] if d == h else [0, 0, 0, 0])
                t = str(d.day) + ("\n[size=8sp][color=#A79BFF]•[/color][/size]" if iso in marc else "")
                b = Btn(text=t, fundo=cor, raio=10, height=dp(38), font_size=sp(14), bold=d == h,
                        color=C["texto"] if d.month == self.mes else C["fraco"], halign="center")
                b.bind(on_release=lambda _b, iso=iso: self._clica(iso))
                g.add_widget(b)
        self.add_widget(g)
        self.height = dp(40) + dp(6) + dp(41) * (len(semanas) + 1)

    def _clica(self, iso):
        self.sel = iso
        self.desenhar()
        self.ao_escolher(iso)


def escolher_data(atual, ao_escolher):
    j = Janela("Escolher data")

    def fim(iso):
        j.dismiss()
        ao_escolher(iso)
    j.card.add_widget(Calendario(fim, atual))
    h = date.today()
    j.card.add_widget(linha(btn("Hoje", lambda: fim(h.isoformat())),
                            btn("Amanhã", lambda: fim((h + timedelta(days=1)).isoformat())),
                            btn("Sem data", lambda: fim(""))))
    j.open()


class CampoData(Btn):
    valor = StringProperty("")

    def __init__(self, valor="", **kw):
        super().__init__(fundo=C["card2"], halign="left", **kw)
        self.bind(valor=self._t, size=self._t)
        self.valor = valor or ""
        self._t()
        self.bind(on_release=lambda *_: escolher_data(self.valor, lambda v: setattr(self, "valor", v)))

    def _t(self, *_):
        self.text_size = (self.width - dp(24), None)
        self.text = (em("📅") + "  " + br_data(self.valor)) if self.valor else "[color=#626A79]Sem data[/color]"


class Alternar(Btn):
    ativo = BooleanProperty(False)

    def __init__(self, rotulo, ativo=False, **kw):
        self.rotulo = rotulo
        super().__init__(**kw)
        self.bind(ativo=self._t)
        self.ativo = ativo
        self._t()
        self.bind(on_release=lambda *_: setattr(self, "ativo", not self.ativo))

    def _t(self, *_):
        self.fundo = C["pri"] if self.ativo else C["card2"]
        self.text = (em("✔") + "  " if self.ativo else "") + self.rotulo


def formulario(titulo, campos, ao_salvar, apagar=None, extra=None):
    """campos: lista de dicts {nome, rotulo, tipo, valor, opcoes, dica}.
    tipo: texto | longo | numero | data | hora | escolha | bool | senha.
    ao_salvar(dict) -> True/None fecha; string = mensagem de erro."""
    j = Janela(titulo)
    ws = {}
    sv, caixa = lista_rolavel(8, (0, 0, 0, 0))
    for c in campos:
        tipo = c.get("tipo", "texto")
        if tipo != "bool":
            caixa.add_widget(texto(c["rotulo"], 13, "sub"))
        v = c.get("valor", "")
        if tipo == "data":
            w = CampoData(v)
        elif tipo == "escolha":
            w = Escolha(text=str(v) if v not in (None, "") else c["opcoes"][0], values=c["opcoes"])
        elif tipo == "bool":
            w = Alternar(c["rotulo"], bool(v))
        else:
            w = Campo(text="" if v is None else (f"{v:g}" if isinstance(v, float) else str(v)),
                      hint_text=c.get("dica", ""), multiline=tipo == "longo",
                      input_filter="float" if tipo == "numero" else None, password=tipo == "senha")
        ws[c["nome"]] = (w, tipo)
        caixa.add_widget(w)
    sv.size_hint_y = None
    sv.height = min(caixa.height, Window.height * 0.55)
    caixa.bind(height=lambda *_: setattr(sv, "height", min(caixa.height, Window.height * 0.55)))
    j.card.add_widget(sv)
    erro = texto("", 13, "vermelho")
    j.card.add_widget(erro)

    def salvar():
        out = {}
        for n, (w, tipo) in ws.items():
            if tipo == "data":
                out[n] = w.valor
            elif tipo == "escolha":
                out[n] = w.text
            elif tipo == "bool":
                out[n] = w.ativo
            elif tipo == "numero":
                out[n] = num(w.text, None) if w.text.strip() else None
            else:
                out[n] = w.text.strip()
        r = ao_salvar(out)
        if isinstance(r, str):
            erro.text = r
        else:
            j.dismiss()

    botoes = []
    if apagar:
        botoes.append(btn("Apagar", lambda: confirmar("Apagar mesmo?", lambda: (j.dismiss(), apagar()),
                                                      "Apagar", True), "card2", larg=90))
    botoes += [btn("Cancelar", j.dismiss), btn("Salvar", salvar, "pri")]
    if extra:
        j.card.add_widget(extra)
    j.card.add_widget(linha(*botoes))
    j.open()
    # foca o primeiro campo de texto
    for w, tipo in ws.values():
        if isinstance(w, TextInput):
            Clock.schedule_once(lambda dt, w=w: setattr(w, "focus", True), 0.2)
            break
    return j


def menu(titulo, opcoes):
    """opcoes: lista de (rotulo, funcao)."""
    j = Janela(titulo)
    for rot, f in opcoes:
        j.card.add_widget(btn(rot, lambda f=f: (j.dismiss(), f()), halign="left"))
    j.card.add_widget(btn("Fechar", j.dismiss, [0, 0, 0, 0]))
    j.open()


class Abas(BoxLayout):
    """Faixa de abas (pílulas). ao_mudar(indice)."""

    def __init__(self, nomes, ao_mudar, **kw):
        super().__init__(size_hint_y=None, height=dp(52), spacing=dp(6), padding=[dp(14), dp(8)], **kw)
        self.ao_mudar = ao_mudar
        self.bts = []
        for i, n in enumerate(nomes):
            b = Btn(text=n, height=dp(36), raio=18, font_size=sp(14))
            b.bind(on_release=lambda _b, i=i: self.ir(i))
            self.bts.append(b)
            self.add_widget(b)
        self.atual = 0
        self._pinta()

    def _pinta(self):
        for i, b in enumerate(self.bts):
            b.fundo = C["pri"] if i == self.atual else C["card"]
            b.color = C["texto"] if i == self.atual else C["sub"]

    def ir(self, i):
        self.atual = i
        self._pinta()
        self.ao_mudar(i)


def vazio(msg, emoji="✨"):
    c = Card(cor=[0, 0, 0, 0], padding=dp(24))
    c.add_widget(texto(em(emoji), 34, alinh="center"))
    c.add_widget(texto(msg, 14, "sub", alinh="center"))
    return c
