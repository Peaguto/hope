"""Ações no aparelho: despertador, timer, abrir apps, ligar, mensagem, lanterna, voz.

No Android usa as APIs do sistema via pyjnius. No PC cada ação é simulada (devolve o que
faria), para dar para testar a conversa com a Hope sem o celular. Falar em voz alta
funciona no Windows também (voz do sistema).
"""
import re
import subprocess
import sys
import threading
import urllib.parse
import webbrowser

from kivy.utils import platform

ANDROID = platform == "android"

if ANDROID:
    from jnius import autoclass, cast  # noqa: F401

    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    Intent = autoclass("android.content.Intent")
    Uri = autoclass("android.net.Uri")
    Context = autoclass("android.content.Context")
    # dentro do serviço em segundo plano (cérebro do pop-up) não existe a tela da Hope
    EM_SERVICO = PythonActivity.mActivity is None
    _activity = None
    if not EM_SERVICO:
        try:
            from android import activity as _activity  # type: ignore
        except Exception:
            _activity = None

    def _ctx():
        if PythonActivity.mActivity is not None:
            return PythonActivity.mActivity
        return autoclass("org.kivy.android.PythonService").mService

    def _start(intent):
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        _ctx().startActivity(intent)

    # O pyjnius só acha as classes da Hope a partir da thread principal (nas outras threads ele usa o
    # carregador do sistema). Carrega todas aqui, na importação, e as threads usam a cópia guardada.
    _CLASSES = {}

    def _classe(nome):
        c = _CLASSES.get(nome)
        if c is None:
            c = _CLASSES[nome] = autoclass("br.pessoal.hope." + nome)
        return c

    for _n in ("HopeWakeService", "HopeOuvido", "HopeContatos", "HopeBloqueio", "HopeLugares", "HopeArquivo", "HopeWidget", "HopeBackup", "HopeEscuta", "HopeContexto", "HopeLembretes", "HopeOlhos", "HopeLocal", "HopeTts",
               "HopeVoz", "HopeOverlay", "Avisos"):
        try:
            _classe(_n)
        except Exception as _e:
            print(f"[acoes] não carreguei {_n}: {_e}")


def _sim(txt):
    return {"ok": True, "simulado": True, "feito": f"[PC, simulado] {txt}"}


def _ok(txt):
    return {"ok": True, "feito": txt}


def _erro(e):
    return {"ok": False, "erro": str(e)}


# ---------------------------------------------------------------- relógio
def despertador(hora, minuto, rotulo="Hope"):
    if not ANDROID:
        return _sim(f"despertador às {int(hora):02d}:{int(minuto):02d} ({rotulo})")
    try:
        AlarmClock = autoclass("android.provider.AlarmClock")
        i = Intent(AlarmClock.ACTION_SET_ALARM)
        i.putExtra(AlarmClock.EXTRA_HOUR, int(hora))
        i.putExtra(AlarmClock.EXTRA_MINUTES, int(minuto))
        i.putExtra(AlarmClock.EXTRA_MESSAGE, str(rotulo))
        i.putExtra(AlarmClock.EXTRA_SKIP_UI, True)
        _start(i)
        return _ok(f"despertador às {int(hora):02d}:{int(minuto):02d}")
    except Exception as e:
        return _erro(e)


def timer(segundos, rotulo="Hope"):
    if not ANDROID:
        return _sim(f"timer de {int(segundos)} s ({rotulo})")
    try:
        AlarmClock = autoclass("android.provider.AlarmClock")
        i = Intent(AlarmClock.ACTION_SET_TIMER)
        i.putExtra(AlarmClock.EXTRA_LENGTH, int(segundos))
        i.putExtra(AlarmClock.EXTRA_MESSAGE, str(rotulo))
        i.putExtra(AlarmClock.EXTRA_SKIP_UI, True)
        _start(i)
        return _ok(f"timer de {int(segundos)} s")
    except Exception as e:
        return _erro(e)


# ---------------------------------------------------------------- apps
def _apps_instalados():
    pm = _ctx().getPackageManager()
    i = Intent(Intent.ACTION_MAIN, None)
    i.addCategory(Intent.CATEGORY_LAUNCHER)
    lista = pm.queryIntentActivities(i, 0)
    apps = {}
    for k in range(lista.size()):
        ri = lista.get(k)
        apps[str(ri.loadLabel(pm))] = ri.activityInfo.packageName
    return apps


def _norm(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if c.isalnum())


def abrir_app(nome):
    if not ANDROID:
        return _sim(f"abrir o app '{nome}'")
    try:
        apps = _apps_instalados()
        alvo = _norm(nome)
        pacote = next((p for n, p in apps.items() if _norm(n) == alvo), None) or \
            next((p for n, p in apps.items() if alvo in _norm(n) or _norm(n) in alvo), None)
        if not pacote:
            return {"ok": False, "erro": f"não achei o app '{nome}'",
                    "alguns_apps": sorted(apps)[:60]}
        i = _ctx().getPackageManager().getLaunchIntentForPackage(pacote)
        _start(i)
        r = _ok(f"abri {nome}")
        # já devolve o que apareceu na tela (economiza um passo do agente)
        if olhos_ligados():
            import time
            time.sleep(1.6)
            t = tela_ler()
            if isinstance(t, dict) and t.get("ok"):
                r["tela_depois"] = t.get("tela", "")
                r["app_depois"] = t.get("app", "")
        return r
    except Exception as e:
        return _erro(e)


def listar_apps():
    if not ANDROID:
        return {"ok": True, "simulado": True, "apps": ["WhatsApp", "Instagram", "YouTube", "Spotify", "Chrome"]}
    try:
        return {"ok": True, "apps": sorted(_apps_instalados())}
    except Exception as e:
        return _erro(e)


# ---------------------------------------------------------------- links, mapa, busca
def abrir_link(url):
    if not re.match(r"^[a-z]+:", url):
        url = "https://" + url
    if not ANDROID:
        webbrowser.open(url)
        return _ok(f"abri {url} no navegador do PC")
    try:
        _start(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        return _ok(f"abri {url}")
    except Exception as e:
        return _erro(e)


def pesquisar_web(consulta):
    return abrir_link("https://www.google.com/search?q=" + urllib.parse.quote(consulta))


def abrir_mapa(lugar, navegar=False):
    q = urllib.parse.quote(lugar)
    if not ANDROID:
        return abrir_link(f"https://www.google.com/maps/search/?api=1&query={q}")
    url = f"google.navigation:q={q}" if navegar else f"geo:0,0?q={q}"
    try:
        _start(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        return _ok(("navegação até " if navegar else "mapa de ") + lugar)
    except Exception as e:
        return _erro(e)


# ---------------------------------------------------------------- telefone e mensagens
def _so_digitos(n):
    return re.sub(r"[^\d+]", "", str(n))


def ligar(numero):
    n = _so_digitos(numero)
    if not ANDROID:
        return _sim(f"abrir o discador com {n}")
    try:
        _start(Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + n)))
        return _ok(f"discador aberto com {n} (é só tocar em ligar)")
    except Exception as e:
        return _erro(e)


# ---------------------------------------------------------------- mídia (atalho, sem mexer na tela)
TECLAS_MIDIA = {"tocar": 126, "pausar": 127, "tocar_pausar": 85, "proxima": 87, "anterior": 88, "parar": 86}


def midia(acao="tocar_pausar"):
    """Controla a música/vídeo tocando (Spotify, YouTube Music...) como o botão do fone."""
    cod = TECLAS_MIDIA.get(acao)
    if cod is None:
        return _erro(f"ação de mídia desconhecida: {acao}")
    if not ANDROID:
        return _sim(f"mídia: {acao}")
    try:
        KeyEvent = autoclass("android.view.KeyEvent")
        am = _ctx().getSystemService(Context.AUDIO_SERVICE)
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, cod))
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, cod))
        return _ok({"tocar": "tocando", "pausar": "pausado", "tocar_pausar": "play/pause",
                    "proxima": "próxima faixa", "anterior": "faixa anterior", "parar": "parado"}[acao])
    except Exception as e:
        return _erro(e)


def localizacao_liberada():
    if not ANDROID:
        return True
    try:
        return bool(_classe("HopeLugares").liberado(_ctx()))
    except Exception:
        return False


def localizacao_sempre():
    if not ANDROID:
        return True
    try:
        return bool(_classe("HopeLugares").liberadoSempre(_ctx()))
    except Exception:
        return False


def pedir_localizacao():
    if not ANDROID:
        return _sim("pedir localização")
    try:
        from android.permissions import request_permissions  # type: ignore
        request_permissions(["android.permission.ACCESS_FINE_LOCATION", "android.permission.ACCESS_COARSE_LOCATION"])
        return _ok("pedido aberto")
    except Exception as e:
        return _erro(e)


def pedir_localizacao_sempre():
    """Android 11+: "o tempo todo" só se escolhe na tela de permissões do app."""
    if not ANDROID:
        return _sim("abrir permissões do app")
    try:
        i = Intent("android.settings.APPLICATION_DETAILS_SETTINGS", Uri.parse("package:" + _ctx().getPackageName()))
        _start(i)
        return _ok("abra Permissões > Localização > Permitir o tempo todo")
    except Exception as e:
        return _erro(e)


# ---------------------------------------------------------------- escuta própria (Whisper no celular)
def escuta_estado():
    """(estado, progresso, detalhe). estado: ausente | baixando | instalado | carregado | erro | pc."""
    if not ANDROID:
        return ("pc", 0, "A escuta com Whisper roda no celular.")
    try:
        e, p, d = (str(_classe("HopeEscuta").estado(_ctx())).split("|", 2) + ["", ""])[:3]
        return (e, int(p or 0), d)
    except Exception as ex:
        return ("erro", 0, str(ex))


def escuta_cfg(modelo=None, ligado=None, silencio_ms=None):
    """Lê/grava: modelo ('small'|'turbo'), ligado (bool), silencio_ms (int)."""
    padrao = {"modelo": "small", "ligado": False, "silencio_ms": 4000}
    if not ANDROID:
        return padrao
    try:
        p = _ctx().getSharedPreferences("hope_escuta", 0)
        atual = {"modelo": str(p.getString("modelo", "small")), "ligado": bool(p.getBoolean("ligado", False)),
                 "silencio_ms": int(p.getInt("silencio_ms", 4000))}
        if modelo is not None or ligado is not None or silencio_ms is not None:
            atual.update({k: v for k, v in (("modelo", modelo), ("ligado", ligado), ("silencio_ms", silencio_ms))
                          if v is not None})
            _classe("HopeEscuta").escolher(_ctx(), atual["modelo"], bool(atual["ligado"]),
                                           int(atual["silencio_ms"]))
        return atual
    except Exception:
        return padrao


def escuta_baixar():
    if ANDROID:
        try:
            _classe("HopeEscuta").baixar(_ctx())
        except Exception:
            pass


def escuta_apagar():
    if ANDROID:
        try:
            _classe("HopeEscuta").apagar(_ctx())
        except Exception:
            pass


def contatos_liberados():
    if not ANDROID:
        return True
    try:
        return bool(_classe("HopeContatos").liberado(_ctx()))
    except Exception:
        return False


def pedir_contatos():
    if not ANDROID:
        return _sim("pedir acesso aos contatos")
    try:
        from android.permissions import request_permissions  # type: ignore
        request_permissions(["android.permission.READ_CONTACTS"])
        return _ok("pedido aberto")
    except Exception as e:
        return _erro(e)


def buscar_contato(nome):
    """[{nome, numeros}] dos contatos cujo nome tem as palavras buscadas."""
    if not ANDROID:
        return [{"nome": "Maria Souza (exemplo do PC)", "numeros": ["+55 11 99999-0000"]}]
    import json
    try:
        r = json.loads(str(_classe("HopeContatos").buscar(_ctx(), nome)))
        if isinstance(r, dict) and r.get("erro"):
            return {"ok": False, "erro": "Sem acesso aos contatos: libere em Ajustes > Permissões > Contatos."}
        return r
    except Exception as e:
        return _erro(e)


def mensagem(numero, texto, app="whatsapp"):
    """numero pode ser o número ou o NOME do contato (procura na agenda)."""
    if not re.search(r"\d{6,}", str(numero)):
        achados = buscar_contato(numero)
        if isinstance(achados, dict):
            return achados
        if not achados:
            return {"ok": False, "erro": f"não achei '{numero}' nos contatos"}
        if len(achados) > 1:
            return {"ok": False, "varios": achados,
                    "erro": "achei mais de um contato com esse nome: pergunte qual (diga os nomes completos)"}
        if len(achados[0]["numeros"]) > 1:
            return {"ok": False, "varios": achados, "erro": "esse contato tem mais de um número: pergunte qual"}
        numero = achados[0]["numeros"][0]
    n = _so_digitos(numero)
    if app.lower().startswith("w"):
        n2 = n.lstrip("+")
        if len(n2) <= 11:  # número brasileiro sem DDI
            n2 = "55" + n2
        url = f"https://wa.me/{n2}?text={urllib.parse.quote(texto)}"
        if not ANDROID:
            return _sim(f"abrir o WhatsApp para {n2} com o texto: {texto}")
        return abrir_link(url)
    if not ANDROID:
        return _sim(f"abrir SMS para {n}: {texto}")
    try:
        i = Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:" + n))
        i.putExtra("sms_body", texto)
        _start(i)
        return _ok("SMS pronto para enviar")
    except Exception as e:
        return _erro(e)


def compartilhar(texto):
    if not ANDROID:
        return _sim(f"compartilhar: {texto[:80]}")
    try:
        i = Intent(Intent.ACTION_SEND)
        i.setType("text/plain")
        i.putExtra(Intent.EXTRA_TEXT, texto)
        _start(Intent.createChooser(i, "Compartilhar"))
        return _ok("menu de compartilhar aberto")
    except Exception as e:
        return _erro(e)


# ---------------------------------------------------------------- aparelho
def lanterna(ligar_=True):
    if not ANDROID:
        return _sim("lanterna " + ("ligada" if ligar_ else "desligada"))
    try:
        cm = _ctx().getSystemService(Context.CAMERA_SERVICE)
        cam = cm.getCameraIdList()[0]
        cm.setTorchMode(cam, bool(ligar_))
        return _ok("lanterna " + ("ligada" if ligar_ else "desligada"))
    except Exception as e:
        return _erro(e)


def volume(nivel):
    """nivel de 0 a 100 (música/mídia)."""
    if not ANDROID:
        return _sim(f"volume da mídia em {int(nivel)}%")
    try:
        AudioManager = autoclass("android.media.AudioManager")
        am = _ctx().getSystemService(Context.AUDIO_SERVICE)
        mx = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        am.setStreamVolume(AudioManager.STREAM_MUSIC, round(mx * max(0, min(100, nivel)) / 100), 0)
        return _ok(f"volume em {int(nivel)}%")
    except Exception as e:
        return _erro(e)


def bateria():
    if not ANDROID:
        return {"ok": True, "simulado": True, "nivel": 100, "carregando": True}
    try:
        BatteryManager = autoclass("android.os.BatteryManager")
        bm = _ctx().getSystemService(Context.BATTERY_SERVICE)
        return {"ok": True, "nivel": bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY),
                "carregando": bool(bm.isCharging())}
    except Exception as e:
        return _erro(e)


def abrir_config(qual="geral"):
    alvos = {"wifi": "android.settings.WIFI_SETTINGS", "bluetooth": "android.settings.BLUETOOTH_SETTINGS",
             "tela": "android.settings.DISPLAY_SETTINGS", "som": "android.settings.SOUND_SETTINGS",
             "bateria": "android.intent.action.POWER_USAGE_SUMMARY", "geral": "android.settings.SETTINGS",
             "assistente": "android.settings.VOICE_INPUT_SETTINGS"}
    acao = alvos.get(qual, alvos["geral"])
    if not ANDROID:
        return _sim(f"abrir as configurações de {qual}")
    try:
        _start(Intent(acao))
        return _ok(f"configurações de {qual} abertas")
    except Exception as e:
        return _erro(e)


# ---------------------------------------------------------------- voz
def falar(texto):
    """Lê o texto em voz alta com a voz escolhida em Ajustes (voz.py)."""
    import voz
    voz.falar(texto)


def parar_fala():
    import voz
    voz.calar()


_cb_voz = None


def ouvir(callback, ao_parcial=None):
    """Escuta uma fala e chama callback(texto ou None). Sem pop-up quando o celular permite.
    ao_parcial(texto) recebe o que está sendo dito, ao vivo. No PC devolve None."""
    if not ANDROID:
        callback(None)
        return
    global _cb_voz
    ei_hope_pausar()  # o microfone é um só: o "Ei Hope" solta enquanto a Hope escuta

    def depois(texto):
        ei_hope_retomar()
        callback(texto)

    import voz
    if voz.pode_ouvir():
        from kivy.clock import Clock
        estado = {"parcial": "", "feito": False}

        def terminar(texto):
            if estado["feito"]:
                return
            estado["feito"] = True
            Clock.unschedule(plano_b)
            voz.ao_evento(None)
            depois(texto or None)

        def plano_b(dt=None):  # o final não veio: usa o texto que apareceu enquanto falava
            voz.parar_ouvir()
            terminar(estado["parcial"].strip())

        def evento(tipo, texto):
            if tipo == "parcial":
                if texto.strip():
                    estado["parcial"] = texto
                if ao_parcial:
                    ao_parcial(texto)
            elif tipo == "fim_voz":
                Clock.schedule_once(plano_b, 4.0)
            elif tipo == "final":
                terminar(texto.strip() or estado["parcial"].strip())
            elif tipo == "erro":
                terminar(estado["parcial"].strip() if texto in ("6", "7") else "")
        voz.ao_evento(evento)
        voz.ouvir()
        return
    # celular sem reconhecimento embutido: usa a tela do Google
    _cb_voz = depois
    RecognizerIntent = autoclass("android.speech.RecognizerIntent")
    i = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
    i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
    i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "pt-BR")
    i.putExtra(RecognizerIntent.EXTRA_PROMPT, "Fala, tô ouvindo")
    _ctx().startActivityForResult(i, 7301)


if ANDROID:
    def _resultado(req, res, dados):
        if req != 7301 or _cb_voz is None:
            return
        texto = None
        if res == -1 and dados is not None:
            RecognizerIntent = autoclass("android.speech.RecognizerIntent")
            lst = dados.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)
            if lst and lst.size():
                texto = str(lst.get(0))
        from kivy.clock import Clock
        Clock.schedule_once(lambda dt: _cb_voz(texto))

    if _activity is not None:
        _activity.bind(on_activity_result=_resultado)


# ---------------------------------------------------------------- fase 2: serviços nativos
def pasta_dados(app):
    """Pasta dos dados: no Android, a mesma getFilesDir() que o leitor nativo e o serviço usam."""
    if ANDROID:
        return _ctx().getFilesDir().getAbsolutePath()
    return app.user_data_dir


def _wake():
    return _classe("HopeWakeService")


def ei_hope_ligar(chave, frase="ei hope", sensibilidade=0.6):
    if not ANDROID:
        return _sim(f"\"Ei Hope\" ligado (frase \"{frase}\") — no PC use Ctrl+Espaço")
    try:
        _wake().ligar(_ctx(), chave, frase, float(sensibilidade))
        return _ok("Ei Hope ligado")
    except Exception as e:
        return _erro(e)


def _wake_cmd(nome):
    if not ANDROID:
        return
    try:
        W = _wake()
        W.comando(_ctx(), getattr(W, nome))
    except Exception:
        pass


def ei_hope_desligar():
    _wake_cmd("DESLIGAR")


def ei_hope_pausar():
    _wake_cmd("PAUSAR")


def ei_hope_retomar():
    _wake_cmd("RETOMAR")


def ei_hope_calibrar(ligada):
    """Liga/desliga a calibração: o Vosk anota como ouve a sua voz, sem abrir a Hope."""
    if ANDROID:
        try:
            _wake().calibrar(_ctx(), bool(ligada))
        except Exception:
            pass


def ei_hope_calibracao():
    """Frases que o Vosk ouviu durante a calibração (lista)."""
    if not ANDROID:
        return []
    try:
        return [l for l in str(_wake().calibracao(_ctx()) or "").splitlines() if l.strip()]
    except Exception:
        return []


# ---------------------------------------------------------------- senha falada (celular bloqueado)
def senha_voz_definir(texto):
    if not ANDROID:
        return True
    try:
        return bool(_classe("HopeBloqueio").definirSenha(_ctx(), texto or ""))
    except Exception:
        return False


def senha_voz_existe():
    if not ANDROID:
        return False
    try:
        return bool(_classe("HopeBloqueio").temSenha(_ctx()))
    except Exception:
        return False


def bloqueio_ligado(valor=None):
    if not ANDROID:
        return True
    try:
        B = _classe("HopeBloqueio")
        if valor is not None:
            B.ligado(_ctx(), bool(valor))
        return bool(B.ligado(_ctx()))
    except Exception:
        return True


# ---------------------------------------------------------------- cadastro da voz (novo "Ei Hope")
def _ouvido():
    return _classe("HopeOuvido")


def cadastro_gravar(n):
    """Grava a frase n (1-3) do cadastro. Bloqueia até você terminar de falar. (ok, segundos|mensagem)"""
    if not ANDROID:
        import time
        time.sleep(1.5)
        return True, "2.0"
    try:
        estado, _, msg = str(_ouvido().gravar(_ctx(), int(n))).partition("|")
        return estado == "ok", msg
    except Exception as e:
        return False, str(e)


def cadastro_calibrar(frase):
    """Calibra com as 3 gravações. ("ok", qualidade, acertos, jeitos) ou ("erro", mensagem)."""
    if not ANDROID:
        import time
        time.sleep(2)
        return ("ok", "boa", "3", '"ei hope", "hey hope"')
    try:
        return tuple(str(_ouvido().calibrar(_ctx(), frase)).split("|"))
    except Exception as e:
        return ("erro", str(e))


def cadastro_progresso():
    if not ANDROID:
        return "testando os jeitos de falar"
    try:
        return str(_ouvido().progresso() or "")
    except Exception:
        return ""


def microfone_nivel():
    if not ANDROID:
        import random
        return random.random() * 0.6
    try:
        return float(_ouvido().nivel())
    except Exception:
        return 0.0


def cadastro_resumo():
    """{frase, qualidade, acertos, jeitos, limiar_voz} do cadastro atual, ou None."""
    if not ANDROID:
        return None
    try:
        r = str(_ouvido().resumoCadastro(_ctx()) or "")
        if not r:
            return None
        p = (r.split("|") + [""] * 6)[:6]
        return {"frase": p[0], "qualidade": p[1], "acertos": p[2], "jeitos": p[3], "limiar_voz": p[4],
                "total": p[5] or "3"}
    except Exception:
        return None


def _prefs_wake(chave, padrao=""):
    if not ANDROID:
        return padrao
    try:
        return str(_ctx().getSharedPreferences("hope_wake", 0).getString(chave, padrao))
    except Exception:
        return padrao


def cadastro_novo():
    """Apaga as gravações antigas antes de um cadastro novo."""
    if ANDROID:
        try:
            _ouvido().novoCadastro(_ctx())
        except Exception:
            pass


def cadastro_apagar():
    if ANDROID:
        try:
            _ouvido().apagarCadastro(_ctx())
        except Exception:
            pass


def ei_hope_sensibilidade(qual):
    if ANDROID:
        try:
            _ouvido().sensibilidade(_ctx(), qual)
        except Exception:
            pass


def ei_hope_conferir_voz(nivel):
    if ANDROID:
        try:
            _ouvido().conferirVoz(_ctx(), nivel)
        except Exception:
            pass


def ei_hope_ouvido():
    """O que o detector ouviu por último (para mostrar ao vivo)."""
    if not ANDROID:
        return ""
    try:
        return str(_wake().ouvidoAgora(_ctx()) or "")
    except Exception:
        return ""


def ei_hope_gatilhos(novos=None):
    """Lê (ou define, com uma lista) as frases que ativam a Hope no motor livre."""
    if not ANDROID:
        return []
    try:
        if novos is not None:
            _wake().definirGatilhos(_ctx(), "\n".join(novos))
        return [l for l in str(_wake().gatilhos(_ctx()) or "").splitlines() if l.strip()]
    except Exception:
        return []


def ei_hope_estado():
    """(estado, mensagem). estado: desligado | preparando | ouvindo | pausado | erro."""
    if not ANDROID:
        return ("pc", "No PC o \"Ei Hope\" é o atalho Ctrl+Espaço.")
    try:
        e, _, m = str(_wake().estado(_ctx())).partition("|")
        return (e, m)
    except Exception as ex:
        return ("erro", str(ex))


def notificacoes_liberadas():
    if not ANDROID:
        return False
    try:
        Secure = autoclass("android.provider.Settings$Secure")
        lst = Secure.getString(_ctx().getContentResolver(), "enabled_notification_listeners") or ""
        return _ctx().getPackageName() in str(lst)
    except Exception:
        return False


def abrir_acesso_notificacoes():
    if not ANDROID:
        return _sim("abrir 'Acesso a notificações'")
    return abrir_config_acao("android.settings.ACTION_NOTIFICATION_LISTENER_SETTINGS")


def pode_sobrepor():
    if not ANDROID:
        return False
    try:
        return bool(_wake().podeSobrepor(_ctx()))
    except Exception:
        return False


def pedir_sobreposicao():
    if not ANDROID:
        return _sim("abrir 'Sobrepor a outros apps'")
    try:
        i = Intent("android.settings.action.MANAGE_OVERLAY_PERMISSION",
                   Uri.parse("package:" + _ctx().getPackageName()))
        _start(i)
        return _ok("tela de permissão aberta")
    except Exception as e:
        return _erro(e)


def bateria_liberada():
    if not ANDROID:
        return False
    try:
        pm = _ctx().getSystemService(Context.POWER_SERVICE)
        return bool(pm.isIgnoringBatteryOptimizations(_ctx().getPackageName()))
    except Exception:
        return False


def pedir_bateria():
    """Sem isso alguns celulares (Xiaomi, Samsung...) matam o "Ei Hope" depois de um tempo."""
    if not ANDROID:
        return _sim("pedir para não economizar bateria na Hope")
    try:
        i = Intent("android.settings.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS",
                   Uri.parse("package:" + _ctx().getPackageName()))
        _start(i)
        return _ok("pedido aberto")
    except Exception:
        return abrir_config_acao("android.settings.IGNORE_BATTERY_OPTIMIZATION_SETTINGS")


def abrir_assistente_padrao():
    """Tela 'App assistente digital' (escolher a Hope)."""
    if not ANDROID:
        return _sim("abrir 'App assistente digital'")
    for acao in ("android.settings.MANAGE_DEFAULT_APPS_SETTINGS", "android.settings.VOICE_INPUT_SETTINGS"):
        r = abrir_config_acao(acao)
        if r.get("ok"):
            return r
    return _erro("não achei a tela de apps padrão")


def abrir_config_acao(acao):
    try:
        _start(Intent(acao))
        return _ok("configurações abertas")
    except Exception as e:
        return _erro(e)


def para_tras():
    """Devolve a tela para o app que estava aberto antes do "Ei Hope"."""
    if ANDROID:
        try:
            _ctx().moveTaskToBack(True)
        except Exception:
            pass


def pedir_permissoes():
    if not ANDROID:
        return
    try:
        from android.permissions import request_permissions, Permission  # type: ignore
        request_permissions([Permission.RECORD_AUDIO, Permission.POST_NOTIFICATIONS,
                             "android.permission.READ_CONTACTS"])
    except Exception:
        pass


# ---------------------------------------------------------------- falar sozinha (contexto)
def _contexto():
    return _classe("HopeContexto")


def contexto_resumo():
    """Uma linha dizendo se a Hope falaria sozinha agora e por quê."""
    if not ANDROID:
        return "No PC a Hope não fala sozinha."
    try:
        return str(_contexto().resumo(_ctx()))
    except Exception as e:
        return f"(não deu para ver: {e})"


CONTEXTO_PADRAO = {"proativa": True, "so_fone": False, "respeitar_dnd": True, "silencio_ini": 23, "silencio_fim": 7}


def contexto_cfg(**valores):
    """Lê/grava as regras de fala sozinha no Android. Chaves: proativa, so_fone, respeitar_dnd (bool),
    silencio_ini, silencio_fim (hora 0-23). Sem argumentos, só devolve os valores atuais."""
    if not ANDROID:
        return dict(CONTEXTO_PADRAO, **valores)
    try:
        p = _contexto().prefs(_ctx())
        if valores:
            e = p.edit()
            for k, v in valores.items():
                if isinstance(v, bool):
                    e.putBoolean(k, v)
                else:
                    e.putInt(k, int(v))
            e.apply()
        return {k: (bool(p.getBoolean(k, v)) if isinstance(v, bool) else int(p.getInt(k, v)))
                for k, v in CONTEXTO_PADRAO.items()}
    except Exception:
        return dict(CONTEXTO_PADRAO)


def bluetooth_vistos():
    """[(nome, rótulo)] dos aparelhos Bluetooth em que a Hope já tocou som. rótulo: fone|caixa|carro|''."""
    if not ANDROID:
        return []
    try:
        out = []
        for linha in str(_contexto().bluetoothVistos(_ctx()) or "").splitlines():
            if "|" in linha:
                n, _, r = linha.rpartition("|")
                out.append((n, r))
        return sorted(out)
    except Exception:
        return []


def rotular_bluetooth(nome, rotulo):
    if ANDROID:
        try:
            _contexto().rotular(_ctx(), nome, rotulo)
        except Exception:
            pass


def falar_sozinha(completo, discreto=""):
    """A Hope fala por conta própria (se o momento deixar). Funciona de qualquer processo."""
    if not ANDROID:
        return
    try:
        _classe("HopeLembretes").falarSozinha(_ctx(), completo, discreto or "")
    except Exception:
        pass


# ---------------------------------------------------------------- ver a tela (acessibilidade)
def olhos_ligados():
    if not ANDROID:
        return False
    try:
        Secure = autoclass("android.provider.Settings$Secure")
        lst = Secure.getString(_ctx().getContentResolver(), "enabled_accessibility_services") or ""
        return (_ctx().getPackageName() + "/") in str(lst)
    except Exception:
        return False


def abrir_acessibilidade():
    if not ANDROID:
        return _sim("abrir 'Acessibilidade'")
    return abrir_config_acao("android.settings.ACCESSIBILITY_SETTINGS")


def _olhos(pedido, timeout=25):
    """Manda um pedido ao HopeOlhos.java (socket local com senha, como o cérebro)."""
    if not ANDROID:
        return _sim(f"tela: {pedido}")
    import json
    import os
    import socket
    arq = os.path.join(_ctx().getFilesDir().getAbsolutePath(), "olhos.json")
    if not olhos_ligados() or not os.path.exists(arq):
        return {"ok": False, "erro": "A permissão 'Ver a tela' está desligada. Ligue em Ajustes > "
                                     "Ver a tela e mexer em apps (Acessibilidade > Hope)."}
    try:
        with open(arq, encoding="utf-8") as f:
            info = json.load(f)
        pedido = dict(pedido, token=info["token"])
        with socket.create_connection(("127.0.0.1", int(info["porta"])), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall((json.dumps(pedido, ensure_ascii=False) + "\n").encode("utf-8"))
            dados = b""
            while not dados.endswith(b"\n"):
                parte = s.recv(65536)
                if not parte:
                    break
                dados += parte
        return json.loads(dados.decode("utf-8") or "{}")
    except Exception as e:
        return _erro(f"não consegui falar com o serviço de tela: {e}")


def tela_ler():
    return _olhos({"acao": "ler"})


def tela_tocar(texto="", numero=0, confirmado=False, segurar=False):
    return _olhos({"acao": "tocar", "texto": texto or "", "numero": int(numero or 0),
                   "confirmado": bool(confirmado), "segurar": bool(segurar)})


def tela_escrever(conteudo, campo="", numero=0, somar=False):
    return _olhos({"acao": "escrever", "conteudo": conteudo, "texto": campo or "", "numero": int(numero or 0),
                   "somar": bool(somar)})


def tela_rolar(direcao="baixo"):
    return _olhos({"acao": "rolar", "direcao": direcao})


def tela_sistema(qual):
    return _olhos({"acao": "global", "qual": qual})


def olhos_apps():
    """[(pacote, nome, permitido, bloqueado_por_padrao)] dos apps instalados."""
    if not ANDROID:
        return [("com.whatsapp", "WhatsApp", True, False), ("com.nu.production", "Nubank", False, True),
                ("com.android.chrome", "Chrome", True, False)]
    try:
        out = []
        for linha in str(_classe("HopeOlhos").appsParaAjustes(_ctx()) or "").splitlines():
            p = linha.split("|")
            if len(p) == 4:
                out.append((p[0], p[1], p[2] == "1", p[3] == "1"))
        return out
    except Exception:
        return []


_olhos_pc = {"modo": "todos", "permitidos": set(), "bloqueados": set()}


def olhos_cfg(modo=None, permitidos=None, bloqueados=None):
    """Lê/grava quem a Hope pode ver: modo 'todos' (menos bloqueados) ou 'so_permitidos'."""
    if not ANDROID:
        atual = _olhos_pc
    else:
        try:
            O = _classe("HopeOlhos")
            p = O.prefs(_ctx())
            atual = {"modo": str(p.getString("modo", "todos")),
                     "permitidos": {x for x in str(p.getString("permitidos", "")).split(",") if x},
                     "bloqueados": {x for x in str(p.getString("bloqueados", "")).split(",") if x}}
        except Exception:
            return dict(_olhos_pc)
    if modo is not None or permitidos is not None or bloqueados is not None:
        atual["modo"] = modo or atual["modo"]
        if permitidos is not None:
            atual["permitidos"] = set(permitidos)
        if bloqueados is not None:
            atual["bloqueados"] = set(bloqueados)
        if ANDROID:
            try:
                _classe("HopeOlhos").configurar(
                    _ctx(), atual["modo"], ",".join(sorted(atual["permitidos"])),
                    ",".join(sorted(atual["bloqueados"])))
            except Exception:
                pass
    return atual


# ---------------------------------------------------------------- IA local (Qwen no celular)
def _local():
    return _classe("HopeLocal")


def ia_local_estado():
    """(estado, progresso, detalhe). estado: ausente | baixando | instalado | carregado | erro | pc."""
    if not ANDROID:
        return ("pc", 0, "A IA local roda só no celular.")
    try:
        e, p, d = (str(_local().estado(_ctx())).split("|", 2) + ["", ""])[:3]
        return (e, int(p or 0), d)
    except Exception as ex:
        return ("erro", 0, str(ex))


def ia_local_instalada():
    return ia_local_estado()[0] in ("instalado", "carregado")


def ia_local_baixar():
    if ANDROID:
        try:
            _local().baixar(_ctx())
        except Exception:
            pass


def ia_local_cancelar():
    if ANDROID:
        try:
            _local().cancelarDownload()
        except Exception:
            pass


def ia_local_apagar():
    if ANDROID:
        try:
            _local().apagar(_ctx())
        except Exception:
            pass


def ia_local_responder(prompt):
    """Bloqueia até gerar. Devolve '' se o modelo não estiver instalado."""
    if not ANDROID:
        return ""
    return str(_local().responder(_ctx(), prompt) or "")


def wifi():
    if not ANDROID:
        return True
    try:
        return bool(_classe("HopeTts").wifi(_ctx()))
    except Exception:
        return False
