"""Hope: gestão pessoal completa com uma assistente de IA (NVIDIA).

Roda numa janela do Windows (tamanho de celular) para testar e vira APK com o Buildozer.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# No Windows o OpenGL do driver pode ser antigo (ex.: "GDI Generic" 1.1) e o Kivy não abre.
# O ANGLE desenha via DirectX e funciona em qualquer PC. Dá para trocar com KIVY_GL_BACKEND.
if sys.platform.startswith("win"):
    os.environ.setdefault("KIVY_GL_BACKEND", "angle_sdl2")

from kivy.config import Config  # noqa: E402
from kivy.utils import platform  # noqa: E402

if platform not in ("android", "ios"):
    # janela com proporção de celular que cabe na tela (desconta barra de tarefas e título)
    altura_tela = 900
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
            altura_tela = ctypes.windll.user32.GetSystemMetrics(1)
        except Exception:
            pass
    alt = min(860, altura_tela - 100)
    Config.set("graphics", "width", "412" if alt >= 860 else "400")
    Config.set("graphics", "height", str(alt))
    Config.set("graphics", "position", "custom")
    Config.set("graphics", "top", "30")
    Config.set("graphics", "left", "120")
    Config.set("input", "mouse", "mouse,multitouch_on_demand")
Config.set("kivy", "exit_on_escape", "0")

from kivy.app import App  # noqa: E402
from kivy.core.text import LabelBase  # noqa: E402
from kivy.core.window import Window  # noqa: E402
from kivy.metrics import dp, sp  # noqa: E402
from kivy.uix.boxlayout import BoxLayout  # noqa: E402
from kivy.uix.floatlayout import FloatLayout  # noqa: E402
from kivy.uix.modalview import ModalView  # noqa: E402
from kivy.uix.screenmanager import FadeTransition, ScreenManager  # noqa: E402

AQUI = os.path.dirname(os.path.abspath(__file__))
LabelBase.register("Emoji", os.path.join(AQUI, "assets", "NotoEmoji.ttf"))

import acoes  # noqa: E402
import db  # noqa: E402
from ui import C, Btn, em  # noqa: E402

NAV = [("inicio", "🏠", "Início"), ("tarefas", "✅", "Tarefas"), ("financas", "💰", "Finanças"),
       ("habitos", "🔥", "Hábitos"), ("vida", "📝", "Vida"), ("hope", "✨", "Hope")]


class Navegacao(BoxLayout):
    def __init__(self, ao_ir, **kw):
        super().__init__(size_hint_y=None, height=dp(66), padding=[dp(6), dp(6)], spacing=dp(2), **kw)
        from kivy.graphics import Color, Rectangle
        with self.canvas.before:
            Color(*C["card"])
            self._r = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=lambda *_: setattr(self._r, "pos", self.pos), size=lambda *_: setattr(self._r, "size", self.size))
        self.bts = {}
        for nome, e, rot in NAV:
            b = Btn(fundo=[0, 0, 0, 0], height=dp(54), raio=14, halign="center", font_size=sp(11), bold=False)
            b.bind(on_release=lambda _b, n=nome: ao_ir(n))
            self.bts[nome] = (b, e, rot)
            self.add_widget(b)

    def marcar(self, atual):
        for nome, (b, e, rot) in self.bts.items():
            ativo = nome == atual
            cor = "#A79BFF" if ativo else "#626A79"
            b.text = f"[size=20sp][color={cor}]{em(e)}[/color][/size]\n[color={cor}]{rot}[/color]"
            b.fundo = C["card2"] if ativo else [0, 0, 0, 0]


class HopeApp(App):
    title = "Hope"

    def build(self):
        Window.clearcolor = C["fundo"]
        Window.softinput_mode = "below_target"
        self.pasta = acoes.pasta_dados(self)
        db.abrir(self.pasta)
        import erros
        erros.instalar("app")
        import lembretes
        lembretes.iniciar(self.pasta)  # reagenda os lembretes a cada mudança na agenda
        import lugares
        lugares.iniciar(self.pasta)
        import backup
        backup.automatico()
        # escuta offline (Whisper) é opcional: só baixa se você ligar em Ajustes
        try:
            if acoes.escuta_cfg()["ligado"] and acoes.escuta_estado()[0] == "ausente" and acoes.wifi():
                acoes.escuta_baixar()
        except Exception as e:
            print(f"[main] escuta: {e}")
        import threading
        import aprender
        threading.Thread(target=aprender.atualizar_padroes, daemon=True).start()
        from telas.ajustes import TelaAjustes
        from telas.financas import TelaFinancas
        from telas.habitos import TelaHabitos
        from telas.hope import TelaHope
        from telas.inicio import TelaInicio
        from telas.tarefas import TelaTarefas
        from telas.vida import TelaVida

        self.sm = ScreenManager(transition=FadeTransition(duration=0.12))
        for nome, cls in [("inicio", TelaInicio), ("tarefas", TelaTarefas), ("financas", TelaFinancas),
                          ("habitos", TelaHabitos), ("vida", TelaVida), ("hope", TelaHope), ("ajustes", TelaAjustes)]:
            self.sm.add_widget(cls(name=nome))
        raiz = FloatLayout()
        col = BoxLayout(orientation="vertical")
        col.add_widget(self.sm)
        self.nav = Navegacao(self.ir)
        col.add_widget(self.nav)
        raiz.add_widget(col)
        self.nav.marcar("inicio")
        Window.bind(on_keyboard=self._tecla)
        return raiz

    def on_start(self):
        acoes.pedir_permissoes()
        import voz
        voz.iniciar()  # prepara a voz cedo (no Android o TTS demora um pouco para ficar pronto)
        voz.sincronizar_nativo()  # o pop-up nativo usa a mesma voz
        if voz.eh_neural():
            voz.neural_preparar(so_wifi=True)  # carrega a voz neural; baixa só no Wi-Fi
        self.sincronizar_captura()
        if acoes.ANDROID:
            from android import activity  # type: ignore
            from jnius import autoclass
            activity.bind(on_new_intent=self._intent)
            self._intent(autoclass("org.kivy.android.PythonActivity").mActivity.getIntent())
            # religa o "Ei Hope" se estava ligado (o Android 14 só deixa com o app aberto)
            if db.cfg("ei_hope", "0") == "1" and acoes.ei_hope_estado()[0] in ("desligado", "erro"):
                acoes.ei_hope_ligar(db.cfg("picovoice_key"), db.cfg("ei_hope_frase", "ei hope"),
                                    float(db.cfg("ei_hope_sens", "0.6") or 0.6))
        from kivy.clock import Clock
        Clock.schedule_interval(lambda dt: self.sincronizar_captura(), 15)
        import trava
        Clock.schedule_once(lambda dt: trava.checar(self), 0.5)

    def on_resume(self):
        self.sincronizar_captura()
        import trava
        trava.checar(self)

    def _intent(self, intent):
        """Chamado quando o "Ei Hope", o botão de assistente ou a notificação abrem a Hope."""
        try:
            if intent is None or not intent.getBooleanExtra("hope_ouvir", False):
                return
            origem = intent.getStringExtra("hope_origem") or ""
            intent.removeExtra("hope_ouvir")  # não reabrir ao girar a tela
            from kivy.clock import Clock
            from telas.hope import chamar_hope
            Clock.schedule_once(lambda dt: chamar_hope(origem), 0.2)
        except Exception:
            pass

    def sincronizar_captura(self):
        """Avisos de cartão/Pix que o leitor nativo guardou enquanto o app estava fechado."""
        import captura
        try:
            captura.escrever_pacotes(self.pasta)
            feitas = captura.processar_fila(self.pasta)
        except Exception:
            return
        if feitas:
            from ui import aviso
            reg = [f for f in feitas if f["status"] == "registrado"]
            aviso(f"Hope anotou {len(reg)} lançamento(s) das notificações" if reg
                  else f"{len(feitas)} lançamento(s) esperando confirmação em Finanças", 3)
            self.atualizar_telas()

    def ir(self, nome):
        if self.sm.current == nome:
            self.sm.current_screen.atualizar()
        self.sm.current = nome
        self.nav.marcar(nome if nome != "ajustes" else "")

    def atualizar_telas(self):
        """Depois que a Hope mexe nos dados, a tela visível se atualiza."""
        tela = self.sm.current_screen
        if tela.name != "hope":
            tela.atualizar()

    def _tecla(self, win, tecla, scancode, codepoint, mods):
        # Ctrl+Espaço no PC = "Ei Hope"
        if tecla == 32 and "ctrl" in mods:
            from telas.hope import chamar_hope
            chamar_hope()
            return True
        # voltar do Android / Esc: fecha janela aberta ou volta ao início
        if tecla == 27:
            abertas = [w for w in Window.children if isinstance(w, ModalView)]
            if abertas:
                fechar = getattr(abertas[0], "fechar", None)
                (fechar or abertas[0].dismiss)()
                return True
            if self.sm.current != "inicio":
                self.ir("inicio")
                return True
            return False  # no início, deixa o Android fechar o app
        return False

    def on_pause(self):
        import trava
        trava.marcar_saida()
        return True


if __name__ == "__main__":
    HopeApp().run()
