from kivy.animation import Animation
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse
from kivy.metrics import dp, sp
from kivy.properties import NumericProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.modalview import ModalView
from kivy.uix.widget import Widget

import acoes
import db
import ia
from telas.base import Tela
from ui import C, Btn, Campo, Card, btn, confirmar, em, espaco, lista_rolavel, texto

SUGESTOES = ["Como está meu dia?", "Gastei 35 no almoço", "Me lembra de ligar pro banco amanhã às 10h",
             "Marca que bebi 500ml de água", "Quanto gastei esse mês?", "Me ajuda a planejar a semana",
             "Põe um timer de 25 minutos", "O que você já sabe sobre mim?"]


def falar_ligado():
    return db.cfg("falar", "1") == "1"


class Orbe(Widget):
    """Bolinha animada da Hope (pulsa enquanto pensa/ouve)."""

    escala = NumericProperty(1.0)

    def __init__(self, tam=56, **kw):
        super().__init__(size_hint=(None, None), size=(dp(tam), dp(tam)), **kw)
        self._anim = None
        self.bind(pos=self._d, size=self._d, escala=self._d)

    def _d(self, *_):
        self.canvas.clear()
        cx, cy = self.center
        r = self.width / 2
        with self.canvas:
            Color(*C["pri"][:3], 0.25)
            Ellipse(pos=(cx - r * self.escala, cy - r * self.escala), size=(2 * r * self.escala,) * 2)
            Color(*C["pri"])
            Ellipse(pos=(cx - r * 0.7, cy - r * 0.7), size=(r * 1.4, r * 1.4))
            Color(*C["pri2"])
            Ellipse(pos=(cx - r * 0.35, cy - r * 0.2), size=(r * 0.5, r * 0.5))

    def pulsar(self, sim=True):
        if self._anim:
            self._anim.cancel(self)
            self._anim = None
        if sim:
            self._anim = Animation(escala=0.75, d=0.5, t="in_out_sine") + Animation(escala=1.0, d=0.5, t="in_out_sine")
            self._anim.repeat = True
            self._anim.start(self)
        else:
            self.escala = 1.0


def bolha(txt, de_mim):
    linha_ = BoxLayout(size_hint_y=None, padding=[dp(0), 0])
    c = Card(cor=C["pri"] if de_mim else C["card"], raio=18, padding=[dp(14), dp(10)], size_hint_x=None)
    t = texto(txt, 15)
    c.add_widget(t)

    def ajusta(*_):
        largura_max = linha_.width * 0.84
        t.text_size = (None, None)
        t.texture_update()
        w = min(largura_max - dp(28), t.texture_size[0])
        t.text_size = (w, None)
        t.texture_update()
        c.width = w + dp(28)
        linha_.height = c.height
    linha_.bind(width=ajusta)
    c.bind(height=lambda *_: setattr(linha_, "height", c.height))
    if de_mim:
        linha_.add_widget(Widget())
    linha_.add_widget(c)
    if not de_mim:
        linha_.add_widget(Widget())
    return linha_


def chip_acao(rotulo, res):
    ok = res.get("ok", True) if isinstance(res, dict) else True
    extra = ""
    if isinstance(res, dict) and res.get("feito"):
        extra = " · " + res["feito"]
    elif isinstance(res, dict) and res.get("erro"):
        extra = " · " + res["erro"]
    cor = "#35C98A" if ok else "#FF5D6C"
    return texto(f"[color={cor}]{em('✔') if ok else em('✖')}[/color] [color=#9AA1AE]{rotulo}{extra}[/color]", 12)


class TelaHope(Tela):
    titulo = "Hope"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.l_titulo.text = "Hope  [size=13sp][color=#9AA1AE]sua assistente[/color][/size]"
        self.acao_topo(em("🎧"), lambda: __import__("telas.conversa", fromlist=["x"]).abrir_conversa())
        self.b_voz = self.acao_topo("", self._alterna_voz)
        self._pinta_voz()
        self.acao_topo(em("🗑️"), lambda: confirmar("Limpar a conversa? (a memória da Hope continua)",
                                                    lambda: (db.limpar_chat(), self.atualizar()), "Limpar", True))
        self.sv, self.caixa = lista_rolavel(10, (14, 8, 14, 12))
        self.corpo.add_widget(self.sv)
        barra = BoxLayout(size_hint_y=None, height=dp(64), padding=[dp(10), dp(8)], spacing=dp(8))
        self.entrada = Campo(hint_text="Fale com a Hope...", multiline=False)
        self.entrada.bind(on_text_validate=lambda w: self.enviar())
        self.b_mic = Btn(text=em("🎤"), fundo=C["card2"], size_hint=(None, None), size=(dp(48), dp(48)), raio=24,
                         font_size=sp(20))
        self.b_mic.bind(on_release=lambda *_: self.ouvir())
        b_env = Btn(text=em("➡"), fundo=C["pri"], size_hint=(None, None), size=(dp(48), dp(48)), raio=24, font_size=sp(20))
        b_env.bind(on_release=lambda *_: self.enviar())
        barra.add_widget(self.entrada)
        barra.add_widget(self.b_mic)
        barra.add_widget(b_env)
        self.corpo.add_widget(barra)
        self.corpo.add_widget(Widget(size_hint_y=None, height=dp(66)))  # espaço da barra de navegação
        self.pensando = None

    def _pinta_voz(self):
        self.b_voz.text = em("🔊" if falar_ligado() else "🔇")

    def _alterna_voz(self):
        db.set_cfg("falar", "0" if falar_ligado() else "1")
        if not falar_ligado():
            acoes.parar_fala()
        self._pinta_voz()

    def atualizar(self):
        self.caixa.clear_widgets()
        hist = db.historico(60)
        if not hist:
            self.caixa.add_widget(espaco(20))
            o = Orbe(80)
            o.pos_hint = {"center_x": 0.5}
            self.caixa.add_widget(o)
            nome = db.cfg("nome_usuario", "")
            self.caixa.add_widget(texto(f"Oi{', ' + nome if nome else ''}! Eu sou a Hope.", 20, negrito=True, alinh="center"))
            self.caixa.add_widget(texto("Organizo suas tarefas, dinheiro, hábitos e saúde, mexo no celular "
                                        "e vou aprendendo com você. Experimente:", 14, "sub", alinh="center"))
            for s in SUGESTOES:
                self.caixa.add_widget(btn(s, lambda s=s: self.enviar(s), "card", alt=40, tam=14))
        for m in hist:
            self.caixa.add_widget(bolha(m["conteudo"], m["papel"] == "user"))
        Clock.schedule_once(lambda dt: setattr(self.sv, "scroll_y", 0), 0.05)

    def enviar(self, txt=None):
        txt = (txt or self.entrada.text).strip()
        if not txt or self.pensando:
            return
        self.entrada.text = ""
        if not db.historico(1):
            self.caixa.clear_widgets()
        self.caixa.add_widget(bolha(txt, True))
        self.pensando = texto("[color=#9AA1AE]Hope está pensando...[/color]", 13)
        self.caixa.add_widget(self.pensando)
        self._rola()

        def acao(rot, res):
            Clock.schedule_once(lambda dt: (self.caixa.add_widget(chip_acao(rot, res),
                                                                  index=self.caixa.children.index(self.pensando) + 1)
                                            if self.pensando in self.caixa.children else None,
                                            self._rola()))

        def fim(resp, erro):
            Clock.schedule_once(lambda dt: self._resposta(resp, erro))
        ia.conversar(txt, fim, acao)

    def _resposta(self, resp, erro):
        if self.pensando:
            self.caixa.remove_widget(self.pensando)
            self.pensando = None
        if erro:
            self.caixa.add_widget(texto(f"[color=#FF5D6C]{erro}[/color]", 13))
        else:
            self.caixa.add_widget(bolha(resp, False))
            if falar_ligado():
                acoes.falar(resp)
        self._rola()
        self.app.atualizar_telas()

    def _rola(self):
        Clock.schedule_once(lambda dt: setattr(self.sv, "scroll_y", 0), 0.1)

    def ouvir(self):
        def ouviu(t):
            if t is None:
                if not acoes.ANDROID:
                    from ui import aviso
                    aviso("No PC, digite. O microfone funciona no celular.")
                return
            self.enviar(t)
        acoes.ouvir(ouviu)


class AssistenteRapido(ModalView):
    """Pop-up estilo assistente do Google. Vai ser aberto pelo "Ei Hope" na fase 2."""

    def __init__(self, ouvir_ja=False, **kw):
        super().__init__(size_hint=(1, None), pos_hint={"y": 0}, background="", background_color=[0, 0, 0, 0],
                         overlay_color=[0, 0, 0, 0.45], **kw)
        self.card = Card(cor=C["card"], raio=26, padding=[dp(18), dp(18), dp(18), dp(24)], spacing=dp(12))
        self.card.bind(height=lambda *_: setattr(self, "height", self.card.height))
        topo = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(12))
        self.orbe = Orbe(48)
        self.orbe.pos_hint = {"center_y": 0.5}
        topo.add_widget(self.orbe)
        self.status = texto("Oi! Em que posso ajudar?", 18, negrito=True)
        topo.add_widget(self.status)
        self.card.add_widget(topo)
        self.resp = texto("", 15)
        self.card.add_widget(self.resp)
        self.acoes_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        self.acoes_box.bind(minimum_height=self.acoes_box.setter("height"))
        self.card.add_widget(self.acoes_box)
        barra = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        self.entrada = Campo(hint_text="Digite ou toque no microfone", multiline=False)
        self.entrada.bind(on_text_validate=lambda w: self.enviar())
        mic = Btn(text=em("🎤"), fundo=C["pri"], size_hint=(None, None), size=(dp(48), dp(48)), raio=24, font_size=sp(20))
        mic.bind(on_release=lambda *_: self.ouvir())
        barra.add_widget(self.entrada)
        barra.add_widget(mic)
        self.card.add_widget(barra)
        self.card.add_widget(btn(em("🎧") + "  Conversar por voz (mãos livres)", self._conversar, "card2", alt=40, tam=13))
        self.add_widget(self.card)
        self.bind(on_open=lambda *_: Clock.schedule_once(
            lambda dt: self.ouvir() if (ouvir_ja and acoes.ANDROID) else setattr(self.entrada, "focus", True), 0.15))
        self.bind(on_dismiss=lambda *_: acoes.parar_fala())

    def _conversar(self):
        self.dismiss()
        from telas.conversa import abrir_conversa
        Clock.schedule_once(lambda dt: abrir_conversa(), 0.2)

    def ouvir(self):
        self.status.text = "Ouvindo..."
        self.orbe.pulsar(True)

        def ouviu(t):
            self.orbe.pulsar(False)
            if not t:
                self.status.text = "Não ouvi. Pode digitar também." if acoes.ANDROID else "No PC, digite aqui."
                self.entrada.focus = True
                return
            self.enviar(t)
        acoes.ouvir(ouviu, lambda p: setattr(self.status, "text", p or "Ouvindo..."))

    def enviar(self, txt=None):
        txt = (txt or self.entrada.text).strip()
        if not txt:
            return
        self.entrada.text = ""
        self.status.text = txt
        self.resp.text = "[color=#9AA1AE]Pensando...[/color]"
        self.acoes_box.clear_widgets()
        self.orbe.pulsar(True)

        def acao(rot, res):
            Clock.schedule_once(lambda dt: self.acoes_box.add_widget(chip_acao(rot, res)))

        def fim(r, e):
            def ui(dt):
                self.orbe.pulsar(False)
                self.resp.text = f"[color=#FF5D6C]{e}[/color]" if e else r
                if r and falar_ligado():
                    acoes.falar(r)
                from kivy.app import App
                App.get_running_app().atualizar_telas()
            Clock.schedule_once(ui)
        ia.conversar(txt, fim, acao)


_aberto = None


def chamar_hope(origem=""):
    """O que o "Ei Hope", o botão de assistente, o Ctrl+Espaço e a barra do início abrem."""
    if db.cfg("ei_hope_modo", "conversa") == "conversa":
        from telas.conversa import abrir_conversa
        abrir_conversa(origem)
    else:
        abrir_rapido(True, origem)


def abrir_rapido(ouvir_ja=False, origem=""):
    """origem: "" (dentro do app), "ei_hope" ou "assistente" (veio de fora do app)."""
    global _aberto
    if _aberto is not None:  # já está aberto: só volta a ouvir
        if ouvir_ja and acoes.ANDROID:
            _aberto.ouvir()
        return
    a = AssistenteRapido(ouvir_ja=ouvir_ja)

    def fechou(*_):
        global _aberto
        _aberto = None
        acoes.ei_hope_retomar()
        if origem in ("ei_hope", "assistente"):
            acoes.para_tras()  # volta para o app que você estava usando
    a.bind(on_dismiss=fechou)
    _aberto = a
    a.open()


__all__ = ["TelaHope", "abrir_rapido", "Orbe", "Window"]
