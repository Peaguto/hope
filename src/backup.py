"""Backup automático e criptografado (HopeBackup.java faz a criptografia).

Você escolhe uma vez onde salvar (ex.: uma pasta do Google Drive, pelo seletor do Android) e uma senha.
A Hope refaz o backup sozinha a cada 7 dias. Para restaurar, escolha o arquivo e digite a senha.
"""
import os
import tempfile
import threading
import time

import db

PEDIDO_DESTINO = 4721
PEDIDO_ABRIR = 4722
SEMANA = 7 * 24 * 3600 * 1000


def _B():
    import acoes
    return acoes._classe("HopeBackup")


def _ctx():
    import acoes
    return acoes._ctx()


def android():
    import acoes
    return acoes.ANDROID


def _documento(acao, pedido, ao_fim, titulo="", tipo="application/octet-stream"):
    """Abre o seletor de arquivos do Android e chama ao_fim(uri) (ou ao_fim(None))."""
    from android import activity  # type: ignore
    from jnius import autoclass
    Intent = autoclass("android.content.Intent")

    def resultado(req, res, dados):
        if req != pedido:
            return
        activity.unbind(on_activity_result=resultado)
        if res != -1 or dados is None or dados.getData() is None:
            ao_fim(None)
        else:
            ao_fim(dados.getData().toString())

    activity.bind(on_activity_result=resultado)
    i = Intent(acao)
    i.addCategory(Intent.CATEGORY_OPENABLE)
    i.setType(tipo)
    if titulo:
        i.putExtra(Intent.EXTRA_TITLE, titulo)
    _ctx().startActivityForResult(i, pedido)


def estado():
    """{destino: bool, senha: bool, ultimo: 'dd/mm hh:mm' ou ''}"""
    if not android():
        return {"destino": False, "senha": False, "ultimo": ""}
    B = _B()
    ult = int(B.ultimo(_ctx()))
    return {"destino": bool(str(B.destino(_ctx()) or "")), "senha": bool(B.temSenha(_ctx())),
            "ultimo": time.strftime("%d/%m %H:%M", time.localtime(ult / 1000)) if ult else ""}


def definir_senha(senha):
    return android() and bool(_B().definirSenha(_ctx(), senha))


def escolher_destino(ao_fim):
    """ao_fim(ok: bool)."""
    if not android():
        ao_fim(False)
        return

    def fim(uri):
        ao_fim(bool(uri) and bool(_B().definirDestino(_ctx(), uri)))
    from jnius import autoclass
    _documento(autoclass("android.content.Intent").ACTION_CREATE_DOCUMENT, PEDIDO_DESTINO, fim,
               "hope_backup.hopebk")


def fazer_agora():
    """Faz o backup. Devolve '' se deu certo ou a mensagem de erro."""
    if not android():
        return "o backup criptografado é feito no celular"
    fd, tmp = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        db.exportar(tmp)
        return str(_B().salvar(_ctx(), tmp) or "")
    except Exception as e:
        return str(e)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def automatico():
    """Refaz o backup se já passou uma semana (chamado ao abrir o app e quando o cérebro liga)."""
    def rodar():
        try:
            if not android():
                return
            B = _B()
            if not str(B.destino(_ctx()) or "") or not B.temSenha(_ctx()):
                return
            if time.time() * 1000 - int(B.ultimo(_ctx())) < SEMANA:
                return
            erro = fazer_agora()
            print(f"[backup] automático: {'ok' if not erro else erro}")
        except Exception as e:
            print(f"[backup] automático falhou: {e}")
    threading.Thread(target=rodar, daemon=True).start()


def escolher_arquivo(ao_fim):
    if not android():
        ao_fim(None)
        return
    from jnius import autoclass
    _documento(autoclass("android.content.Intent").ACTION_OPEN_DOCUMENT, PEDIDO_ABRIR, ao_fim)


def restaurar(uri, senha):
    """Decifra e importa. Devolve '' se deu certo ou a mensagem de erro."""
    fd, tmp = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        erro = str(_B().abrir(_ctx(), uri, senha, tmp) or "")
        if erro:
            return erro
        db.importar(tmp)
        return ""
    except Exception as e:
        return str(e)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
