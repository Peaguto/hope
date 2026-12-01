<div align="center">

<img src="src/marca/icone.png" alt="Hope" width="128">

# Hope

**Assistente pessoal com IA para Android, em português.**<br>
Organiza a sua vida, conversa por voz, aprende com você e mexe no celular por você.
Seus dados ficam só no aparelho.

[![Licença: MIT](https://img.shields.io/badge/licença-MIT-7c6cf2.svg)](LICENSE)
![Android 7+](https://img.shields.io/badge/Android-7%2B-35c98a.svg)
![Python 3.11](https://img.shields.io/badge/Python-3.11-3776ab.svg)
![Kivy 2.3](https://img.shields.io/badge/Kivy-2.3-a79bff.svg)
[![Build do APK](https://github.com/Peaguto/hope/actions/workflows/apk.yml/badge.svg)](https://github.com/Peaguto/hope/actions/workflows/apk.yml)

[O que ela faz](#-o-que-ela-faz) ·
[Privacidade](#-privacidade-e-segurança) ·
[Como funciona](#-como-funciona) ·
[Instalar](#-instalar) ·
[Desenvolver](#-desenvolver) ·
[Roteiro](#-roteiro)

</div>

---

> **English summary.** Hope is an open-source, Portuguese-first personal assistant for Android built with
> Python/Kivy plus native Java. It manages tasks, calendar, finances, habits, notes and health; talks by voice
> with an on-device neural voice and an on-device wake word ("Ei Hope") trained on your own voice; can read and
> operate other apps through an accessibility service with hard safety rules; learns from you; and keeps every
> piece of personal data in a local SQLite database. The only cloud dependency is an LLM through the free
> [NVIDIA API](https://build.nvidia.com/), with an optional on-device model as offline fallback.

---

## ✨ O que ela faz

### 🗂️ Organiza a sua vida
| Módulo | Destaques |
|---|---|
| **Tarefas e agenda** | Tarefas com prazo, prioridade, projeto e repetição; calendário; compromissos que se repetem ("trabalho das 7 ao meio-dia, de segunda a sexta, até fevereiro") |
| **Finanças** | Saldo do mês, para onde foi o dinheiro, orçamento por categoria, contas a pagar, dívidas, **assinaturas detectadas sozinhas** e **conferência da fatura do cartão** (PDF ou foto) |
| **Captura automática** | Lê os avisos da Carteira do Google e de ~20 bancos e anota compras e Pix sozinha, **sem duplicar** quando o cartão e o banco avisam a mesma compra |
| **Hábitos e metas** | Sequência de dias, meta semanal, progresso e prazo |
| **Vida** | Notas, diário com humor e gratidão, saúde (água, sono, peso, treino) |

### 🗣️ Conversa por voz
- **"Ei Hope"**: detector de palavra-chave que roda no celular, com a **frase que você escolher** e um **cadastro com 10 frases** que aprende o som da sua voz. Também confere se é você falando (impressão de voz), então a TV ou outra pessoa não a acordam.
- **Pop-up por cima de qualquer app**, como o Gemini, com **conversa contínua** (uma pílula pequena com legenda) e **voz neural natural** que roda no próprio celular.
- **Fala em fluxo**: a resposta da IA chega frase por frase, e a primeira já é falada enquanto as próximas são preparadas.
- **Não corta você no meio**: só encerra a escuta depois de alguns segundos de silêncio (3, 4 ou 5 s, você escolhe).
- **Com o celular bloqueado**: pede uma senha falada antes de fazer qualquer coisa.

### 🤖 Faz as coisas por você
- **Mais de 60 ferramentas**: criar e apagar tarefas e compromissos, registrar gastos, marcar hábitos, despertador, abrir apps, mensagens, música, mapas, lembretes por lugar...
- **Comandos prontos sem IA** ("gastei 35 no almoço", "me lembra amanhã às 9 de pagar a conta", "anota uma dívida de 650 para o dia 7 de janeiro"), executados na hora.
- **Agente na tela**: lê o app aberto e toca, escreve e rola nele, passo a passo, conferindo cada resultado, para pedidos como "manda pra Ana no WhatsApp que eu já tô chegando".
- **Lembretes que falam** na hora certa, com resumo da manhã e da noite.
- **Lembrete por lugar** ("quando eu chegar no mercado, me lembra do pão"), sem Google Play Services.
- **Widget** na tela inicial.

### 🧠 Aprende com você
- **Memória** de fatos e preferências, que você vê, corrige e apaga.
- **Revisão depois de cada conversa**: guarda o que aprendeu. Quando você a corrige, a correção vira uma **regra fixa**.
- **Biblioteca pessoal de exemplos**: os pedidos que deram certo viram modelo para os parecidos, e os corrigidos são descartados.
- **Padrões nos seus dados** ("você gasta mais às sextas"), calculados no próprio celular.
- **Sentimentos**: humor, energia (pela bateria) e saudade quando você some. Mudam o tom dela, mas nunca a impedem de ajudar.

---

## 🔒 Privacidade e segurança

A Hope lida com dados sensíveis (dinheiro, conversas, contatos, a sua tela), então a regra é simples:
**fica tudo no celular**.

- **Banco de dados local** (SQLite). Nenhum servidor da Hope existe.
- **A única IA na nuvem é a NVIDIA**, com a chave que **você** cria. A chave fica só no aparelho e **não vai no backup**.
- **Captura de gastos**: a leitura dos avisos do banco é feita no celular, e nada disso vai para a IA.
- **Voz**: "Ei Hope", impressão de voz e voz neural rodam no celular. Gravações e impressão de voz nunca saem dele.
- **Ver a tela** (acessibilidade):
  - Bancos, carteiras, gerenciadores de senha, as Configurações e a tela de bloqueio ficam **bloqueados por padrão**.
  - **Campos de senha nunca** são lidos nem preenchidos.
  - Botões sem volta (enviar, pagar, excluir, ligar) só são tocados se a Hope perguntou antes e **você disse "sim" na fala seguinte**. Essa regra está no código, não depende de a IA obedecer.
- **Trava do app** com a digital, o rosto ou o PIN do próprio Android.
- **Backup criptografado** (AES-256-GCM, chave derivada da sua senha) no lugar que você escolher, como uma pasta do Google Drive.
- **Contra respostas inventadas**: se a IA disser que fez algo sem ter usado nenhuma ferramenta, a Hope não aceita e obriga a fazer de verdade (ou admitir que não fez).

---

## 🧩 Como funciona

```mermaid
flowchart LR
    subgraph Celular
        direction TB
        Wake["HopeOuvido<br/>Ei Hope + impressão de voz"] --> Popup["HopeOverlay<br/>pop-up por cima dos apps"]
        Popup <-->|"socket local + senha"| Cerebro["servico_cerebro.py<br/>(mesmo código do app)"]
        App["App Kivy<br/>telas"] --> IA
        Cerebro --> IA["ia.py<br/>ferramentas, memória, agente"]
        IA --> DB[("SQLite<br/>seus dados")]
        IA <-->|"socket local + senha"| Olhos["HopeOlhos<br/>acessibilidade"]
        Popup --> Voz["HopeTts<br/>voz neural"]
        Avisos["Notificações<br/>bancos e Carteira"] --> Captura["captura.py"] --> DB
    end
    IA <-->|"HTTPS"| NVIDIA["API da NVIDIA<br/>(LLM)"]
    IA -.->|"sem internet"| Local["HopeLocal<br/>IA no celular"]
```

- **Python + Kivy** para as telas, a lógica e a IA. O mesmo código roda numa janela do Windows para testar.
- **Java nativo** (`src/java/br/pessoal/hope/`) para o que o Android exige: serviços em primeiro plano, pop-up por cima dos apps, acessibilidade, notificações, alarmes e voz.
- **O "cérebro"** (`servico_cerebro.py`) é um serviço Python que roda a mesma IA do app, para o pop-up funcionar com o app fechado. Ele só aceita conexões do próprio celular, com senha aleatória.

### Modelos usados (todos gratuitos)

| Para quê | Modelo | Onde roda | Tamanho |
|---|---|---|---|
| Conversa e ferramentas | LLMs da [NVIDIA API](https://build.nvidia.com/), escolha automática do mais rápido | Nuvem (sua chave) | — |
| Voz da Hope | [Supertonic 3](https://huggingface.co/Supertone/supertonic-3) via [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Celular | 122 MB |
| "Ei Hope" | Zipformer KWS (GigaSpeech) via sherpa-onnx | Celular | 18 MB |
| Impressão de voz | CAM++ (3D-Speaker) via sherpa-onnx | Celular | 27 MB |
| Transcrição | Reconhecedor do Android em "sessão segmentada" · opcional: [Whisper](https://github.com/openai/whisper) + [Silero VAD](https://github.com/snakers4/silero-vad) | Celular | 0 / 375 MB |
| IA sem internet (opcional) | [Qwen 2.5 1.5B Instruct](https://huggingface.co/litert-community/Qwen2.5-1.5B-Instruct) via MediaPipe | Celular | 1,6 GB |

Os modelos são **baixados pelo próprio app** na primeira vez em que você usa cada função, de preferência no Wi-Fi. Eles não vêm dentro do APK.

---

## 📲 Instalar

1. Baixe o APK mais recente em **[Actions › APK](https://github.com/Peaguto/hope/actions/workflows/apk.yml)** › última execução › *Artifacts* › `hope-apk`, e instale no celular. Talvez seja preciso permitir "instalar apps de fontes desconhecidas".
2. Crie uma chave gratuita da NVIDIA em [build.nvidia.com](https://build.nvidia.com/) (começa com `nvapi-`).
3. Abra a Hope › ⚙️ **Ajustes** › **Inteligência** e cole a chave. **Testar velocidade** escolhe o modelo mais rápido para você.
4. Em **Ajustes**, libere o que quiser usar:

| Permissão | Para quê |
|---|---|
| Microfone | Conversar por voz e "Ei Hope" |
| Acesso a notificações | Anotar compras e Pix automaticamente |
| Sobrepor a outros apps | Pop-up por cima de qualquer app |
| Acessibilidade ("Ver a tela") | Ler a tela e mexer nos apps que você permitir |
| Contatos | "Manda pra Maria" sem pedir o número |
| Localização (o tempo todo) | Lembretes por lugar |
| Sem economia de bateria | O Android não desligar o "Ei Hope" |
| Assistente padrão | Segurar o botão home/ligar (ou o botão do fone) chama a Hope |

5. **"Ei Hope"**: escolha a frase, toque em **Cadastrar minha voz (10 frases)** e ligue.

> **Android 13+ e apps instalados fora da Play Store**: o Android bloqueia acesso a notificações e acessibilidade
> até você ir em *Configurações › Apps › Hope › ⋮ › Permitir configurações restritas*.

---

## 🛠️ Desenvolver

### Rodar no PC (Windows)

```powershell
.\testar_no_pc.bat
```

Na primeira vez, ele cria o ambiente Python e instala o Kivy. Para ver os erros no terminal, use `testar_no_pc.bat console`.
No PC, as ações do celular (despertador, abrir app, WhatsApp...) são **simuladas**: a Hope responde o que faria.
**Ctrl+Espaço** abre o assistente rápido.

> Placas de vídeo antigas sem OpenGL 2: o app usa o ANGLE (DirectX) no Windows automaticamente.
> Para forçar o OpenGL normal, use `set KIVY_GL_BACKEND=glew`.

### Gerar o APK

**GitHub Actions (recomendado):** cada push na `main` compila o APK (`.github/workflows/apk.yml`).
A primeira compilação leva de 40 a 90 minutos, e as seguintes usam o cache.

Para que as versões novas **instalem por cima** das antigas, sem perder os dados, todas precisam ser assinadas com a mesma chave.
Crie uma chave e guarde-a nos *Secrets* do seu repositório (*Settings › Secrets and variables › Actions*):

```bash
keytool -genkeypair -keystore hope.keystore -alias hope -keyalg RSA -keysize 2048 -validity 10000
base64 -w0 hope.keystore   # cole o resultado em HOPE_KEYSTORE_B64
```

| Secret | Valor |
|---|---|
| `HOPE_KEYSTORE_B64` | o keystore em base64 |
| `HOPE_KEYSTORE_PASS` | senha do keystore |
| `HOPE_KEY_ALIAS` | `hope` (ou o alias que você usou) |
| `HOPE_KEY_PASS` | senha da chave |

Sem esses secrets, como num fork, o build usa uma chave temporária. O APK funciona, mas não instala por cima de outro.

**Linux / WSL:**

```bash
bash gerar_apk.sh    # o APK sai em apk/
```

### Estrutura

```
src/
├── main.py              app, navegação, ciclo de vida
├── ia.py                IA: ferramentas, agente, memória, fala em fluxo, travas de segurança
├── comandos.py          atalhos sem IA e comandos compostos (agenda repetida, dívidas...)
├── db.py                banco local (SQLite) e todas as funções de dados
├── acoes.py             ações no celular (pyjnius) — simuladas no PC
├── captura.py           leitura de avisos de compra e Pix (sem duplicar)
├── dinheiro.py          alertas, assinaturas, contas vencendo
├── aprender.py          revisão pós-conversa e padrões dos seus dados
├── exemplos.py          biblioteca pessoal de exemplos
├── humor.py             humor, energia e saudade
├── lembretes.py         lembretes, resumo da manhã e da noite, widget
├── lugares.py           lembretes por lugar
├── fatura.py            conferência da fatura do cartão
├── backup.py · trava.py · erros.py
├── servico_cerebro.py   a IA em segundo plano para o pop-up
├── servico_captura.py   anota as compras vindas das notificações
├── telas/               uma tela por arquivo (Kivy)
├── java/br/pessoal/hope/
│   ├── HopeOverlay.java       pop-up e pílula por cima dos apps
│   ├── HopeWakeService.java   serviço do "Ei Hope"
│   ├── HopeOuvido.java        palavra-chave, cadastro de 10 frases, impressão de voz
│   ├── HopeVoz.java · HopeTts.java · HopeTexto.java   escuta e voz neural
│   ├── HopeOlhos.java         acessibilidade (ver e mexer na tela)
│   ├── HopeLocal.java         IA no celular (sem internet)
│   └── ...                    lembretes, lugares, widget, backup, contatos, bloqueio
└── buildozer.spec
```

### Contribuir

Contribuições são bem-vindas! Abra uma *issue* para discutir ideias ou bugs, ou mande um *pull request*.
Algumas orientações:
- O código e os textos são em **português do Brasil**.
- **Privacidade primeiro**: nada de telemetria, nada de dados do usuário saindo do aparelho além da chamada à IA que ele escolheu.
- Ações que não têm volta precisam de confirmação **no código**, não só na instrução da IA.
- Antes de mexer no Java, compile localmente contra o `android.jar` (o CI demora cerca de 10 minutos por build).

---

## 🗺️ Roteiro

- [ ] IA do celular maior (8 a 9B, com llama.cpp), para usar mais sem internet
- [ ] Assistente de configuração na primeira abertura
- [ ] Testes automáticos no CI
- [ ] Medir e reduzir o gasto de bateria do "Ei Hope"
- [ ] Transcrição offline melhor (Qwen3-ASR)
- [ ] Versão em inglês

---

## ⚠️ Limitações conhecidas

- O microfone mostra o aviso fixo "Hope ouvindo" enquanto o "Ei Hope" está ligado (o Android exige).
- Fabricantes como Xiaomi e Samsung matam apps em segundo plano: libere "Sem economia de bateria" e, na Xiaomi, "Início automático".
- Na Xiaomi, atualizar o app pode desligar a acessibilidade. Ligue de novo em Ajustes.
- A Hope não passa por cima do bloqueio do Android: para mexer em outros apps com o celular bloqueado, ela pede que você desbloqueie.

---

## 📄 Licença e créditos

Código sob a **[licença MIT](LICENSE)**.

A Hope se apoia em projetos abertos incríveis: [Kivy](https://kivy.org) e [python-for-android](https://github.com/kivy/python-for-android) (MIT),
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache 2.0), [MediaPipe](https://github.com/google-ai-edge/mediapipe) (Apache 2.0),
[Vosk](https://alphacephei.com/vosk/) (Apache 2.0), [Noto Emoji](https://github.com/googlefonts/noto-emoji) (OFL).
Os modelos baixados pelo app seguem as licenças dos seus autores: Supertonic 3 (OpenRAIL), Qwen 2.5 (Apache 2.0),
Whisper (MIT), Silero VAD (MIT), modelos do sherpa-onnx (Apache 2.0).

A Hope não tem vínculo com a NVIDIA, o Google ou os bancos citados. Os nomes aparecem só para explicar as integrações.
