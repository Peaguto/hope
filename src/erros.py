"""Registro de erros dentro do app (para achar problemas sem precisar do cabo USB).

Guarda onde foi, o tipo do erro e as últimas linhas do caminho no código. Não guarda o que você falou nem seus
dados: só a mensagem técnica do erro (cortada). Aparece em Ajustes > Seus dados > Erros recentes.
"""
import sys
import threading
import traceback

import db


def _tabela():
    db._x("CREATE TABLE IF NOT EXISTS erros (id INTEGER PRIMARY KEY, quando TEXT, onde TEXT, erro TEXT, rastro TEXT)")


def registrar(onde, exc=None, rastro=None):
    try:
        _tabela()
        if exc is not None and rastro is None:
            rastro = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)[-4:])
        msg = f"{type(exc).__name__}: {str(exc)[:200]}" if exc is not None else ""
        db._x("INSERT INTO erros (quando,onde,erro,rastro) VALUES (?,?,?,?)",
              (db.agora(), onde[:60], msg, (rastro or "")[-1500:]))
        db._x("DELETE FROM erros WHERE id NOT IN (SELECT id FROM erros ORDER BY id DESC LIMIT 100)")
        print(f"[erros] {onde}: {msg}")
    except Exception:
        pass


def recentes(n=15):
    try:
        _tabela()
        return db._q("SELECT * FROM erros ORDER BY id DESC LIMIT ?", (n,))
    except Exception:
        return []


def limpar():
    _tabela()
    db._x("DELETE FROM erros")


def instalar(onde):
    """Pega qualquer erro não tratado (linha principal e threads) e registra."""
    anterior = sys.excepthook

    def gancho(tipo, valor, tb):
        registrar(onde, valor, "".join(traceback.format_exception(tipo, valor, tb)[-4:]))
        anterior(tipo, valor, tb)

    sys.excepthook = gancho

    def gancho_thread(args):
        registrar(f"{onde} (thread)", args.exc_value,
                  "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)[-4:]))

    threading.excepthook = gancho_thread
