"""Cérebro da Hope em segundo plano (serviço Android em Python).

O pop-up nativo (HopeOverlay.java) funciona por cima de qualquer app, mesmo com a Hope fechada.
Ele manda o que você falou para cá e recebe a resposta: este serviço usa exatamente a mesma IA,
memória, ferramentas e banco de dados do app (ia.py / db.py).

Protocolo: uma linha JSON por pedido, uma linha JSON de resposta, por socket TCP local.
  pedido:   {"token": "...", "tipo": "ping" | "conversar", "texto": "...", "voz": true}
  resposta: {"ok": true, "resposta": "...", "erro": "", "acoes": [{"rotulo", "ok", "detalhe"}]}

Segurança: só escuta em 127.0.0.1 (o próprio celular) e exige uma senha aleatória gerada a cada
início, gravada em files/cerebro.json, que só a Hope consegue ler. Desliga sozinho após 10 min sem uso.
"""
import json
import os
import secrets
import socketserver
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from jnius import autoclass  # noqa: E402

import db  # noqa: E402

PythonService = autoclass("org.kivy.android.PythonService")
OCIOSO_MAX = 1800  # segundos sem pedido até desligar (30 min)
TOKEN = secrets.token_hex(16)
ultimo_uso = time.time()


def pasta_dados():
    return PythonService.mService.getFilesDir().getAbsolutePath()


def conversar(texto, voz=True, bloqueado=False, ao_frase=None):
    import ia
    acoes = []
    pronto = threading.Event()
    saida = {}

    def ao_acao(rotulo, res):
        ok = res.get("ok", True) if isinstance(res, dict) else True
        detalhe = (res.get("feito") or res.get("erro") or "") if isinstance(res, dict) else ""
        acoes.append({"rotulo": rotulo, "ok": bool(ok), "detalhe": str(detalhe)})

    def ao_terminar(resp, erro):
        saida["resposta"], saida["erro"] = resp, erro
        pronto.set()

    ia._ultimo_pedido["precisa_desbloquear"] = False
    ia._ultimo_pedido["falou_em_fluxo"] = False
    ia.conversar(texto, ao_terminar, ao_acao, salvar=True, voz=voz, bloqueado=bloqueado, ao_frase=ao_frase)
    if not pronto.wait(320):
        return {"ok": False, "resposta": "", "erro": "A IA demorou demais para responder.", "acoes": acoes}
    return {"ok": not saida.get("erro"), "resposta": saida.get("resposta") or "", "erro": saida.get("erro") or "",
            "acoes": acoes, "precisa_desbloquear": bool(ia._ultimo_pedido.get("precisa_desbloquear")),
            "falou_em_fluxo": bool(ia._ultimo_pedido.get("falou_em_fluxo"))}


class Atendente(socketserver.StreamRequestHandler):
    def handle(self):
        global ultimo_uso
        try:
            linha = self.rfile.readline(200_000).decode("utf-8")
            pedido = json.loads(linha or "{}")
        except Exception:
            return self._enviar({"ok": False, "erro": "pedido inválido"})
        if not secrets.compare_digest(str(pedido.get("token", "")), TOKEN):
            return self._enviar({"ok": False, "erro": "proibido"})
        ultimo_uso = time.time()
        tipo = pedido.get("tipo")
        if tipo == "ping":
            return self._enviar({"ok": True})
        if tipo == "progresso":
            try:
                import ia
                return self._enviar({"ok": True, "passo": ia.progresso.get("passo", "")})
            except Exception:
                return self._enviar({"ok": True, "passo": ""})
        if tipo == "conversar":
            texto = (pedido.get("texto") or "").strip()
            if not texto:
                return self._enviar({"ok": False, "erro": "texto vazio"})
            try:
                ao_frase = None
                if pedido.get("fluxo"):
                    trava = threading.Lock()

                    def ao_frase(f):
                        # cada frase vai para o pop-up assim que fica pronta (ele já começa a falar)
                        with trava:
                            self._enviar({"trecho": f})
                res = conversar(texto, bool(pedido.get("voz", True)), bool(pedido.get("bloqueado", False)),
                                ao_frase)
                res["fim"] = True
            except Exception as e:
                try:
                    import erros
                    erros.registrar("cérebro", e)
                except Exception:
                    pass
                res = {"ok": False, "resposta": "", "erro": f"Erro no cérebro: {e}", "acoes": []}
            ultimo_uso = time.time()
            return self._enviar(res)
        self._enviar({"ok": False, "erro": "tipo desconhecido"})

    def _enviar(self, dados):
        self.wfile.write((json.dumps(dados, ensure_ascii=False) + "\n").encode("utf-8"))


class Servidor(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    pasta = pasta_dados()
    db.abrir(pasta)
    try:
        import erros
        erros.instalar("cérebro")
    except Exception:
        pass
    # carrega tudo AQUI, antes de abrir threads: se o servidor ou os lembretes importassem acoes/ia ao
    # mesmo tempo, uma das threads recebia o módulo pela metade ("acoes has no attribute tela_ler")
    try:
        import acoes  # noqa: F401
        import ia  # noqa: F401
        import aprender  # noqa: F401
        import comandos  # noqa: F401
        import exemplos  # noqa: F401
        import humor  # noqa: F401
        import dinheiro  # noqa: F401
    except Exception as e:
        print(f"[cerebro] aviso ao carregar a IA: {e}")
    import lembretes
    lembretes.iniciar(pasta)
    try:
        import lugares
        lugares.iniciar(pasta)
    except Exception as e:
        print(f"[cerebro] aviso nos lugares: {e}")
    try:
        import aprender
        threading.Thread(target=aprender.atualizar_padroes, daemon=True).start()
    except Exception as e:
        print(f"[cerebro] aviso nos padrões: {e}")
    # escolhe o modelo forte (tarefas em apps) que está respondendo mais rápido hoje
    try:
        import ia
        if db.cfg("modelo_agente", "auto") in ("auto", "") and ia.chave():
            ia.escolher_agente()
    except Exception as e:
        print(f"[cerebro] aviso ao escolher o modelo de tarefas: {e}")
    srv = Servidor(("127.0.0.1", 0), Atendente)
    porta = srv.server_address[1]
    arq = os.path.join(pasta, "cerebro.json")
    with open(arq + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"porta": porta, "token": TOKEN, "pid": os.getpid()}, f)
    os.replace(arq + ".tmp", arq)
    print(f"[cerebro] pronto na porta {porta}")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    while time.time() - ultimo_uso < OCIOSO_MAX:
        time.sleep(5)
    print("[cerebro] sem uso, desligando")
    srv.shutdown()
    try:
        os.remove(arq)
    except OSError:
        pass
    try:
        PythonService.mService.setAutoRestartService(False)
        PythonService.mService.stopSelf()
    except Exception:
        pass


if __name__ == "__main__":
    main()
