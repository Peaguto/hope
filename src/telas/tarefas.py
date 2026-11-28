from datetime import date

from kivy.metrics import dp

import db
from telas.base import Item, Tela, marcador
from ui import (C, PRIORIDADES, Abas, Calendario, Campo, aviso, br_data, btn, em, espaco, formulario,
                lista_rolavel, texto, vazio)

FILTROS = [("Hoje", "hoje"), ("Pendentes", "pendentes"), ("Semana", "semana"), ("Feitas", "feitas")]
REPETIR = ["não repete", "diaria", "semanal", "mensal"]


def form_tarefa(t=None, ao_fim=None, prazo=""):
    t = t or {}

    def salvar(v):
        if not v["titulo"]:
            return "Dê um nome para a tarefa."
        if v["hora"] and (len(v["hora"]) != 5 or v["hora"][2] != ":"):
            return "Hora no formato HH:MM."
        dados = dict(titulo=v["titulo"], prazo=v["prazo"], hora=v["hora"], notas=v["notas"], projeto=v["projeto"],
                     prioridade=[p[0] for p in PRIORIDADES].index(v["prioridade"]),
                     repetir="" if v["repetir"] == "não repete" else v["repetir"])
        if t.get("id"):
            db.editar_tarefa(t["id"], **dados)
        else:
            db.criar_tarefa(**dados)
        ao_fim and ao_fim()

    def apagar():
        db.apagar_tarefa(t["id"])
        ao_fim and ao_fim()

    formulario("Editar tarefa" if t.get("id") else "Nova tarefa", [
        {"nome": "titulo", "rotulo": "O que fazer", "valor": t.get("titulo", ""), "dica": "Ex.: pagar o aluguel"},
        {"nome": "prazo", "rotulo": "Prazo", "tipo": "data", "valor": t.get("prazo", prazo)},
        {"nome": "hora", "rotulo": "Hora", "valor": t.get("hora", ""), "dica": "HH:MM (opcional)"},
        {"nome": "prioridade", "rotulo": "Prioridade", "tipo": "escolha",
         "opcoes": [p[0] for p in PRIORIDADES], "valor": PRIORIDADES[t.get("prioridade", 1)][0]},
        {"nome": "repetir", "rotulo": "Repetir", "tipo": "escolha", "opcoes": REPETIR,
         "valor": t.get("repetir") or "não repete"},
        {"nome": "projeto", "rotulo": "Projeto / área", "valor": t.get("projeto", ""), "dica": "Ex.: Casa, Trabalho"},
        {"nome": "notas", "rotulo": "Notas", "tipo": "longo", "valor": t.get("notas", "")},
    ], salvar, apagar if t.get("id") else None)


def form_evento(e=None, ao_fim=None, data=""):
    e = e or {}

    def salvar(v):
        if not v["titulo"]:
            return "Dê um nome para o compromisso."
        if not v["data"]:
            return "Escolha a data."
        if e.get("id"):
            db.editar_evento(e["id"], **v)
        else:
            db.criar_evento(**v)
        ao_fim and ao_fim()

    def apagar():
        db.apagar_evento(e["id"])
        ao_fim and ao_fim()

    formulario("Editar compromisso" if e.get("id") else "Novo compromisso", [
        {"nome": "titulo", "rotulo": "Compromisso", "valor": e.get("titulo", ""), "dica": "Ex.: dentista"},
        {"nome": "data", "rotulo": "Data", "tipo": "data", "valor": e.get("data", data or db.hoje())},
        {"nome": "hora_ini", "rotulo": "Começa", "valor": e.get("hora_ini", ""), "dica": "HH:MM"},
        {"nome": "hora_fim", "rotulo": "Termina", "valor": e.get("hora_fim", ""), "dica": "HH:MM"},
        {"nome": "local", "rotulo": "Local", "valor": e.get("local", "")},
        {"nome": "notas", "rotulo": "Notas", "tipo": "longo", "valor": e.get("notas", "")},
    ], salvar, apagar if e.get("id") else None)


def item_tarefa(t, ao_mudar):
    partes = []
    if t["prazo"]:
        atrasada = not t["feita"] and t["prazo"] < db.hoje()
        partes.append(f"[color=#FF5D6C]{br_data(t['prazo'])}[/color]" if atrasada else br_data(t["prazo"]))
    if t["hora"]:
        partes.append(t["hora"])
    if t["projeto"]:
        partes.append(t["projeto"])
    if t["repetir"]:
        partes.append(em("🔁") + " " + t["repetir"])

    def alterna():
        db.concluir_tarefa(t["id"], not t["feita"])
        if not t["feita"]:
            aviso("Feito! " + em("🎉"))
        ao_mudar()

    pr = PRIORIDADES[t["prioridade"]][1] if 0 <= t["prioridade"] < 4 else C["azul"]
    return Item(t["titulo"], "  ·  ".join(partes), marcador(t["feita"], alterna),
                direita="[size=26sp]•[/size]" if t["prioridade"] >= 2 and not t["feita"] else "", cor_direita=pr,
                riscado=bool(t["feita"]), ao_tocar=lambda: form_tarefa(t, ao_mudar))


class TelaTarefas(Tela):
    titulo = "Tarefas"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.aba = 0
        self.filtro = "hoje"
        self.dia = db.hoje()
        self.busca = ""
        self.abas = Abas(["Tarefas", "Agenda"], self.mudar_aba)
        self.corpo.add_widget(self.abas)
        self.sv, self.caixa = lista_rolavel()
        self.corpo.add_widget(self.sv)
        self.botao_mais(self.novo)

    def mudar_aba(self, i):
        self.aba = i
        self.atualizar()

    def novo(self):
        if self.aba == 0:
            form_tarefa(None, self.atualizar, db.hoje() if self.filtro == "hoje" else "")
        else:
            form_evento(None, self.atualizar, self.dia)

    def atualizar(self):
        self.caixa.clear_widgets()
        (self._tarefas if self.aba == 0 else self._agenda)()

    def _tarefas(self):
        chips = Abas([n for n, _ in FILTROS], self._filtra)
        chips.padding = [0, 0]
        chips.atual = [f for _, f in FILTROS].index(self.filtro)
        chips._pinta()
        self.caixa.add_widget(chips)
        busca = Campo(hint_text="Buscar tarefa...", text=self.busca)
        busca.bind(on_text_validate=lambda w: self._busca(w.text))
        self.caixa.add_widget(busca)
        ts = db.listar_tarefas(self.filtro, self.busca)
        atrasadas = db.listar_tarefas("atrasadas") if self.filtro == "hoje" else []
        if not ts:
            self.caixa.add_widget(vazio({"hoje": "Nada pra hoje. Aproveita!", "feitas": "Nenhuma concluída ainda."}
                                        .get(self.filtro, "Nenhuma tarefa aqui."), "✅"))
        if atrasadas and self.filtro == "hoje":
            self.caixa.add_widget(texto(f"Atrasadas ({len(atrasadas)})", 13, "vermelho", negrito=True))
        ids_atras = {t["id"] for t in atrasadas}
        for t in [x for x in ts if x["id"] in ids_atras] + [x for x in ts if x["id"] not in ids_atras]:
            self.caixa.add_widget(item_tarefa(t, self.atualizar))

    def _filtra(self, i):
        self.filtro = FILTROS[i][1]
        self.atualizar()

    def _busca(self, txt):
        self.busca = txt.strip()
        if self.busca:
            self.filtro = "pendentes"
        self.atualizar()

    def _agenda(self):
        self.caixa.add_widget(Calendario(self._dia, self.dia, db.dias_com_coisas))
        self.caixa.add_widget(espaco(4))
        self.caixa.add_widget(texto(br_data(self.dia).capitalize() + f"  ·  {date.fromisoformat(self.dia):%d/%m}",
                                    17, negrito=True))
        evs = db.eventos_entre(self.dia, self.dia)
        ts = [t for t in db.listar_tarefas("todas") if t["prazo"] == self.dia]
        if not evs and not ts:
            self.caixa.add_widget(vazio("Dia livre.", "🗓️"))
        for e in evs:
            hora = e["hora_ini"] + (f"–{e['hora_fim']}" if e["hora_fim"] else "")
            self.caixa.add_widget(Item(e["titulo"], "  ·  ".join(x for x in [hora or "dia todo", e["local"]] if x),
                                       texto(em("📌"), 18, alinh="center", size_hint_x=None, width=dp(30)),
                                       ao_tocar=lambda e=e: form_evento(e, self.atualizar)))
        for t in ts:
            self.caixa.add_widget(item_tarefa(t, self.atualizar))
        self.caixa.add_widget(espaco(6))
        self.caixa.add_widget(btn("+ tarefa neste dia", lambda: form_tarefa(None, self.atualizar, self.dia)))

    def _dia(self, iso):
        self.dia = iso
        self.atualizar()
