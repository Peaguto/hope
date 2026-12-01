import os
from datetime import datetime

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp

import acoes
import captura
import db
import ia
import voz
from telas.base import Item, Tela
from ui import C, Campo, Card, Janela, aviso, btn, confirmar, dinheiro, em, formulario, linha, lista_rolavel, texto

TIPOS_MEM = ["pessoal", "rotina", "pessoas", "trabalho", "saude", "financas", "preferencia", "objetivo", "geral",
             "regra", "padrao"]


class TelaAjustes(Tela):
    titulo = "Ajustes"
    ITENS_PERMISSAO = [
        ("Acesso a notificações", "para anotar gastos do cartão e Pix sozinha",
         acoes.notificacoes_liberadas, acoes.abrir_acesso_notificacoes),
        ("Sobrepor a outros apps", "para aparecer por cima quando você diz \"Ei Hope\"",
         acoes.pode_sobrepor, acoes.pedir_sobreposicao),
        ("Sem economia de bateria", "para o Android não desligar o \"Ei Hope\"",
         acoes.bateria_liberada, acoes.pedir_bateria),
        ("Assistente padrão", "escolha a Hope em \"App assistente digital\" (segurar home/ligar)",
         None, acoes.abrir_assistente_padrao),
        ("Ver a tela (Acessibilidade)", "para a Hope ler e mexer nos apps que você permitir",
         acoes.olhos_ligados, acoes.abrir_acessibilidade),
        ("Localização", "para lembretes por lugar (\"quando eu chegar no mercado...\")",
         acoes.localizacao_liberada, acoes.pedir_localizacao),
        ("Localização o tempo todo", "para o lembrete por lugar funcionar com o app fechado (Permissões > "
         "Localização > Permitir o tempo todo)", acoes.localizacao_sempre, acoes.pedir_localizacao_sempre),
        ("Contatos", "para mandar mensagem pelo nome (\"manda pra Maria\") sem pedir o número",
         acoes.contatos_liberados, acoes.pedir_contatos),
    ]

    def __init__(self, **kw):
        super().__init__(**kw)
        self.acao_topo(em("✖"), lambda: self.app.ir("inicio"))
        self.sv, self.caixa = lista_rolavel(12)
        self.corpo.add_widget(self.sv)
        self.l_voz_neural = self.l_ei_estado = self.l_ei_msg = None
        self.l_ctx = self.l_olhos = self.l_local = self.l_ei_ouvido = self.l_escuta = None
        self._estado_escuta = None
        self.permissoes = []
        self._estado_voz = None
        self._estado_local = None

    # ---------------------------------------------------------- tempo real
    def on_enter(self, *a):
        Clock.schedule_interval(self._tique, 1.5)

    def on_leave(self, *a):
        Clock.unschedule(self._tique)

    def _tique(self, dt):
        """Atualiza só os estados (sem refazer a tela: não perde o que você está digitando)."""
        if self.l_voz_neural is not None:
            est = voz.neural_estado()[0]
            self.l_voz_neural.text = self._texto_voz_neural()
            # mudou de fase (ex.: terminou de baixar): refaz a tela para mostrar/esconder o botão de baixar
            if est != self._estado_voz and est in ("pronto", "erro", "ausente") and not self._digitando():
                self.atualizar()
                return
        if self.l_local is not None:
            est = acoes.ia_local_estado()[0]
            self.l_local.text = self._texto_local()
            if est != self._estado_local and not self._digitando():
                self.atualizar()
                return
        if self.l_escuta is not None:
            est = acoes.escuta_estado()[0]
            self.l_escuta.text = self._texto_escuta()
            if est != self._estado_escuta and not self._digitando():
                self.atualizar()
                return
        if self.l_ei_ouvido is not None:
            o = acoes.ei_hope_ouvido()
            self.l_ei_ouvido.text = ("Último: " + o) if o else ""
        if self.l_ctx is not None:
            self.l_ctx.text = acoes.contexto_resumo()
        if self.l_olhos is not None:
            self.l_olhos.text = self._texto_olhos()
        self._mostrar_estado_ei()
        self._mostrar_permissoes()

    def _texto_olhos(self):
        if not acoes.ANDROID:
            return "Funciona no celular."
        if acoes.olhos_ligados():
            return "[color=#35C98A]Ligado: a Hope pode ver e mexer nos apps permitidos[/color]"
        return ("[color=#FF5D6C]Desligado.[/color] Toque em \"Ligar\", entre em \"Apps instalados\" (ou "
                "\"Serviços baixados\") > Hope > ligar. Se o Android bloquear, vá em Configurações > Apps > Hope > "
                "menu de 3 pontinhos > \"Permitir configurações restritas\" e tente de novo.")

    def _texto_escuta(self):
        est, prog, det = acoes.escuta_estado()
        return {"pc": "A escuta com Whisper roda no celular.",
                "ausente": "Whisper não baixado (opcional). Em uso: Google em sessão segmentada.",
                "baixando": f"Baixando: {prog}% (pode usar o app normalmente)",
                "instalado": "[color=#35C98A]Whisper baixado (ligue acima para usar)[/color]",
                "carregado": "[color=#35C98A]Pronta e carregada[/color]",
                "erro": f"[color=#FF5D6C]Problema: {det}[/color]"}.get(est, est)

    def _texto_local(self):
        est, prog, det = acoes.ia_local_estado()
        return {"pc": "A IA do celular roda só no Android.",
                "ausente": "Ainda não baixada (1,6 GB, uma vez só, com Wi-Fi).",
                "baixando": f"Baixando: {prog}% de 1,6 GB (pode usar o app normalmente)",
                "instalado": "[color=#35C98A]Pronta no celular (carrega quando precisar)[/color]",
                "carregado": "[color=#35C98A]Pronta e carregada na memória[/color]",
                "erro": f"[color=#FF5D6C]Problema: {det}[/color]"}.get(est, est)

    def _alterna(self, k, rotulo, chave, padrao="1", ao_mudar=None):
        """Botão liga/desliga de uma configuração "1"/"0"."""
        ligado = db.cfg(chave, padrao) == "1"

        def mudar():
            db.set_cfg(chave, "0" if ligado else "1")
            if ao_mudar:
                ao_mudar(not ligado)
            self.atualizar()
        k.add_widget(btn((em("✔") + "  " if ligado else "") + rotulo, mudar, "pri" if ligado else "card2",
                         alt=40, tam=13))

    def _opcoes(self, k, titulo, atual, opcoes, ao_escolher):
        k.add_widget(texto(titulo, 12, "sub"))
        k.add_widget(linha(*[btn(n, lambda v=v: (ao_escolher(v), self.atualizar()),
                                 "pri" if str(v) == str(atual) else "card2", alt=36, tam=12)
                             for v, n in opcoes], altura=36))

    def _digitando(self):
        from kivy.uix.textinput import TextInput
        return any(isinstance(w, TextInput) and w.focus for w in self.caixa.walk())

    def _texto_voz_neural(self):
        est, prog, det = voz.neural_estado()
        return {"pronto": "[color=#35C98A]Voz neural pronta (no celular, sem internet)[/color]",
                "baixando": f"Baixando a voz neural: {prog}% de 122 MB",
                "instalando": "Instalando a voz neural...", "carregando": "Carregando a voz neural...",
                "erro": f"[color=#FF5D6C]Não consegui preparar a voz: {det}[/color]",
                "ausente": "A voz neural ainda não foi baixada (122 MB, uma vez só). Enquanto isso, "
                           "a Hope usa a voz do celular."}.get(est, est)

    def _mostrar_estado_ei(self):
        if self.l_ei_estado is None:
            return
        estado, msg = acoes.ei_hope_estado()
        rot = {"ouvindo": "[color=#35C98A]ouvindo[/color]", "pausado": "pausado (conversando com você)",
               "preparando": "preparando...", "conversando": "conversando com você",
               "erro": "[color=#FF5D6C]com problema[/color]", "desligado": "desligado",
               "pc": "no PC é o atalho Ctrl+Espaço"}.get(estado, estado)
        self.l_ei_estado.text = f"Estado: {rot}"
        self.l_ei_msg.text = (f"[color=#FF5D6C]{msg}[/color]" if estado == "erro" else msg) if estado != "pc" else ""

    def _mostrar_permissoes(self):
        for l, nome, verificar in self.permissoes:
            ok = verificar() if verificar else None
            marca = em("✔") if ok else (em("✖") if ok is False else em("👉"))
            cor = "#35C98A" if ok else ("#FF5D6C" if ok is False else "#A79BFF")
            l.text = f"[color={cor}]{marca}[/color]  {nome}"

    def _campo(self, k, rotulo, valor, ao_salvar, password=False, multiline=False, dica=""):
        """Campo com o seu próprio botão Salvar."""
        k.add_widget(texto(rotulo, 12, "sub"))
        campo = Campo(text=valor or "", password=password, multiline=multiline, hint_text=dica)

        def salvar():
            r = ao_salvar(campo.text.strip())
            campo.focus = False
            aviso(r if isinstance(r, str) else "Salvo " + em("✔"))
        b = btn("Salvar", salvar, "pri", larg=90, alt=44, tam=13)
        if multiline:
            k.add_widget(campo)
            k.add_widget(linha(texto("", 12), b, altura=44))
        else:
            k.add_widget(linha(campo, b, altura=44))
        return campo

    def atualizar(self):
        voz.sincronizar_nativo()  # qualquer mudança aqui (voz, nome) vale também para o pop-up
        c = self.caixa
        c.clear_widgets()

        # IA
        k = Card(padding=dp(16))
        k.add_widget(texto(em("🧠") + "  Inteligência (NVIDIA)", 17, negrito=True))
        self.c_chave = self._campo(k, "Chave da API (começa com nvapi-). Fica só neste aparelho e não vai no backup.",
                                   ia.chave(), lambda v: db.set_cfg("api_key", v), password=True, dica="nvapi-...")
        self.c_modelo = self._campo(k, "Modelo", ia.modelo(),
                                    lambda v: db.set_cfg("modelo", v or ia.MODELO_PADRAO))
        atual_ag = db.cfg("modelo_agente", "auto") or "auto"
        auto_ag = db.cfg("modelo_agente_auto", "")
        self._opcoes(k, "Modelo para tarefas em apps (raciocina em vários passos; a conversa normal continua "
                        "no modelo acima)", atual_ag,
                     [("auto", "Automático")] +
                     [(m, m.split("/")[-1].split("-")[0].capitalize()) for m in ia.PREFERIDOS_AGENTE[:2]] +
                     [("mesmo", "O mesmo")],
                     lambda v: db.set_cfg("modelo_agente", v))
        if atual_ag == "auto":
            k.add_widget(texto("Automático: a Hope testa os modelos fortes e usa o mais rápido" +
                               (f" (agora: {auto_ag.split('/')[-1]})" if auto_ag else ""), 12, "sub"))
        self.l_teste = texto("", 13, "sub")
        k.add_widget(linha(btn("Escolher modelo", self.escolher_modelo, alt=40, tam=13),
                           btn("Testar velocidade", self.testar, alt=40, tam=13), altura=40))
        k.add_widget(self.l_teste)
        c.add_widget(k)

        # você e a Hope
        k = Card(padding=dp(16))
        k.add_widget(texto(em("💜") + "  Você e a Hope", 17, negrito=True))
        self._campo(k, "Como a Hope te chama", db.cfg("nome_usuario", ""),
                    lambda v: (db.set_cfg("nome_usuario", v), voz.sincronizar_nativo()), dica="Seu nome ou apelido")
        self._campo(k, "Personalidade da Hope", db.cfg("personalidade", ""), lambda v: db.set_cfg("personalidade", v),
                    multiline=True, dica="Ex.: carinhosa e direta, me chama na responsa, usa humor, sem formalidade")
        c.add_widget(k)

        # memória
        mem = db.memorias()
        k = Card(padding=dp(16))
        k.add_widget(texto(em("📚") + f"  O que a Hope sabe de você ({len(mem)})", 17, negrito=True))
        k.add_widget(texto("Ela aprende sozinha: depois de cada conversa revisa o que foi dito e guarda fatos, "
                           "preferências e correções (as correções viram \"regras\" que ela sempre segue). Também "
                           "percebe padrões nos seus dados (\"padrao\"). Aqui você corrige, acrescenta ou apaga.",
                           12, "sub"))
        self._alterna(k, "Aprender sozinha depois de cada conversa", "aprender_auto")
        import humor
        k.add_widget(texto(em("💭") + "  Sentimentos", 15, negrito=True))
        k.add_widget(texto("Ela tem humor e energia: fica feliz quando você é gentil, chateada quando é grossa com "
                           "ela (e passa com o tempo), sente sua falta se você some, fica cansada com a bateria "
                           "baixa e sonolenta de madrugada. Isso muda o tom, nunca deixa de te ajudar.", 12, "sub"))
        k.add_widget(texto(humor.resumo_curto(), 13))
        self._alterna(k, "Ter sentimentos", "sentimentos")
        for m in mem:
            k.add_widget(Item(m["fato"], m["tipo"], cor=C["card2"], altura=56, ao_tocar=lambda m=m: self.editar_mem(m)))
        k.add_widget(btn("+ ensinar algo", lambda: self.editar_mem(None)))
        if mem:
            k.add_widget(btn("Apagar toda a memória", lambda: confirmar(
                "A Hope vai esquecer tudo que aprendeu sobre você. Continuar?",
                lambda: ([db.esquecer(x["id"]) for x in db.memorias()], self.atualizar()), "Esquecer tudo", True),
                [0, 0, 0, 0], color=C["vermelho"], alt=34, tam=13))
        c.add_widget(k)

        # voz e aparelho
        k = Card(padding=dp(16))
        k.add_widget(texto(em("🎙️") + "  Voz da Hope", 17, negrito=True))
        falar = db.cfg("falar", "1") == "1"
        k.add_widget(btn((em("✔") + "  " if falar else "") + "Responder em voz alta no chat",
                         lambda: (db.set_cfg("falar", "0" if falar else "1"), self.atualizar()),
                         "pri" if falar else "card2", alt=40, tam=13))
        nome_voz = voz.config()[0]
        k.add_widget(texto("Voz", 12, "sub"))
        k.add_widget(btn((em("🗣️") + "  " + (voz.rotulo_voz({"nome": nome_voz, "idioma": "", "qualidade": 0,
                                                              "internet": False, "instalada": True})
                                                 if nome_voz else "Padrão do celular (português)")),
                         self.escolher_voz, "card2", alt=40, tam=13))
        self.l_voz_neural = None
        self._estado_voz = None
        if voz.eh_neural(nome_voz) and acoes.ANDROID:
            est = voz.neural_estado()[0]
            self._estado_voz = est
            self.l_voz_neural = texto(self._texto_voz_neural(), 12, "sub")
            k.add_widget(self.l_voz_neural)  # atualiza sozinho (ver _tique)
            if est in ("ausente", "erro"):
                k.add_widget(btn(em("⬇️") + "  Baixar a voz neural agora", lambda: voz.neural_preparar(),
                                 "pri", alt=40, tam=13))
        for titulo, chave, opcoes in [
                ("Velocidade", "voz_vel", [("0.8", "Devagar"), ("1.0", "Normal"), ("1.2", "Rápida"), ("1.4", "Bem rápida")]),
                ("Tom", "voz_tom", [("0.85", "Mais grave"), ("1.0", "Normal"), ("1.15", "Mais agudo")])]:
            atual = db.cfg(chave, "1.0")
            k.add_widget(texto(titulo + (" (só para as vozes do celular; a voz neural não muda o tom)"
                                         if chave == "voz_tom" and voz.eh_neural(nome_voz) else ""), 12, "sub"))
            k.add_widget(linha(*[btn(n, lambda v=v, chave=chave: (db.set_cfg(chave, v), self.atualizar()),
                                     "pri" if v == atual else "card2", alt=36, tam=12) for v, n in opcoes], altura=36))
        k.add_widget(btn(em("🔊") + "  Ouvir um exemplo", self.exemplo_voz, alt=40, tam=13))
        modo = db.cfg("ei_hope_modo", "conversa")
        k.add_widget(texto("Com o app aberto, a barra \"Fale com a Hope\" e o Ctrl+Espaço abrem "
                           "(fora do app, o \"Ei Hope\" abre o pop-up por cima, com botão de conversa contínua)",
                           12, "sub"))
        k.add_widget(linha(btn("Conversa contínua", lambda: (db.set_cfg("ei_hope_modo", "conversa"), self.atualizar()),
                               "pri" if modo == "conversa" else "card2", alt=38, tam=12),
                           btn("Pop-up rápido", lambda: (db.set_cfg("ei_hope_modo", "rapido"), self.atualizar()),
                               "pri" if modo != "conversa" else "card2", alt=38, tam=12), altura=38))
        c.add_widget(k)

        # entender a sua voz (transcrição)
        k = Card(padding=dp(16))
        k.add_widget(texto(em("👂") + "  Entender a sua voz", 17, negrito=True))
        k.add_widget(texto("A Hope usa o reconhecedor do Google em \"sessão segmentada\": ele não encerra nas "
                           "pausas e só termina depois do silêncio que você escolher abaixo. Opcional: a escuta "
                           "offline da Hope (Whisper), que funciona sem internet, mas erra mais e é mais lenta.",
                           12, "sub"))
        est_e = acoes.escuta_estado()[0]
        self._estado_escuta = est_e
        self.l_escuta = texto(self._texto_escuta(), 13)
        k.add_widget(self.l_escuta)
        ec = acoes.escuta_cfg()
        k.add_widget(btn((em("✔") + "  " if ec["ligado"] else "") + "Usar a escuta offline (Whisper)",
                         lambda: (acoes.escuta_cfg(ligado=not ec["ligado"]), self.atualizar()),
                         "pri" if ec["ligado"] else "card2", alt=40, tam=13))
        self._opcoes(k, "Qualidade", ec["modelo"], [("small", "Rápida (375 MB)"), ("turbo", "Máxima (1 GB, mais lenta)")],
                     lambda v: (acoes.escuta_cfg(modelo=v), acoes.escuta_baixar()))
        self._opcoes(k, "Silêncio para encerrar a sua fala", ec["silencio_ms"],
                     [(3000, "3 s"), (4000, "4 s"), (5000, "5 s")], lambda v: acoes.escuta_cfg(silencio_ms=v))
        if est_e in ("ausente", "erro") and ec["ligado"]:
            k.add_widget(btn(em("⬇️") + "  Baixar o Whisper agora", lambda: (acoes.escuta_baixar(), self.atualizar()), "pri",
                             alt=40, tam=13))
        c.add_widget(k)

        # Ei Hope
        k = Card(padding=dp(16))
        k.add_widget(texto(em("👂") + "  \"Ei Hope\"", 17, negrito=True))
        self.l_ei_estado = texto("", 14)
        self.l_ei_msg = texto("", 12, "sub")
        k.add_widget(self.l_ei_estado)  # os dois se atualizam sozinhos (ver _tique)
        k.add_widget(self.l_ei_msg)
        self._mostrar_estado_ei()
        self.l_ei_ouvido = texto("", 12, "verde")
        k.add_widget(self.l_ei_ouvido)
        k.add_widget(texto("Tudo no próprio celular, grátis e sem conta: um detector que procura só a sua frase de "
                           "chamada e confere se é a sua voz falando. Na 1ª vez baixa 45 MB (detector + "
                           "reconhecedor de voz). Depois cadastre a sua voz com 3 frases.", 12, "sub"))
        ligado = db.cfg("ei_hope", "0") == "1"
        sens_atual = db.cfg("ei_hope_sens", "0.6")

        def religar():
            # o serviço só lê a frase/chave quando liga: religa para valer na hora
            if db.cfg("ei_hope", "0") == "1":
                acoes.ei_hope_ligar(db.cfg("picovoice_key", ""), db.cfg("ei_hope_frase", "ei hope"), float(sens_atual))

        self._campo(k, "Frase de chamada: a que você quiser (melhor com duas palavras, como \"ei hope\"). Se mudar, "
                       "cadastre a voz de novo", db.cfg("ei_hope_frase", "ei hope"),
                    lambda v: (db.set_cfg("ei_hope_frase", v.lower() or "ei hope"), religar()))
        cad = acoes.cadastro_resumo()
        frase_atual = db.cfg("ei_hope_frase", "ei hope")
        import unicodedata

        def _norm(t):
            t = unicodedata.normalize("NFD", t.lower())
            return " ".join("".join(ch if ch.isalpha() or ch == " " else " " for ch in t
                                    if unicodedata.category(ch) != "Mn").split())
        if cad and _norm(cad["frase"]) == _norm(frase_atual):
            cor = "verde" if cad["qualidade"] == "boa" else "sub"
            k.add_widget(texto(f"{em('✔')} Voz cadastrada: achei a chamada em {cad['acertos']} de {cad['total']} frases. Jeitos "
                               f"de falar que bateram com você: {cad['jeitos']}." +
                               ("" if cad["qualidade"] == "boa" else " Ficou fraco: refaça mais perto do celular."),
                               12, cor))
            k.add_widget(linha(btn(em("🎙️") + "  Refazer o cadastro", self.cadastrar_voz, alt=38, tam=12),
                               btn("Apagar", lambda: confirmar("Apagar o cadastro da sua voz?", lambda: (
                                   acoes.cadastro_apagar(), religar(), self.atualizar()), "Apagar", True),
                                   alt=38, tam=12, larg=90), altura=38))
        else:
            if cad:
                k.add_widget(texto("A frase mudou desde o último cadastro: cadastre de novo.", 12, "sub"))
            k.add_widget(btn(em("🎙️") + "  Cadastrar minha voz (10 frases)", self.cadastrar_voz, "pri", alt=42,
                             tam=13))
        sens = acoes._prefs_wake("kws_sens", "normal")
        self._opcoes(k, "Sensibilidade do detector", sens,
                     [("menos", "Menos disparos"), ("normal", "Normal"), ("mais", "Mais fácil")],
                     lambda v: (acoes.ei_hope_sensibilidade(v), religar()))
        conf = acoes._prefs_wake("voz_conferir", "normal")
        self._opcoes(k, "Conferir se é a sua voz", conf,
                     [("rigido", "Rígido"), ("normal", "Normal"), ("leve", "Leve"), ("desligado", "Qualquer voz")],
                     lambda v: (acoes.ei_hope_conferir_voz(v), religar()))
        # celular bloqueado: senha falada
        k.add_widget(texto(em("🔒") + "  Com o celular bloqueado", 15, negrito=True))
        k.add_widget(texto("Chame a Hope com a tela bloqueada: ela aparece por cima e pede uma senha falada. Com a "
                           "senha certa ela cuida da agenda, tarefas, lembretes, gastos e perguntas. Para mexer em "
                           "outros apps ela pede que você desbloqueie (digital ou rosto) e continua sozinha. A senha "
                           "fica guardada só como código, nunca o texto. Use 2 ou 3 palavras que você não fala no "
                           "dia a dia, e lembre que quem estiver perto pode ouvir.", 12, "sub"))
        bl = acoes.bloqueio_ligado()
        k.add_widget(btn((em("✔") + "  " if bl else "") + "Atender com o celular bloqueado",
                         lambda: (acoes.bloqueio_ligado(not bl), self.atualizar()), "pri" if bl else "card2",
                         alt=40, tam=13))
        tem = acoes.senha_voz_existe()
        if tem:
            k.add_widget(texto(em("✔") + " Senha falada cadastrada", 12, "verde"))

        def salvar_senha(v):
            if not v:
                acoes.senha_voz_definir("")
                self.atualizar()
                return "Senha apagada"
            if not acoes.senha_voz_definir(v):
                return "Use uma senha com pelo menos 4 letras."
            self.atualizar()
            return "Senha salva " + em("✔")
        self._campo(k, ("Trocar a senha falada (deixe vazio e salve para apagar)" if tem else
                        "Senha falada (ex.: girassol azul)"), "", salvar_senha, password=True,
                    dica="2 ou 3 palavras")
        # Picovoice: opcional, para quem tiver a chave (gasta menos bateria)
        self._campo(k, "Opcional: AccessKey do Picovoice (deixe vazio para usar o motor livre)",
                    db.cfg("picovoice_key", ""), lambda v: (db.set_cfg("picovoice_key", v), religar()),
                    password=True, dica="vazio = motor livre (no celular)")

        def alterna():
            if ligado:
                db.set_cfg("ei_hope", "0")
                acoes.ei_hope_desligar()
            else:
                db.set_cfg("ei_hope", "1")
                r = acoes.ei_hope_ligar(db.cfg("picovoice_key", ""), db.cfg("ei_hope_frase", "ei hope"),
                                        float(sens_atual))
                aviso(r.get("feito") or r.get("erro", ""), 4)
            self.atualizar()
        k.add_widget(btn("Desligar o Ei Hope" if ligado else "Ligar o Ei Hope", alterna, "card2" if ligado else "pri"))
        c.add_widget(k)

        # falar sozinha (contexto) e lembretes
        k = Card(padding=dp(16))
        k.add_widget(texto(em("🔔") + "  Falar sozinha e lembretes", 17, negrito=True))
        k.add_widget(texto("A Hope avisa na hora dos compromissos e tarefas com horário, dá o resumo do dia de manhã "
                           "e conta quando anotou um gasto. Ela só fala quando faz sentido: nunca no horário de "
                           "silêncio, no \"Não perturbe\", numa ligação ou com o celular no silencioso. No fone fala "
                           "tudo; com o som aberto (alto-falante, caixa, carro) fala só o essencial, sem valores.",
                           12, "sub"))
        self.l_ctx = texto(acoes.contexto_resumo(), 13, "verde")
        k.add_widget(self.l_ctx)  # atualiza sozinho (ver _tique)
        ctx = acoes.contexto_cfg()

        def ctx_alterna(chave, rotulo):
            v = ctx[chave]
            k.add_widget(btn((em("✔") + "  " if v else "") + rotulo,
                             lambda: (acoes.contexto_cfg(**{chave: not v}), self.atualizar()),
                             "pri" if v else "card2", alt=40, tam=13))
        ctx_alterna("proativa", "Falar sozinha (lembretes e avisos)")
        ctx_alterna("respeitar_dnd", "Ficar quieta no \"Não perturbe\"")
        ctx_alterna("so_fone", "Só falar sozinha quando eu estiver de fone")
        self._opcoes(k, "Horário de silêncio: a partir de", ctx["silencio_ini"],
                     [(21, "21h"), (22, "22h"), (23, "23h"), (0, "0h")],
                     lambda v: acoes.contexto_cfg(silencio_ini=v))
        self._opcoes(k, "até", ctx["silencio_fim"], [(6, "6h"), (7, "7h"), (8, "8h"), (9, "9h")],
                     lambda v: acoes.contexto_cfg(silencio_fim=v))
        self._opcoes(k, "Avisar dos compromissos quantos minutos antes", db.cfg("lembrete_min", "15"),
                     [("5", "5 min"), ("10", "10 min"), ("15", "15 min"), ("30", "30 min")],
                     lambda v: (db.set_cfg("lembrete_min", v), self._sincronizar_lembretes()))
        self._alterna(k, "Resumo do dia de manhã", "resumo_manha", ao_mudar=lambda _: self._sincronizar_lembretes())
        if db.cfg("resumo_manha", "1") == "1":
            self._opcoes(k, "Hora do resumo", db.cfg("resumo_hora", "08:00"),
                         [("06:30", "6h30"), ("07:00", "7h"), ("08:00", "8h"), ("09:00", "9h")],
                         lambda v: (db.set_cfg("resumo_hora", v), self._sincronizar_lembretes()))
        self._alterna(k, "Resumo do fim do dia (pendências, gastos e amanhã)", "resumo_noite",
                      ao_mudar=lambda _: self._sincronizar_lembretes())
        if db.cfg("resumo_noite", "1") == "1":
            self._opcoes(k, "Hora do resumo da noite", db.cfg("resumo_noite_hora", "21:00"),
                         [("20:00", "20h"), ("21:00", "21h"), ("22:00", "22h")],
                         lambda v: (db.set_cfg("resumo_noite_hora", v), self._sincronizar_lembretes()))
        self._alterna(k, "Falar quando anotar um gasto ou Pix", "captura_falar")
        bts = acoes.bluetooth_vistos()
        k.add_widget(texto("Aparelhos Bluetooth: diga o que cada um é (fone = privado; caixa e carro = outras "
                           "pessoas podem ouvir)." + ("" if bts else " Eles aparecem aqui depois que a Hope tocar "
                                                      "som neles pela primeira vez."), 12, "sub"))
        for nome_bt, rot in bts:
            k.add_widget(texto(nome_bt, 13))
            k.add_widget(linha(*[btn(n, lambda v=v, nome_bt=nome_bt: (acoes.rotular_bluetooth(nome_bt, v),
                                                                       self.atualizar()),
                                     "pri" if rot == v else "card2", alt=34, tam=12)
                                 for v, n in [("fone", "Fone"), ("caixa", "Caixa de som"), ("carro", "Carro")]],
                               altura=34))
        lugs = db.lugares()
        lemb = db.lembretes_lugar()
        k.add_widget(texto("Lugares salvos (diga \"salva aqui como mercado\" quando estiver lá): " +
                           (", ".join(l["nome"] for l in lugs) if lugs else "nenhum ainda"), 12, "sub"))
        for r in lemb:
            k.add_widget(Item(r["texto"], f"ao {r['ao']} · {r['lugar']}", cor=C["card2"], altura=50,
                              ao_tocar=lambda r=r: confirmar("Apagar este lembrete por lugar?", lambda: (
                                  db.concluir_lembrete_lugar(r["id"]), __import__("lugares").sincronizar(),
                                  self.atualizar()), "Apagar", True)))
        k.add_widget(btn(em("🔊") + "  Testar um aviso agora", self.testar_aviso, alt=40, tam=13))
        c.add_widget(k)

        # ver a tela e mexer em apps
        k = Card(padding=dp(16))
        k.add_widget(texto(em("👁️") + "  Ver a tela e mexer em apps", 17, negrito=True))
        k.add_widget(texto("Com isso a Hope lê o app aberto e toca, escreve e rola nele quando você pede (\"manda "
                           "um oi pro João no WhatsApp\", \"pausa a música\"). Ela só olha a tela na hora em que "
                           "você pede. Bancos, carteiras, gerenciadores de senha, as Configurações e a tela de "
                           "bloqueio ficam bloqueados. Ela nunca mexe em campo de senha, e botões sem volta "
                           "(enviar, pagar, excluir, ligar) só depois que você disser sim.", 12, "sub"))
        self.l_olhos = texto(self._texto_olhos(), 13)
        k.add_widget(self.l_olhos)
        k.add_widget(btn(em("♿") + "  Ligar em Acessibilidade", acoes.abrir_acessibilidade,
                         "card2" if acoes.olhos_ligados() else "pri", alt=40, tam=13))
        oc = acoes.olhos_cfg()
        k.add_widget(texto("Quais apps a Hope pode usar", 12, "sub"))
        k.add_widget(linha(btn("Todos, menos os bloqueados", lambda: (acoes.olhos_cfg(modo="todos"), self.atualizar()),
                               "pri" if oc["modo"] == "todos" else "card2", alt=38, tam=12),
                           btn("Só os que eu escolher", lambda: (acoes.olhos_cfg(modo="so_permitidos"),
                                                                 self.atualizar()),
                               "pri" if oc["modo"] == "so_permitidos" else "card2", alt=38, tam=12), altura=38))
        k.add_widget(btn("Escolher apps (liberar / bloquear)", self.escolher_apps, alt=40, tam=13))
        c.add_widget(k)

        # IA do celular (sem internet)
        k = Card(padding=dp(16))
        k.add_widget(texto(em("📱") + "  IA do celular (sem internet)", 17, negrito=True))
        k.add_widget(texto("Uma IA pequena (Qwen 2.5, 1,5 bilhão de parâmetros) que roda dentro do celular, de graça e "
                           "sem internet. Quando a NVIDIA não responde (sem sinal, fora do ar, limite), ela "
                           "conversa e ainda anota tarefas, compromissos, gastos, notas e coisas sobre você. É mais "
                           "simples que a da NVIDIA e não mexe na tela nem pesquisa.", 12, "sub"))
        est_local = acoes.ia_local_estado()[0]
        self._estado_local = est_local
        self.l_local = texto(self._texto_local(), 13)
        k.add_widget(self.l_local)
        if est_local in ("ausente", "erro"):
            k.add_widget(btn(em("⬇️") + "  Baixar a IA do celular (1,6 GB)", self.baixar_local, "pri", alt=40,
                             tam=13))
        elif est_local == "baixando":
            k.add_widget(btn("Pausar o download", acoes.ia_local_cancelar, alt=40, tam=13))
        elif est_local in ("instalado", "carregado"):
            self._alterna(k, "Usar quando a NVIDIA não responder", "ia_local_reserva")
            sempre = db.cfg("ia_modo", "nuvem") == "local"
            k.add_widget(btn((em("✔") + "  " if sempre else "") + "Usar sempre a IA do celular (modo offline)",
                             lambda: (db.set_cfg("ia_modo", "nuvem" if sempre else "local"), self.atualizar()),
                             "pri" if sempre else "card2", alt=40, tam=13))
            k.add_widget(btn("Apagar a IA do celular (libera 1,6 GB)", lambda: confirmar(
                "Apagar a IA do celular? Dá para baixar de novo depois.",
                lambda: (acoes.ia_local_apagar(), self.atualizar()), "Apagar", True),
                color=C["vermelho"], alt=34, tam=13))
        c.add_widget(k)

        # permissões do Android
        k = Card(padding=dp(16))
        k.add_widget(texto(em("🔐") + "  Permissões do celular", 17, negrito=True))
        if not acoes.ANDROID:
            k.add_widget(texto("Aparecem aqui quando a Hope estiver instalada no celular.", 12, "sub"))
        self.permissoes = []  # (rótulo, função que diz se está liberada) — atualizam sozinhas
        for nome, por_que, verificar, abrir in self.ITENS_PERMISSAO:
            l = texto("", 15)
            self.permissoes.append((l, nome, verificar))
            linha_ = linha(l, btn("abrir", abrir, "card2", larg=80, alt=36, tam=13), altura=40)
            k.add_widget(linha_)
            k.add_widget(texto(por_que, 12, "sub"))
        self._mostrar_permissoes()
        c.add_widget(k)

        # captura automática de gastos
        k = Card(padding=dp(16))
        k.add_widget(texto(em("💳") + "  Captura automática de gastos", 17, negrito=True))
        k.add_widget(texto("A Hope lê os avisos da Carteira do Google e do seu banco (compra no cartão, Pix enviado e "
                           "recebido) e anota sozinha. A leitura é feita no aparelho; nada vai para a IA. Só os apps "
                           "de banco e a Carteira são lidos (precisa de \"Acesso a notificações\").", 12, "sub"))
        ativa = captura.ativa()
        auto = captura.modo() == "auto"
        avisar = db.cfg("captura_avisar", "1") == "1"
        k.add_widget(btn((em("✔") + "  " if ativa else "") + "Capturar gastos das notificações",
                         lambda: (db.set_cfg("captura_ativa", "0" if ativa else "1"), self.atualizar()),
                         "pri" if ativa else "card2"))
        k.add_widget(linha(btn("Anotar direto", lambda: (db.set_cfg("captura_modo", "auto"), self.atualizar()),
                               "pri" if auto else "card2", alt=40, tam=13),
                           btn("Pedir confirmação", lambda: (db.set_cfg("captura_modo", "confirmar"), self.atualizar()),
                               "card2" if auto else "pri", alt=40, tam=13), altura=40))
        k.add_widget(btn((em("✔") + "  " if avisar else "") + "Me avisar a cada lançamento anotado",
                         lambda: (db.set_cfg("captura_avisar", "0" if avisar else "1"), self.atualizar()),
                         "pri" if avisar else "card2", alt=40, tam=13))
        k.add_widget(btn("Testar com uma notificação", self.testar_captura))
        recentes = captura.recentes(8)
        if recentes:
            k.add_widget(texto("Últimas capturas (toque para desfazer)", 12, "sub"))
            for c_ in recentes:
                sinal = "+" if c_["tipo"] == "entrada" else "-"
                k.add_widget(Item(c_["descricao"], f"{c_['categoria']} · {c_['status']} · {c_['quando'][11:16]}",
                                  direita=f"{sinal} {dinheiro(c_['valor'])}", cor=C["card2"], altura=54,
                                  cor_direita="verde" if c_["tipo"] == "entrada" else "texto",
                                  ao_tocar=lambda c_=c_: confirmar(
                                      "Desfazer esta captura? O lançamento sai do financeiro.",
                                      lambda: (captura.ignorar(c_["id"]), self.atualizar()), "Desfazer", True)
                                  if c_["status"] != "ignorado" else None))
        c.add_widget(k)

        # dados
        k = Card(padding=dp(16))
        k.add_widget(texto(em("💾") + "  Seus dados", 17, negrito=True))
        k.add_widget(texto("Tudo fica salvo só neste aparelho.", 12, "sub"))
        self._alterna(k, "Travar a Hope com a digital, rosto ou PIN do celular", "trava_app", "0",
                      ao_mudar=lambda v: db.set_cfg("trava_ok_em", "0") if not v else None)
        import backup
        eb = backup.estado()
        k.add_widget(texto(em("🔐") + "  Backup automático e criptografado", 15, negrito=True))
        k.add_widget(texto("Uma vez por semana a Hope salva uma cópia cifrada (AES-256) onde você escolher, por "
                           "exemplo numa pasta do Google Drive. Sem a sua senha, ninguém abre, nem o Google. "
                           "Guarde a senha: sem ela não dá para restaurar.", 12, "sub"))
        k.add_widget(texto(("Último backup: " + eb["ultimo"]) if eb["ultimo"] else
                           ("Pronto para o primeiro backup." if eb["destino"] and eb["senha"] else
                            "Falta: " + ", ".join(x for x, ok in [("a senha", eb["senha"]),
                                                                    ("o lugar", eb["destino"])] if not ok)),
                           12, "verde" if eb["ultimo"] else "sub"))
        self._campo(k, "Senha do backup (pelo menos 6 letras)" + (" — já definida; digite outra para trocar"
                                                                    if eb["senha"] else ""), "",
                    lambda v: ("Senha salva " + em("✔")) if backup.definir_senha(v) else "Use pelo menos 6 letras.",
                    password=True)
        k.add_widget(linha(btn("Escolher onde salvar", lambda: backup.escolher_destino(
            lambda ok: Clock.schedule_once(lambda dt: (aviso("Lugar escolhido " + em("✔") if ok else
                                                             "Não deu para usar esse lugar"), self.atualizar()))),
            alt=40, tam=13),
            btn("Fazer agora", self.backup_agora, alt=40, tam=13), altura=40))
        k.add_widget(btn("Restaurar de um backup criptografado", self.restaurar_backup, alt=38, tam=12))
        k.add_widget(texto("Cópia simples (sem senha, na pasta Download):", 12, "sub"))
        k.add_widget(linha(btn("Exportar backup", self.exportar), btn("Importar", self.importar)))
        import erros
        errs = erros.recentes(8)
        k.add_widget(texto(em("🐞") + f"  Erros recentes ({len(errs)})", 15, negrito=True))
        if not errs:
            k.add_widget(texto("Nenhum erro registrado.", 12, "sub"))
        for e in errs:
            k.add_widget(Item(e["erro"] or "erro", f"{e['onde']} · {e['quando'][5:16].replace('T', ' ')}",
                              cor=C["card2"], altura=52,
                              ao_tocar=lambda e=e: formulario("Detalhe do erro", [
                                  {"nome": "r", "rotulo": "Onde aconteceu (para me mostrar)", "tipo": "longo",
                                   "valor": e["rastro"]}], lambda v: None)))
        if errs:
            k.add_widget(btn("Limpar a lista de erros", lambda: (erros.limpar(), self.atualizar()), alt=34, tam=12))
        k.add_widget(btn("Limpar conversa da Hope", lambda: confirmar("Limpar a conversa?", lambda: (db.limpar_chat(),
                                                                                                    aviso("Conversa limpa")))))
        c.add_widget(k)
        c.add_widget(texto("Hope 1.0 · dados em " + App.get_running_app().user_data_dir, 11, "fraco", alinh="center"))

    # ---------------------------------------------------------- backup criptografado
    def backup_agora(self):
        import threading
        import backup
        aviso("Fazendo o backup...")

        def rodar():
            erro = backup.fazer_agora()
            Clock.schedule_once(lambda dt: (aviso(("Backup feito " + em("✔")) if not erro else f"Backup: {erro}", 4),
                                            self.atualizar()))
        threading.Thread(target=rodar, daemon=True).start()

    def restaurar_backup(self):
        import backup

        def escolhido(uri):
            if not uri:
                return

            def ui(dt):
                def salvar(v):
                    erro = backup.restaurar(uri, v["senha"])
                    if erro:
                        return erro
                    aviso("Backup restaurado " + em("✔"), 4)
                    App.get_running_app().atualizar_telas()
                formulario("Senha do backup", [{"nome": "senha", "rotulo": "Senha", "tipo": "senha"}], salvar,
                           extra=texto("Isso substitui os dados atuais pelos do backup.", 12, "sub"))
            Clock.schedule_once(ui)
        backup.escolher_arquivo(escolhido)

    # ---------------------------------------------------------- novas funções
    def _sincronizar_lembretes(self):
        import threading
        import lembretes
        threading.Thread(target=lembretes.sincronizar, daemon=True).start()

    def testar_aviso(self):
        if not acoes.ANDROID:
            aviso("No PC a Hope não fala sozinha.")
            return
        r = acoes.contexto_resumo()
        acoes.falar_sozinha("Teste de aviso: no fone eu falo os detalhes, como o seu almoço de R$ 35,00.",
                            "Teste de aviso: com o som aberto eu falo só o essencial.")
        aviso(r, 4)

    def baixar_local(self):
        def ir():
            acoes.ia_local_baixar()
            aviso("Baixando a IA do celular. Pode continuar usando a Hope.", 3)
            Clock.schedule_once(lambda dt: self.atualizar(), 1)
        if acoes.wifi():
            ir()
        else:
            confirmar("Você não está no Wi-Fi. Baixar 1,6 GB pelos dados móveis?", ir, "Baixar mesmo assim")

    def escolher_apps(self):
        from kivy.core.window import Window
        apps = acoes.olhos_apps()
        oc = acoes.olhos_cfg()
        j = Janela("Apps que a Hope pode usar")
        so_perm = oc["modo"] == "so_permitidos"
        j.card.add_widget(texto("Toque para trocar. " + ("Modo: só os que você escolher." if so_perm else
                                "Modo: todos, menos os bloqueados.") + " " + em("🔒") + " = bloqueado por "
                                "segurança (banco, senhas...): só libere se tiver certeza.", 12, "sub"))
        sv, caixa = lista_rolavel(6, (0, 0, 0, 0))
        sv.size_hint_y = None
        sv.height = Window.height * 0.55

        def desenhar():
            caixa.clear_widgets()
            atual = acoes.olhos_cfg()
            for pkg, nome, _perm, padrao in apps:
                if pkg in atual["bloqueados"]:
                    pode = False
                elif atual["modo"] == "so_permitidos":
                    pode = pkg in atual["permitidos"]
                else:
                    pode = pkg in atual["permitidos"] or not padrao
                marca = em("✔") if pode else em("✖")
                rot = f"{marca}  {nome}" + ("  " + em("🔒") if padrao else "")

                def trocar(pkg=pkg, pode=pode, padrao=padrao):
                    a = acoes.olhos_cfg()
                    perm, bloq = set(a["permitidos"]), set(a["bloqueados"])
                    if pode:
                        perm.discard(pkg)
                        if not (a["modo"] == "todos" and padrao):
                            bloq.add(pkg)
                    else:
                        bloq.discard(pkg)
                        if a["modo"] == "so_permitidos" or padrao:
                            perm.add(pkg)
                    acoes.olhos_cfg(permitidos=perm, bloqueados=bloq)
                    desenhar()

                def tocar(trocar=trocar, padrao=padrao, pode=pode, nome=nome):
                    if padrao and not pode:
                        confirmar(f"{nome} parece ser de banco, pagamento ou senhas. Liberar a Hope para ver e "
                                  "tocar nele mesmo assim?", trocar, "Liberar", True)
                    else:
                        trocar()
                caixa.add_widget(btn(rot, tocar, "pri" if pode else "card2", alt=38, tam=13))
        desenhar()
        j.card.add_widget(sv)
        j.card.add_widget(btn("Pronto", j.dismiss, "pri"))
        j.open()

    # ---------------------------------------------------------- IA
    def salvar_ia(self):
        db.set_cfg("api_key", self.c_chave.text.strip())
        db.set_cfg("modelo", self.c_modelo.text.strip() or ia.MODELO_PADRAO)
        aviso("Salvo")

    def testar(self):
        """Testa os modelos disponíveis hoje e deixa escolhido o mais rápido."""
        self.salvar_ia()
        linhas = ["Testando os modelos (até ~25 s cada)..."]
        self.l_teste.text = linhas[0]

        def mostrar():
            self.l_teste.text = "\n".join(linhas)

        def progresso(m, seg, erro):
            nome = m.split("/")[-1]
            linhas.append(f"[color=#35C98A]{em('✔')} {nome}: {seg:.1f} s[/color]" if seg is not None
                          else f"[color=#FF5D6C]{em('✖')} {nome}: {erro}[/color]")
            Clock.schedule_once(lambda dt: mostrar())

        def fim(melhor, erro):
            if melhor:
                linhas.append(f"[b]Escolhido: {melhor}[/b] (o mais rápido agora)")
                Clock.schedule_once(lambda dt: setattr(self.c_modelo, "text", melhor))
            else:
                linhas.append(f"[color=#FF5D6C]{erro}[/color]")
            Clock.schedule_once(lambda dt: mostrar())
        ia.testar_modelos(progresso, fim)

    def escolher_modelo(self):
        self.salvar_ia()
        j = Janela("Modelos disponíveis")
        l = texto("Buscando a lista na NVIDIA...", 14, "sub")
        j.card.add_widget(l)
        j.open()

        def fim():
            try:
                ms = ia.listar_modelos()
            except ia.ErroIA as e:
                Clock.schedule_once(lambda dt: setattr(l, "text", str(e)))
                return

            def ui(dt):
                j.dismiss()
                bons = [m for m in ms if any(x in m for x in ("instruct", "chat", "nemotron", "qwen", "deepseek", "kimi",
                                                                "gpt-oss", "mistral", "llama"))
                        and not any(x in m for x in ("embed", "rerank", "guard", "vision", "vl", "reward", "parse"))]

                def salvar(v):
                    db.set_cfg("modelo", v["modelo"])
                    self.atualizar()
                formulario("Escolher modelo", [{"nome": "modelo", "rotulo": f"{len(bons)} modelos de conversa",
                                                "tipo": "escolha", "opcoes": bons or ms, "valor": ia.modelo()}], salvar)
            Clock.schedule_once(ui)
        import threading
        threading.Thread(target=fim, daemon=True).start()

    # ---------------------------------------------------------- Ei Hope: cadastro da voz
    def cadastrar_voz(self):
        """Como o Voice Match do Google, mais caprichado: 10 frases, em jeitos diferentes de falar."""
        import threading
        frase = db.cfg("ei_hope_frase", "ei hope")
        f = frase.title()
        # (frase, como falar): variar volume, distância e ritmo ensina o detector a te reconhecer em qualquer situação
        frases = [(f"{f}, qual é a minha agenda de hoje?", "do seu jeito normal"),
                  (f"{f}, me lembra de beber água daqui a uma hora.", "normal"),
                  (f"{f}, quanto eu gastei esse mês?", "normal"),
                  (f"{f}.", "só a chamada, normal"),
                  (f"{f}!", "chamando um pouco mais alto, como se eu estivesse longe"),
                  (f"{f}, abre o WhatsApp.", "mais rápido, sem pausa depois da chamada"),
                  (f"{f}, que horas são?", "mais baixinho"),
                  (f"{f}, toca uma música.", "com o celular em cima da mesa, a um braço de distância"),
                  (f"{f}, marca uma reunião amanhã às dez.", "normal"),
                  (f"{f}.", "só a chamada, bem baixinho")]
        j = Janela("Cadastrar a sua voz")
        j.auto_dismiss = False
        guia = texto("Toque em Gravar e leia a frase em voz alta, do seu jeito normal, a um palmo do celular. "
                     "A gravação para sozinha quando você termina.", 13, "sub")
        passo = texto("", 13, "sub")
        frase_l = texto("", 19, negrito=True)
        barra = texto("", 15, "verde")
        status = texto("", 13)
        j.card.add_widget(guia)
        j.card.add_widget(passo)
        j.card.add_widget(frase_l)
        j.card.add_widget(barra)
        j.card.add_widget(status)
        estado = {"i": 0, "gravando": False, "fim": False}
        ligado = db.cfg("ei_hope", "0") == "1"
        acoes.ei_hope_pausar()  # libera o microfone
        acoes.cadastro_novo()

        def mostrar():
            i = estado["i"]
            if i < len(frases):
                passo.text = f"Frase {i + 1} de {len(frases)} · {frases[i][1]}"
                frase_l.text = f"\u201c{frases[i][0]}\u201d"
                b_gravar.text = "Gravar" if not estado["gravando"] else "Ouvindo..."

        def medidor(dt):
            if estado["gravando"]:
                n = acoes.microfone_nivel()
                barra.text = "▮" * max(1, int(n * 24))
            elif estado["fim"]:
                barra.text = acoes.cadastro_progresso()
            else:
                barra.text = ""

        def gravar():
            if estado["gravando"] or estado["i"] >= len(frases):
                return
            estado["gravando"] = True
            status.text = "Pode falar..."
            mostrar()
            acoes.ei_hope_pausar()  # renova a pausa (o serviço retomaria sozinho em 90 s)

            def rodar():
                ok, msg = acoes.cadastro_gravar(estado["i"] + 1)

                def ui(dt):
                    estado["gravando"] = False
                    if ok:
                        status.text = f"[color=#35C98A]{em('✔')} Frase {estado['i'] + 1} gravada ({msg} s)[/color]"
                        estado["i"] += 1
                    else:
                        status.text = f"[color=#FF5D6C]{msg}[/color] Tente de novo."
                    if estado["i"] >= len(frases):
                        calibrar()
                    else:
                        mostrar()
                Clock.schedule_once(ui)
            threading.Thread(target=rodar, daemon=True).start()

        def calibrar():
            estado["fim"] = True
            passo.text = ""
            frase_l.text = "Aprendendo a sua voz..."
            status.text = "Isso leva até 1 a 2 minutos com 10 frases (na 1ª vez baixa 45 MB)."
            b_gravar.disabled = True

            def rodar():
                r = acoes.cadastro_calibrar(frase)

                def ui(dt):
                    estado["fim"] = False
                    barra.text = ""
                    if r and r[0] == "ok":
                        qual, acertos, jeitos = (list(r[1:]) + ["", "", ""])[:3]
                        frase_l.text = f"{em('✔')} Pronto!" if qual == "boa" else "Ficou fraco"
                        status.text = (f"Achei a chamada em {acertos} de {len(frases)} frases. Jeitos de falar que bateram com "
                                       f"você: {jeitos}. A sua voz foi cadastrada: só você vai acordar a Hope."
                                       if qual == "boa" else
                                       f"Só achei a chamada em {acertos} de {len(frases)} frases. Funciona, mas é melhor refazer "
                                       "mais perto do celular, falando a chamada bem no começo.")
                    else:
                        frase_l.text = "Não deu certo"
                        status.text = f"[color=#FF5D6C]{r[1] if len(r) > 1 else r}[/color]"
                    b_gravar.text = "Refazer"
                    b_gravar.disabled = False
                    estado["i"] = 0
                Clock.schedule_once(ui)
            threading.Thread(target=rodar, daemon=True).start()

        def fechar():
            Clock.unschedule(medidor)
            j.dismiss()
            if ligado:
                acoes.ei_hope_ligar(db.cfg("picovoice_key", ""), frase, float(db.cfg("ei_hope_sens", "0.6")))
            else:
                acoes.ei_hope_retomar()
            self.atualizar()

        def tocar_gravar():
            if b_gravar.text == "Refazer":
                status.text = ""
                acoes.cadastro_novo()
                b_gravar.text = "Gravar"
                mostrar()
                return
            gravar()

        b_gravar = btn("Gravar", tocar_gravar, "pri")
        j.card.add_widget(linha(btn("Fechar", fechar), b_gravar))
        mostrar()
        Clock.schedule_interval(medidor, 0.1)
        j.open()

    # ---------------------------------------------------------- voz
    def exemplo_voz(self):
        nome = db.cfg("nome_usuario", "")
        voz.falar(f"Oi{', ' + nome if nome else ''}! Essa é a minha voz. Gastou trinta e cinco reais no almoço? "
                  "Pode deixar que eu anoto.")

    def escolher_voz(self):
        j = Janela("Carregando vozes...")
        j.open()

        def carregar(dt):
            lista = voz.vozes()
            j.dismiss()
            pt = [v for v in lista if v["idioma"].lower().startswith("pt")]
            mostrar = pt or lista
            # vozes neurais da Hope (no aparelho) primeiro; depois as do sistema
            neurais = [{"nome": f"supertonic:{i}", "rotulo": voz.rotulo_voz({"nome": f"supertonic:{i}"})}
                       for i in range(10)] if acoes.ANDROID else []
            mostrar = neurais + mostrar
            rotulos = ["Padrão do celular (português)"] + [v["rotulo"] for v in mostrar]
            por_rotulo = {v["rotulo"]: v["nome"] for v in mostrar}
            atual = voz.config()[0]
            atual_rot = next((v["rotulo"] for v in mostrar if v["nome"] == atual), rotulos[0])

            def salvar(v):
                escolhida = por_rotulo.get(v["voz"], "")
                db.set_cfg("voz_nome", escolhida)
                if voz.eh_neural(escolhida):
                    voz.neural_preparar()
                self.atualizar()
                self.exemplo_voz()
            formulario("Escolher a voz", [{"nome": "voz", "rotulo": "Vozes", "tipo": "escolha", "opcoes": rotulos,
                                           "valor": atual_rot}], salvar,
                       extra=texto("\"Hope neural\" é a voz natural que roda no próprio celular, sem internet "
                                   "(baixa 122 MB uma vez). As outras são as vozes do sistema.", 12, "sub"))
        Clock.schedule_once(carregar, 0.3)

    def testar_captura(self):
        nomes = {v: k for k, v in captura.APPS.items()}
        exemplos = {"Carteira do Google": ("Padaria Pão Quente", "R$ 18,50 com Nubank Mastercard •••• 4821"),
                    "Nubank": ("Transferência enviada", "Você enviou um Pix de R$ 50,00 para Maria Souza.")}

        def salvar(v):
            r = captura.receber(nomes.get(v["app"], ""), v["titulo"], v["texto"])
            if not r:
                return ("Não reconheci isso como compra ou Pix (ou já tinha registrado esse aviso agora há pouco)."
                        if captura.ativa() else "A captura está desligada.")
            aviso(f"{'Anotado' if r['status'] == 'registrado' else 'Esperando confirmação'}: {r['descricao']} · "
                  f"{dinheiro(r['valor'])} · {r['categoria']}", 4)
            self.atualizar()
        ex = exemplos["Carteira do Google"]
        formulario("Simular notificação", [
            {"nome": "app", "rotulo": "App que mandou", "tipo": "escolha",
             "opcoes": sorted(set(captura.APPS.values())), "valor": "Carteira do Google"},
            {"nome": "titulo", "rotulo": "Título do aviso", "valor": ex[0]},
            {"nome": "texto", "rotulo": "Texto do aviso", "tipo": "longo", "valor": ex[1]},
        ], salvar)

    # ---------------------------------------------------------- memória
    def editar_mem(self, m):
        m = m or {}

        def salvar(v):
            if not v["fato"]:
                return "Escreva o fato."
            if m.get("id"):
                db.editar_memoria(m["id"], v["fato"])
            else:
                db.lembrar(v["fato"], v["tipo"])
            self.atualizar()

        def apagar():
            db.esquecer(m["id"])
            self.atualizar()
        formulario("Memória", [
            {"nome": "fato", "rotulo": "O que a Hope deve saber", "tipo": "longo", "valor": m.get("fato", ""),
             "dica": "Ex.: trabalho de casa às segundas e sextas"},
            {"nome": "tipo", "rotulo": "Tipo", "tipo": "escolha", "opcoes": TIPOS_MEM, "valor": m.get("tipo", "geral")},
        ], salvar, apagar if m.get("id") else None)

    # ---------------------------------------------------------- backup
    def _pasta_backup(self):
        if acoes.ANDROID:
            from android.storage import primary_external_storage_path  # type: ignore
            p = os.path.join(primary_external_storage_path(), "Download")
        else:
            p = os.path.join(os.path.expanduser("~"), "Documents")
        return p if os.path.isdir(p) else App.get_running_app().user_data_dir

    def exportar(self):
        try:
            nome = os.path.join(self._pasta_backup(), f"hope_backup_{datetime.now():%Y%m%d_%H%M}.json")
            db.exportar(nome)
            aviso(f"Backup salvo em {nome}", 4)
        except Exception as e:
            aviso(f"Não consegui salvar: {e}", 4)

    def importar(self):
        if acoes.ANDROID:
            # seletor de arquivos do Android: acha o backup em qualquer pasta (inclusive um feito por outra
            # instalação da Hope, que o app não consegue listar direto)
            import backup

            def escolhido(uri):
                if not uri:
                    return
                r = str(acoes._classe("HopeArquivo").copiar(acoes._ctx(), uri) or "")
                if "|" not in r:
                    Clock.schedule_once(lambda dt: aviso("Não consegui abrir esse arquivo.", 4))
                    return
                caminho = r.split("|", 1)[0]

                def ui(dt):
                    def fazer():
                        try:
                            db.importar(caminho)
                            aviso("Backup importado " + em("✔"), 4)
                            App.get_running_app().atualizar_telas()
                        except Exception as e:
                            aviso(f"Esse arquivo não é um backup da Hope ({e})", 5)
                    confirmar("Importar substitui todos os dados atuais por esse backup. Continuar?", fazer,
                              "Importar", True)
                Clock.schedule_once(ui)
            from jnius import autoclass
            backup._documento(autoclass("android.content.Intent").ACTION_OPEN_DOCUMENT, backup.PEDIDO_ABRIR,
                              escolhido, tipo="*/*")
            return
        pasta = self._pasta_backup()
        arqs = sorted([f for f in os.listdir(pasta) if f.startswith("hope_backup_") and f.endswith(".json")], reverse=True)
        if not arqs:
            aviso(f"Nenhum hope_backup_*.json em {pasta}", 4)
            return

        def salvar(v):
            confirmar("Importar substitui todos os dados atuais por esse backup. Continuar?",
                      lambda: (db.importar(os.path.join(pasta, v["arq"])), aviso("Backup importado"),
                               App.get_running_app().atualizar_telas()), "Importar", True)
        formulario("Importar backup", [{"nome": "arq", "rotulo": "Arquivo", "tipo": "escolha", "opcoes": arqs}], salvar)
