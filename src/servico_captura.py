"""Serviço Android acordado pelo HopeNotificationListener.java a cada aviso de banco/Carteira.

Lê a fila de notificações, registra os gastos/Pix (captura.py) e mostra "Hope anotou: ...".
Roda sem o app aberto e termina sozinho. Não importa o Kivy.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from jnius import autoclass  # noqa: E402

import captura  # noqa: E402
import db  # noqa: E402

PythonService = autoclass("org.kivy.android.PythonService")
Avisos = autoclass("br.pessoal.hope.Avisos")
HopeLembretes = autoclass("br.pessoal.hope.HopeLembretes")


def pasta_dados():
    ctx = PythonService.mService
    return ctx.getFilesDir().getAbsolutePath()


def main():
    servico = PythonService.mService
    pasta = pasta_dados()
    db.abrir(pasta)

    def avisar(r):
        if r.get("status") == "duplicado":
            print("[captura] mesma compra avisada por outro app: não anotei de novo")
            return
        if db.cfg("captura_avisar", "1") == "1":
            titulo, texto = captura.frase_aviso(r)
            Avisos.notificar(servico, titulo, texto)
        # alertas de dinheiro (orçamento, gasto fora do padrão)
        try:
            import dinheiro
            if r.get("status") == "registrado":
                for a in dinheiro.alertas_apos(r["tipo"], r["valor"], r["categoria"], r.get("descricao", "")):
                    Avisos.notificar(servico, "Hope: de olho no dinheiro", a)
                    HopeLembretes.falarSozinha(servico, a, "Tenho um alerta de gastos para você.")
        except Exception as e:
            print(f"[captura] alerta: {e}")
        if db.cfg("captura_falar", "1") == "1":
            try:
                completa, discreta = captura.frase_falada(r)
                HopeLembretes.falarSozinha(servico, completa, discreta)
            except Exception as e:
                print(f"[captura] não deu para falar: {e}")

    # avisos que chegarem enquanto processa entram na próxima volta
    for _ in range(5):
        if not captura.processar_fila(pasta, avisar):
            break
    try:
        servico.setAutoRestartService(False)
        servico.stopSelf()
    except Exception:
        pass


if __name__ == "__main__":
    main()
