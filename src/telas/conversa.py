"""Modo conversa contínua: a Hope escuta, responde falando e volta a escutar sozinha.

Toque na bolinha: interrompe a Hope (se ela estiver falando) ou liga/desliga o microfone.
Diga "tchau", "pode parar" ou "encerrar" para terminar. No PC a conversa é digitada e a Hope
responde em voz (o PC não tem o reconhecimento de voz do Android).
"""
import re

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, Rectangle
from kivy.metrics import dp, sp
from kivy.properties import ColorProperty, NumericProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.modalview import ModalView
from kivy.uix.widget import Widget

import acoes
import db
import ia
import voz
from telas.hope import chip_acao
from ui import C, Btn, Campo, btn, em, texto

FIM = re.compile(r"^\s*(tchau|até mais|ate mais|pode parar|encerrar|encerra|para(r)? a conversa|"
                 r"obrigad[oa],? (é|e) só isso|era só isso|só isso,? obrigad[oa]|desligar)\b", re.I)
CORES = {"ouvindo": C["verde"], "pensando": C["amarelo"], "falando": C["pri"], "parado": C["fraco"]}
STATUS = {"ouvindo": "Pode falar, tô ouvindo", "pensando": "Pensando...", "falando": "Toque para interromper",
          "parado": "Toque na bolinha para falar"}


class OrbeVoz(ButtonBehavior, Widget):
    escala = NumericProperty(1.0)
    nivel = NumericProperty(0.0)
    cor = ColorProperty(C["pri"])

    def __init__(self, **kw):
        super().__init__(size_hint=(None, None), size=(dp(190), dp(190)), **kw)
        self.bind(pos=self._d, size=self._d, escala=self._d, nivel=self._d, cor=self._d)
        self._anim = None

    def _d(self, *_):
        self.canvas.clear()
        cx, cy = self.center
        r = self.width / 2 * 0.62
        extra = min(1.0, max(0.0, self.nivel)) * 0.35
        with self.canvas:
            for k, a in ((1.55 + extra, 0.10), (1.3 + extra * 0.7, 0.18), (1.12, 0.3)):
                Color(*self.cor[:3], a)
                rr = r * k * self.escala
                Ellipse(pos=(cx - rr, cy - rr), size=(2 * rr, 2 * rr))
            Color(*self.cor)
            Ellipse(pos=(cx - r, cy - r), size=(2 * r, 2 * r))
            Color(1, 1, 1, 0.25)
            Ellipse(pos=(cx - r * 0.45, cy + r * 0.05), size=(r * 0.5, r * 0.5))

    def pulsar(self, sim, rapido=False):
        if self._anim:
            self._anim.cancel(self)
            self._anim = None
        if sim:
            d = 0.35 if rapido else 0.8
            self._anim = Animation(escala=1.12, d=d, t="in_out_sine") + Animation(escala=0.95, d=d, t="in_out_sine")
            self._anim.repeat = True
            self._anim.start(self)
        else:
            Animation(escala=1.0, d=0.2).start(self)


class ModoConversa(ModalView):
    def __init__(self, origem="", **kw):
        super().__init__(size_hint=(1, 1), background="", background_color=C["fundo"][:3] + [0.98],
                         overlay_color=[0, 0, 0, 0], auto_dismiss=False, **kw)
        self.origem = origem
        self.estado = "parado"
        self.parcial = ""
        self.silencios = 0
        self.ativo = True
        self.pc = not acoes.ANDROID

        raiz = BoxLayout(orientation="vertical", padding=[dp(20), dp(20), dp(20), dp(24)], spacing=dp(10))
        with raiz.canvas.before:  # fundo opaco (o ModalView sem imagem não pinta a cor)
            Color(*C["fundo"])
            self._fundo = Rectangle(pos=raiz.pos, size=raiz.size)
        raiz.bind(pos=lambda w, v: setattr(self._fundo, "pos", v), size=lambda w, v: setattr(self._fundo, "size", v))
        topo = BoxLayout(size_hint_y=None, height=dp(44))
        topo.add_widget(texto("Conversa com a Hope", 17, negrito=True))
        topo.add_widget(btn(em("✖"), self.fechar, [0, 0, 0, 0], larg=44, tam=20))
        raiz.add_widget(topo)

        self.eu = texto("", 16, "sub", alinh="center")
        raiz.add_widget(Widget(size_hint_y=0.15))
        raiz.add_widget(self.eu)

        caixa_orbe = BoxLayout(size_hint_y=None, height=dp(230))
        caixa_orbe.add_widget(Widget())
        self.orbe = OrbeVoz()
        self.orbe.pos_hint = {"center_y": 0.5}
        self.orbe.bind(on_release=lambda *_: self.tocou())
        caixa_orbe.add_widget(self.orbe)
        caixa_orbe.add_widget(Widget())
        raiz.add_widget(caixa_orbe)

        self.status = texto("", 14, "sub", alinh="center")
        raiz.add_widget(self.status)
        self.hope = texto("", 18, alinh="center")
        raiz.add_widget(self.hope)
        self.acoes_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        self.acoes_box.bind(minimum_height=self.acoes_box.setter("height"))
        raiz.add_widget(self.acoes_box)
        raiz.add_widget(Widget())

        # teclado: no PC é o jeito de falar; no celular, um atalho para quando não dá para falar alto
        barra = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        self.entrada = Campo(hint_text="Digite aqui" if self.pc else "Ou digite...")
        self.entrada.bind(on_text_validate=lambda w: self._digitou())
        barra.add_widget(self.entrada)
        b = Btn(text=em("➡"), fundo=C["pri"], size_hint=(None, None), size=(dp(48), dp(48)), raio=24, font_size=sp(20))
        b.bind(on_release=lambda *_: self._digitou())
        barra.add_widget(b)
        raiz.add_widget(barra)
        self.add_widget(raiz)

        self.bind(on_open=lambda *_: self._comecar())

    # ---------------------------------------------------------- ciclo
    def _comecar(self):
        acoes.ei_hope_pausar()
        voz.ao_evento(self.evento)
        nome = db.cfg("nome_usuario", "")
        self.hope.text = f"Oi{', ' + nome if nome else ''}! Fala comigo."
        if self.pc:
            self._estado("parado")
            self.status.text = "No PC: digite e a Hope responde em voz"
            Clock.schedule_once(lambda dt: setattr(self.entrada, "focus", True), 0.2)
        else:
            self.ouvir()

    def _estado(self, e):
        self.estado = e
        self.orbe.cor = CORES[e]
        self.orbe.pulsar(e in ("pensando", "falando", "ouvindo"), rapido=e == "pensando")
        if not (self.pc and e == "parado"):
            self.status.text = STATUS[e]
        if e != "ouvindo":
            self.orbe.nivel = 0

    def ouvir(self):
        if not self.ativo:
            return
        if self.pc:
            self._estado("parado")
            self.entrada.focus = True
            return
        self.eu.text = ""
        self.parcial = ""
        self._estado("ouvindo")
        voz.ouvir()

    def _enviar_parcial(self, dt=None):
        """Plano B: o reconhecedor mostrou o texto mas não entregou o final — usa o que você viu."""
        if self.ativo and self.estado == "ouvindo" and self.parcial.strip():
            print("[conversa] final não veio; usando o parcial")
            voz.parar_ouvir()
            self.silencios = 0
            self.processar(self.parcial.strip())

    def evento(self, tipo, txt):
        if not self.ativo:
            return
        if tipo != "nivel":
            print(f"[conversa] evento={tipo} estado={self.estado} texto={txt[:60]!r}")
        if tipo == "nivel":
            try:
                self.orbe.nivel = max(0.0, (float(txt) + 2) / 12)
            except ValueError:
                pass
        elif tipo == "parcial" and self.estado == "ouvindo":
            if txt.strip():
                self.parcial = txt
            self.eu.text = txt
        elif tipo == "fim_voz" and self.estado == "ouvindo":
            # você parou de falar: se o resultado final não chegar logo, envia o parcial
            Clock.unschedule(self._enviar_parcial)
            Clock.schedule_once(self._enviar_parcial, 2.5)
        elif tipo == "final" and self.estado == "ouvindo":
            Clock.unschedule(self._enviar_parcial)
            texto_final = txt.strip() or self.parcial.strip()
            if texto_final:
                self.silencios = 0
                self.processar(texto_final)
            else:
                self._silencio()
        elif tipo == "erro" and self.estado == "ouvindo":
            Clock.unschedule(self._enviar_parcial)
            if txt in ("6", "7") and self.parcial.strip():
                self._enviar_parcial()  # "não entendi" depois de ter mostrado texto: envia o que apareceu
            elif txt in ("6", "7"):
                self._silencio()
            elif txt == "8":  # reconhecedor ocupado: tenta de novo já já
                Clock.schedule_once(lambda dt: self.ouvir(), 0.6)
            elif txt == "9":
                self._estado("parado")
                self.status.text = "A Hope precisa da permissão do microfone"
            else:
                self._estado("parado")
                self.status.text = f"Problema ao ouvir ({voz.ERROS.get(txt, txt)}). Toque para tentar de novo"
        elif tipo == "fim_fala" and self.estado == "falando" and not str(txt).startswith("parte_"):
            if getattr(self, "_encerrando", False):
                self.fechar()
            else:
                Clock.schedule_once(lambda dt: self.ouvir(), 0.25)

    def _silencio(self):
        self.silencios += 1
        if self.silencios < 2:
            Clock.schedule_once(lambda dt: self.ouvir(), 0.3)
        else:
            self.silencios = 0
            self._estado("parado")

    def tocou(self):
        if self.estado == "falando":
            voz.calar()
            self.ouvir()
        elif self.estado == "ouvindo":
            voz.parar_ouvir()
            self._estado("parado")
        elif self.estado == "parado":
            if self.pc:
                self.entrada.focus = True
            else:
                self.ouvir()

    def _digitou(self):
        t = self.entrada.text.strip()
        if not t or self.estado == "pensando":
            return
        self.entrada.text = ""
        if self.estado == "ouvindo":
            voz.parar_ouvir()
        if self.estado == "falando":
            voz.calar()
        self.processar(t)

    def processar(self, txt):
        self.eu.text = f"“{txt}”"
        self.acoes_box.clear_widgets()
        if FIM.search(txt):
            self._encerrando = True
            self.responder("Até mais! " + ("Tô aqui quando precisar." if db.cfg("nome_usuario", "") else ""))
            return
        self._estado("pensando")
        self.hope.text = ""

        def acao(rot, res):
            Clock.schedule_once(lambda dt: self.acoes_box.add_widget(chip_acao(rot, res)))

        def fim(r, e):
            Clock.schedule_once(lambda dt: self.responder(r if r else f"Ops: {e}", erro=bool(e)))
        ia.conversar(txt, fim, acao, voz=True)

    def responder(self, txt, erro=False):
        if not self.ativo:
            return
        self.hope.text = f"[color=#FF5D6C]{txt}[/color]" if erro else txt
        self._estado("falando")
        voz.falar(txt)
        from kivy.app import App
        App.get_running_app().atualizar_telas()

    def fechar(self):
        if not self.ativo:
            return
        self.ativo = False
        voz.ao_evento(None)
        voz.calar()
        voz.parar_ouvir()
        acoes.ei_hope_retomar()
        self.dismiss()
        if self.origem in ("ei_hope", "assistente"):
            acoes.para_tras()


def abrir_conversa(origem=""):
    ModoConversa(origem=origem).open()
