from kivy.app import App
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import ColorProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.screenmanager import Screen

from ui import C, Btn, btn, em, texto


class Tela(Screen):
    titulo = ""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.raiz = FloatLayout()
        self.corpo = BoxLayout(orientation="vertical")
        self.raiz.add_widget(self.corpo)
        self.add_widget(self.raiz)
        self.topo = BoxLayout(size_hint_y=None, height=dp(58), padding=[dp(18), dp(8), dp(10), 0], spacing=dp(6))
        self.l_titulo = Label(text=self.titulo, markup=True, font_size=sp(24), bold=True, color=C["texto"],
                              halign="left", valign="middle")
        self.l_titulo.bind(size=lambda l, s: setattr(l, "text_size", s))
        self.topo.add_widget(self.l_titulo)
        self.corpo.add_widget(self.topo)

    def acao_topo(self, rotulo, f, larg=48):
        b = btn(rotulo, f, [0, 0, 0, 0], larg=larg, alt=44, tam=20)
        self.topo.add_widget(b)
        return b

    def botao_mais(self, f, rotulo="+"):
        b = Btn(text=rotulo, fundo=C["pri"], raio=28, size_hint=(None, None), size=(dp(56), dp(56)),
                font_size=sp(28), pos_hint={"right": 0.95, "y": 0.03})
        b.bind(on_release=lambda *_: f())
        self.raiz.add_widget(b)
        return b

    def on_pre_enter(self, *a):
        self.atualizar()

    def atualizar(self):
        pass

    @property
    def app(self):
        return App.get_running_app()


class Item(ButtonBehavior, BoxLayout):
    """Linha de lista tocável: [esquerda] título/sub [direita]."""
    cor = ColorProperty(C["card"])

    def __init__(self, titulo, sub="", esquerda=None, direita="", ao_tocar=None, riscado=False,
                 cor_direita="sub", altura=None, **kw):
        super().__init__(size_hint_y=None, height=dp(altura or (62 if sub else 50)), padding=[dp(12), dp(6)],
                         spacing=dp(10), **kw)
        with self.canvas.before:
            self._c = Color(*self.cor)
            self._r = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
        self.bind(pos=self._d, size=self._d, state=self._d)
        if esquerda is not None:
            self.add_widget(esquerda)
        meio = BoxLayout(orientation="vertical", spacing=dp(2))
        t = Label(text=(f"[s]{titulo}[/s]" if riscado else titulo), markup=True, font_size=sp(15),
                  color=C["fraco"] if riscado else C["texto"], halign="left", valign="middle", shorten=True,
                  shorten_from="right")
        t.bind(size=lambda l, s: setattr(l, "text_size", s))
        meio.add_widget(t)
        if sub:
            s = Label(text=sub, markup=True, font_size=sp(12), color=C["sub"], halign="left", valign="top",
                      shorten=True, size_hint_y=0.8)
            s.bind(size=lambda l, z: setattr(l, "text_size", z))
            meio.add_widget(s)
        self.add_widget(meio)
        if direita:
            d = Label(text=direita, markup=True, font_size=sp(14), bold=True,
                      color=C[cor_direita] if isinstance(cor_direita, str) else cor_direita,
                      size_hint_x=None, halign="right", valign="middle")
            d.texture_update()
            d.width = max(dp(40), d.texture_size[0] + dp(4))
            d.bind(size=lambda l, z: setattr(l, "text_size", z))
            self.add_widget(d)
        if ao_tocar:
            self.bind(on_release=lambda *_: ao_tocar())

    def _d(self, *_):
        self._r.pos, self._r.size = self.pos, self.size
        k = 1.25 if self.state == "down" else 1
        self._c.rgba = [min(1, x * k) for x in self.cor[:3]] + [1]


def marcador(feito, ao_tocar, cor=None):
    b = Btn(text=em("✔") if feito else "", fundo=(cor or C["verde"]) if feito else C["borda"], raio=13,
            size_hint=(None, None), size=(dp(30), dp(30)), font_size=sp(16))
    b.pos_hint = {"center_y": 0.5}
    b.bind(on_release=lambda *_: ao_tocar())
    return b


def icone(emoji, cor=None, tam=20):
    l = Label(text=em(emoji), markup=True, font_size=sp(tam), size_hint_x=None, width=dp(32),
              color=cor or C["texto"])
    return l


__all__ = ["Tela", "Item", "marcador", "icone", "texto"]
