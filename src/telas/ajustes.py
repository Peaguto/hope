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

TIPOS_MEM = ["pessoal", "rotina", "pessoas", "trabalho", "saude", "financas", "preferencia", "objetivo", "geral"]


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
    ]

    def __init__(self, **kw):
        super().__init__(**kw)
        self.acao_topo(em("✖"), lambda: self.app.ir("inicio"))
        self.sv, self.caixa = lista_rolavel(12)
        self.corpo.add_widget(self.sv)
        self.l_voz_neural = self.l_ei_estado = self.l_ei_msg = None
        self.permissoes = []
        self._estado_voz = None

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
        self._mostrar_estado_ei()
        self._mostrar_permissoes()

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
        k.add_widget(texto("Ela aprende sozinha conversando. Aqui você corrige, acrescenta ou apaga.", 12, "sub"))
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

        # Ei Hope
        k = Card(padding=dp(16))
        k.add_widget(texto(em("👂") + "  \"Ei Hope\"", 17, negrito=True))
        self.l_ei_estado = texto("", 14)
        self.l_ei_msg = texto("", 12, "sub")
        k.add_widget(self.l_ei_estado)  # os dois se atualizam sozinhos (ver _tique)
        k.add_widget(self.l_ei_msg)
        self._mostrar_estado_ei()
        k.add_widget(texto("A frase é reconhecida no próprio celular (o áudio não sai do aparelho). Funciona sem "
                           "conta nenhuma, pelo motor livre Vosk; na 1ª vez ele baixa o modelo de voz em português "
                           "(31 MB, precisa de internet). Depois, toque em \"Calibrar com a minha voz\".", 12, "sub"))
        ligado = db.cfg("ei_hope", "0") == "1"
        sens_atual = db.cfg("ei_hope_sens", "0.6")

        def religar():
            # o serviço só lê a frase/chave quando liga: religa para valer na hora
            if db.cfg("ei_hope", "0") == "1":
                acoes.ei_hope_ligar(db.cfg("picovoice_key", ""), db.cfg("ei_hope_frase", "ei hope"), float(sens_atual))

        self._campo(k, "Frase de ativação. Recomendado: \"ei hope\" (só \"hope\" dispara também quando você "
                       "fala \"roupa\" numa conversa)", db.cfg("ei_hope_frase", "ei hope"),
                    lambda v: (db.set_cfg("ei_hope_frase", v.lower() or "ei hope"), religar()))
        gat = acoes.ei_hope_gatilhos()
        if gat:
            k.add_widget(texto("Aprendido com a sua voz: " + ", ".join(f"\"{g}\"" for g in gat[:6]), 12, "verde"))
        if acoes.ANDROID:
            k.add_widget(linha(btn(em("🎯") + "  Calibrar com a minha voz", self.calibrar_ei_hope, alt=38, tam=12),
                               btn("Esquecer", lambda: (acoes.ei_hope_gatilhos([]), self.atualizar()), alt=38, tam=12,
                                   larg=90), altura=38))
        # Picovoice: opcional, para quem tiver a chave (gasta menos bateria)
        self._campo(k, "Opcional: AccessKey do Picovoice (deixe vazio para usar o motor livre)",
                    db.cfg("picovoice_key", ""), lambda v: (db.set_cfg("picovoice_key", v), religar()),
                    password=True, dica="vazio = motor livre (Vosk)")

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
        k.add_widget(texto("Tudo fica salvo só neste aparelho. Faça backup de vez em quando.", 12, "sub"))
        k.add_widget(linha(btn("Exportar backup", self.exportar), btn("Importar", self.importar)))
        k.add_widget(btn("Limpar conversa da Hope", lambda: confirmar("Limpar a conversa?", lambda: (db.limpar_chat(),
                                                                                                    aviso("Conversa limpa")))))
        c.add_widget(k)
        c.add_widget(texto("Hope 0.1 · dados em " + App.get_running_app().user_data_dir, 11, "fraco", alinh="center"))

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

    # ---------------------------------------------------------- Ei Hope: calibração
    def calibrar_ei_hope(self):
        """Você fala a frase 3 vezes; a Hope anota como o reconhecedor livre ouve a sua voz."""
        estado, _ = acoes.ei_hope_estado()
        if estado not in ("ouvindo", "pausado"):
            aviso("Ligue o \"Ei Hope\" primeiro e espere o estado ficar \"ouvindo\".", 4)
            return
        frase = db.cfg("ei_hope_frase", "ei hope")
        j = Janela("Calibrar o \"Ei Hope\"")
        j.auto_dismiss = False
        guia = texto(f"Fale \"{frase}\" 3 vezes, com uma pausa de 2 segundos entre cada.", 15)
        ao_vivo = texto("Ouvindo...", 14, "sub")
        lista = texto("", 14, "verde")
        j.card.add_widget(guia)
        j.card.add_widget(ao_vivo)
        j.card.add_widget(lista)
        acoes.ei_hope_retomar()
        acoes.ei_hope_calibrar(True)
        estado_cal = {"t": 0}

        def concluir(*_):
            Clock.unschedule(atualizar)
            acoes.ei_hope_calibrar(False)
            ouvidos = acoes.ei_hope_calibracao()
            j.dismiss()
            # guarda só o que parece a frase (ignora tosses e frases longas)
            bons = []
            for o in ouvidos:
                palavras = o.split()
                if 1 <= len(palavras) <= 4 and o not in bons:
                    bons.append(o)
            if not bons:
                aviso("Não ouvi a frase. Tente de novo mais perto do celular.", 4)
                return
            acoes.ei_hope_gatilhos(bons)
            aviso("Aprendi: " + ", ".join(f"\"{b}\"" for b in bons), 5)
            self.atualizar()

        def atualizar(dt):
            estado_cal["t"] += 0.5
            ouvidos = acoes.ei_hope_calibracao()
            ao_vivo.text = "Ouvindo agora: " + (acoes.ei_hope_ouvido() or "...")
            lista.text = "\n".join(f"{i + 1}. \"{o}\"" for i, o in enumerate(ouvidos))
            if len(ouvidos) >= 3 or estado_cal["t"] >= 20:
                concluir()

        j.card.add_widget(linha(btn("Cancelar", lambda: (Clock.unschedule(atualizar), acoes.ei_hope_calibrar(False),
                                                         j.dismiss())),
                                btn("Pronto", concluir, "pri")))
        j.open()
        Clock.schedule_interval(atualizar, 0.5)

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
