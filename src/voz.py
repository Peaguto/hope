"""Voz da Hope: ouvir (sem o pop-up do Google) e falar com a voz escolhida.

Android: HopeVoz.java (SpeechRecognizer + TextToSpeech). PC: fala pela voz do Windows (SAPI);
ouvir não existe no PC (a conversa contínua lá é digitada e respondida em voz).

Uso: voz.ao_evento(funcao) define quem recebe os eventos (tipo, texto) na thread do Kivy:
  pronto, comecou, nivel, parcial, final, erro, falando, fim_fala, fala_parada, tts_pronto
"""
import re
import subprocess
import sys
import threading

from kivy.clock import Clock

import db
import acoes
from acoes import ANDROID

ERROS = {"1": "rede", "2": "rede", "3": "áudio", "4": "servidor", "5": "cliente", "6": "silêncio",
         "7": "não entendi", "8": "ocupado", "9": "permissão do microfone", "11": "servidor",
         "12": "idioma", "13": "idioma", "99": "falha ao iniciar"}

_ouvinte_py = None
_destino = None
_iniciado = False
_proc_pc = None


def ao_evento(funcao):
    """Define quem recebe os eventos (só um por vez: o chat ou a conversa contínua)."""
    global _destino
    _destino = funcao


def _despachar(tipo, texto):
    if _destino:
        try:
            _destino(tipo, texto)
        except Exception:
            import traceback
            print(f"[voz] erro tratando o evento {tipo}:")
            traceback.print_exc()  # aparece no logcat (tag python)


if ANDROID:
    from jnius import PythonJavaClass, autoclass, java_method

    HopeVoz = autoclass("br.pessoal.hope.HopeVoz")
    PythonActivity = autoclass("org.kivy.android.PythonActivity")

    class _Ouvinte(PythonJavaClass):
        __javainterfaces__ = ["br/pessoal/hope/HopeVoz$Ouvinte"]
        __javacontext__ = "app"

        @java_method("(Ljava/lang/String;Ljava/lang/String;)V")
        def evento(self, tipo, texto):
            tipo, texto = str(tipo), str(texto)
            Clock.schedule_once(lambda dt: _despachar(tipo, texto))


def iniciar():
    global _iniciado, _ouvinte_py
    if _iniciado:
        return
    _iniciado = True
    if ANDROID:
        _ouvinte_py = _Ouvinte()  # manter a referência: senão o Python apaga o objeto
        HopeVoz.iniciar(PythonActivity.mActivity, _ouvinte_py)


def pode_ouvir():
    if not ANDROID:
        return False
    try:
        return bool(HopeVoz.reconhecimentoDisponivel(PythonActivity.mActivity))
    except Exception:
        return False


def ouvir():
    iniciar()
    if ANDROID:
        HopeVoz.ouvir()
    else:
        Clock.schedule_once(lambda dt: _despachar("erro", "pc"))


def parar_ouvir():
    if ANDROID:
        HopeVoz.pararOuvir()


VOZ_PADRAO = "supertonic:4"  # Supertonic 3, estilo 5 (feminina, grave e aveludada)
ESTILOS_SUPERTONIC = {0: "Estilo 1 · feminina, suave", 1: "Estilo 2 · feminina, doce", 2: "Estilo 3 · feminina, grave",
                      3: "Estilo 4 · feminina, limpa", 4: "Estilo 5 · feminina, grave e aveludada",
                      5: "Estilo 6 · masculina", 6: "Estilo 7 · masculina, grave", 7: "Estilo 8 · masculina",
                      8: "Estilo 9 · masculina", 9: "Estilo 10 · masculina, grave"}


def config():
    nome = db.cfg("voz_nome", VOZ_PADRAO)
    return (nome, float(db.cfg("voz_vel", "1.0") or 1.0), float(db.cfg("voz_tom", "1.0") or 1.0))


def sincronizar_nativo():
    """Passa voz, velocidade, tom e seu nome para o pop-up nativo (que roda sem o app aberto)."""
    if not ANDROID:
        return
    try:
        nome, vel, tom = config()
        acoes._classe("HopeOverlay").config(PythonActivity.mActivity, nome or "", float(vel), float(tom),
                                                        db.cfg("nome_usuario", ""))
    except Exception as e:
        print("[voz] não sincronizei com o pop-up:", e)


def eh_neural(nome=None):
    nome = config()[0] if nome is None else nome
    return bool(nome) and nome.startswith("supertonic:")


def neural_estado():
    """(estado, progresso%, detalhe). estado: ausente | baixando | instalando | carregando | pronto | erro | pc."""
    if not ANDROID:
        return ("pc", 0, "")
    try:
        e, p, d = (str(acoes._classe("HopeTts").estado()).split("|", 2) + ["", ""])[:3]
        return (e, int(p or 0), d)
    except Exception as ex:
        return ("erro", 0, str(ex))


def neural_preparar(so_wifi=False):
    """Baixa (122 MB, uma vez) e carrega a voz neural. so_wifi: não baixa usando dados móveis."""
    if not ANDROID:
        return False
    try:
        T = acoes._classe("HopeTts")
        ctx = PythonActivity.mActivity
        if so_wifi and not T.instalado(ctx) and not T.wifi(ctx):
            return False
        T.preparar(ctx)
        return True
    except Exception:
        return False


def limpar_para_fala(texto):
    t = re.sub(r"```.*?```", " ", texto, flags=re.S)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)  # [texto](link) -> texto
    t = re.sub(r"https?://\S+", "o link", t)
    t = re.sub(r"[*_#`>|]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def falar(texto, nome=None, velocidade=None, tom=None):
    """Fala o texto. Dispara 'falando' e depois 'fim_fala' (ou 'fala_parada' se calar)."""
    iniciar()
    texto = limpar_para_fala(texto)
    if not texto:
        Clock.schedule_once(lambda dt: _despachar("fim_fala", ""))
        return
    n, v, t = config()
    nome = n if nome is None else nome
    velocidade = v if velocidade is None else velocidade
    try:
        import humor
        velocidade = float(velocidade) * humor.fator_voz()
    except Exception:
        pass
    tom = t if tom is None else tom
    if ANDROID:
        HopeVoz.falar(texto, nome or "", float(velocidade), float(tom))
        return
    if sys.platform.startswith("win"):
        _falar_windows(texto, "" if eh_neural(nome) else nome, velocidade)
    else:
        Clock.schedule_once(lambda dt: _despachar("fim_fala", ""))


def calar():
    global _proc_pc
    if ANDROID:
        HopeVoz.calar()
        return
    if _proc_pc and _proc_pc.poll() is None:
        _proc_pc.kill()
        _proc_pc = None


def _falar_windows(texto, nome, velocidade):
    global _proc_pc
    calar()
    seguro = texto.replace("'", "''")
    sel = (f"$s.SelectVoice('{nome.replace(chr(39), '')}');" if nome else
           "foreach($v in $s.GetInstalledVoices()){if($v.VoiceInfo.Culture.Name -eq 'pt-BR'){"
           "$s.SelectVoice($v.VoiceInfo.Name);break}};")
    rate = max(-10, min(10, round((float(velocidade) - 1.0) * 10)))
    cmd = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
           f"try {{ {sel} }} catch {{}}; $s.Rate={rate}; $s.Speak('{seguro}')")

    def rodar():
        global _proc_pc
        p = subprocess.Popen(["powershell", "-NoProfile", "-Command", cmd], creationflags=0x08000000)
        _proc_pc = p
        Clock.schedule_once(lambda dt: _despachar("falando", ""))
        r = p.wait()
        Clock.schedule_once(lambda dt: _despachar("fim_fala" if r == 0 else "fala_parada", ""))
    threading.Thread(target=rodar, daemon=True).start()


def vozes():
    """Lista de dicts {nome, idioma, qualidade, internet, instalada, rotulo}; português primeiro."""
    iniciar()
    out = []
    if ANDROID:
        try:
            bruto = str(HopeVoz.vozes() or "")
        except Exception:
            bruto = ""
        for linha in bruto.splitlines():
            p = linha.split("|")
            if len(p) < 5:
                continue
            out.append({"nome": p[0], "idioma": p[1], "qualidade": int(p[2] or 0), "internet": p[3] == "1",
                        "instalada": p[4] == "1"})
    elif sys.platform.startswith("win"):
        try:
            cmd = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                   "$s.GetInstalledVoices() | % { $_.VoiceInfo.Name + '|' + $_.VoiceInfo.Culture.Name }")
            r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True,
                               timeout=20, creationflags=0x08000000)
            for linha in r.stdout.splitlines():
                if "|" in linha:
                    nome, idioma = linha.strip().split("|", 1)
                    out.append({"nome": nome, "idioma": idioma, "qualidade": 300, "internet": False, "instalada": True})
            out.sort(key=lambda v: (not v["idioma"].lower().startswith("pt"), v["nome"]))
        except Exception:
            pass
    for i, v in enumerate(out):
        v["rotulo"] = rotulo_voz(v, i)
    return out


def rotulo_voz(v, i=0):
    """Nome amigável: 'Português (Brasil) · voz 3 · alta qualidade · online'."""
    if eh_neural(v["nome"]):
        sid = int(v["nome"].split(":")[1])
        return f"Hope neural · {ESTILOS_SUPERTONIC.get(sid, f'Estilo {sid + 1}')}"
    idiomas = {"pt-BR": "Português (Brasil)", "pt-PT": "Português (Portugal)", "en-US": "Inglês (EUA)",
               "es-ES": "Espanhol", "es-US": "Espanhol (EUA)"}
    idioma = idiomas.get(v["idioma"], v["idioma"])
    if not ANDROID:
        return f"{v['nome']} · {idioma}"
    # nomes do Google são códigos (pt-br-x-afs-local); mostra só a parte que muda
    m = re.search(r"-x-([a-z]+)", v["nome"])
    apelido = m.group(1).upper() if m else v["nome"]
    q = "alta qualidade" if v["qualidade"] >= 400 else "normal"
    extra = " · online" if v["internet"] else ""
    falta = " · baixar" if not v["instalada"] else ""
    return f"{idioma} · {apelido} · {q}{extra}{falta}"
