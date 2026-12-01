"""Trava para abrir a Hope: pede a digital, o rosto ou o PIN do próprio celular (tela do Android).

Ela guarda finanças, memória e conversas; se alguém pegar o celular desbloqueado, não abre a Hope.
Depois de destravar, fica liberada por 5 minutos fora do app. Ligue em Ajustes > Seus dados.
"""
import time

import db

PEDIDO = 4741
LIBERADO_POR = 300  # segundos


def ativa():
    return db.cfg("trava_app", "0") == "1"


def marcar_saida():
    if ativa():
        db.set_cfg("trava_saiu_em", str(int(time.time())))


def precisa():
    if not ativa():
        return False
    ultimo = int(db.cfg("trava_ok_em", "0") or 0)
    saiu = int(db.cfg("trava_saiu_em", "0") or 0)
    return time.time() - max(ultimo, saiu) > LIBERADO_POR or ultimo == 0


def checar(app):
    """Se precisar, cobre a tela e pede a trava do Android. Não faz nada no PC."""
    import acoes
    if not acoes.ANDROID or not precisa():
        return
    from kivy.metrics import dp
    from kivy.uix.modalview import ModalView
    from ui import C, btn, texto
    from kivy.uix.boxlayout import BoxLayout
    capa = ModalView(size_hint=(1, 1), auto_dismiss=False, background="", background_color=C["fundo"])
    caixa = BoxLayout(orientation="vertical", padding=dp(40), spacing=dp(16))
    caixa.add_widget(texto("🔒", 48, alinh="center"))
    caixa.add_widget(texto("A Hope está travada", 20, negrito=True, alinh="center"))
    caixa.add_widget(btn("Destravar", lambda: _pedir(capa), "pri"))
    capa.add_widget(caixa)
    capa.open()
    _pedir(capa)


def _pedir(capa):
    from android import activity  # type: ignore
    from jnius import autoclass
    import acoes
    km = acoes._ctx().getSystemService(autoclass("android.content.Context").KEYGUARD_SERVICE)
    intent = km.createConfirmDeviceCredentialIntent("Hope", "Confirme que é você para abrir a Hope")
    if intent is None:  # celular sem bloqueio de tela: não tem como travar
        capa.dismiss()
        return

    def resultado(req, res, dados):
        if req != PEDIDO:
            return
        activity.unbind(on_activity_result=resultado)
        if res == -1:
            db.set_cfg("trava_ok_em", str(int(time.time())))
            from kivy.clock import Clock
            Clock.schedule_once(lambda dt: capa.dismiss())

    activity.bind(on_activity_result=resultado)
    acoes._ctx().startActivityForResult(intent, PEDIDO)
