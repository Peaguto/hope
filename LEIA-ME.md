# Hope: gestão pessoal com assistente de IA (Android e PC, em Python/Kivy)

O mesmo código roda numa janela do Windows (pra testar) e vira APK.
Tudo fica salvo só no aparelho (SQLite). A IA é a API da NVIDIA (`integrate.api.nvidia.com`).

## Testar no PC

1. Dê dois cliques em `testar_no_pc.bat` (na 1ª vez ele instala o Kivy).
   Para ver erros no terminal: `testar_no_pc.bat console`.
2. Toque no ⚙️ da tela inicial e cole a chave da NVIDIA (`nvapi-...`) em **Inteligência**.
   **Testar** confere a chave; **Escolher modelo** lista os modelos da sua conta.
3. **Ctrl+Espaço** abre o assistente rápido (o mesmo pop-up que o "Ei Hope" vai abrir no celular).

No PC, as ações do celular (despertador, abrir app, lanterna, WhatsApp...) são simuladas:
a Hope responde o que faria. Sites e mapas abrem de verdade no navegador. A voz da Hope usa
a voz do Windows; o microfone só funciona no celular.

> Este PC tem placa Intel antiga (OpenGL 1.1), então o app usa o ANGLE (DirectX) no Windows.
> Se um dia quiser o OpenGL normal: `set KIVY_GL_BACKEND=glew` antes de abrir.

## O que tem

- **Início**: saudação, "fale com a Hope", resumo do dia feito pela IA, números do dia, agenda e
  tarefas de hoje, hábitos, água, contas da semana e metas.
- **Tarefas**: hoje / pendentes / semana / feitas, busca, prioridade, projeto, repetição (diária,
  semanal, mensal: ao concluir, cria a próxima). **Agenda**: calendário com marcação dos dias e
  compromissos.
- **Finanças**: mês a mês, saldo, gastos dos últimos 7 dias, para onde foi o dinheiro, limite por
  categoria (🎯), contas a pagar (marcar como paga), análise do mês pela Hope e **capturas automáticas**
  esperando confirmação.
- **Hábitos e metas**: sequência de dias, últimos 7 dias tocáveis, meta semanal; metas com progresso
  e prazo.
- **Vida**: notas (busca, fixar), diário com humor e gratidão (+ reflexão da Hope, gráfico de humor),
  saúde (água, sono, peso, treino, passos, gráficos).
- **Hope (chat)**: conversa, aprende com você e mexe em tudo pelos 45 comandos internos (criar tarefa,
  registrar gasto, marcar hábito, despertador, abrir app, mensagem...). Mostra o que fez em cada
  resposta. Responde em voz (🔊 liga/desliga).
- **Ajustes**: chave e modelo, seu nome e a personalidade da Hope, **o que a Hope sabe de você**
  (ver, corrigir, ensinar, apagar), captura de gastos, backup (exportar/importar JSON, sem a chave).

### Pop-up por cima dos apps (como o Gemini)
O "Ei Hope" e o botão de assistente do Android abrem um painel embaixo, por cima do app em que
você está, sem sair dele (`HopeOverlay.java`). Ele escuta na hora, mostra o que você fala, responde
em voz e por escrito; tem campo para digitar, **Conversa contínua** (vira uma pílula pequena que
escuta, responde e volta a escutar, com legenda **CC** liga/desliga) e **Abrir a Hope** (ou arraste
o painel para cima). Tocar fora, arrastar para baixo, "tchau" ou voltar fecham.
A IA, a memória e as ferramentas do pop-up são as mesmas do app: rodam no serviço Python
`servico_cerebro.py`, que só aceita conexões do próprio celular com senha e desliga após 10 min parado.
Precisa de "Sobrepor a outros apps"; sem ela, o "Ei Hope" abre o app como antes.

### Voz neural (Supertonic 3, estilo 5)
Voz natural que roda no celular, sem internet e sem API (`HopeTts.java`, via sherpa-onnx). O modelo
(122 MB) é baixado uma vez, sozinho no Wi-Fi ou pelo botão em Ajustes › Voz da Hope; enquanto isso
a Hope usa a voz do celular. Os 10 estilos ficam na escolha de voz (1 a 5 femininos).

### Modo conversa contínua (como o Gemini Live)
Botão 🎧 no chat, "Conversar por voz" no assistente rápido, e é o que o "Ei Hope", o botão de
assistente do Android, a barra "Fale com a Hope" e o Ctrl+Espaço abrem (dá para trocar pelo
pop-up rápido em Ajustes). A Hope escuta sem o pop-up do Google (mostra o que você fala ao vivo),
responde falando, curto, e volta a ouvir sozinha. Toque na bolinha para interromper ou pausar;
diga "tchau" ou "pode parar" para encerrar. No PC a conversa é digitada e respondida em voz.
**Voz da Hope** (Ajustes): escolha entre as vozes instaladas no celular (as "online" soam mais
naturais), velocidade e tom, com "Ouvir um exemplo".

### Memória da Hope
Quando você conta algo duradouro ("sou vegetariano", "minha mãe se chama Ana", "recebo dia 5"), ela
guarda sozinha e usa nas próximas conversas. Tudo aparece em Ajustes para você conferir.

### Captura automática de gastos (cartão e Pix)
`src/captura.py` lê os avisos da **Carteira do Google** e de ~20 bancos (Nubank, Inter, Itaú, C6,
PicPay, Mercado Pago, BB, Caixa...): compra no cartão vira gasto (com categoria pela loja), Pix enviado
vira gasto, Pix recebido vira ganho. Ignora compra recusada, fatura, limite, propaganda e avisos
repetidos. Modo **anotar direto** ou **pedir confirmação**. A leitura é local; nada vai para a IA.
No PC: Ajustes › Captura › **Testar com uma notificação**.

Ler a tela do app do banco não está nos planos: vários bancos bloqueiam (tela preta, recusam abrir com
acessibilidade ligada) e daria à Hope acesso a tudo que aparece na tela. As notificações cobrem o mesmo.

## Gerar o APK

**GitHub Actions (recomendado, este PC não tem WSL):** suba a pasta para um repositório privado no
GitHub; cada push na `main` gera o APK em Actions › execução › Artifacts › `hope-apk`
(`.github/workflows/apk.yml`). A 1ª vez demora 40 a 90 min, depois fica no cache.
A assinatura fixa (`assinatura/debug.keystore`) deixa instalar uma versão nova por cima da antiga.

**WSL (Ubuntu):** `bash gerar_apk.sh` → o APK sai em `apk/`.

## Fase 2: no celular (código nativo em `src/java/br/pessoal/hope/`)

| Peça | O que faz |
|---|---|
| `HopeNotificationListener.java` | Recebe as notificações; guarda **só** as dos bancos/Carteira (lista em `hope_pacotes.txt`, escrita pela Hope) e acorda o serviço |
| `servico_captura.py` | Serviço Python (`ServiceCaptura`): lê a fila, anota com `captura.py` e mostra "Hope anotou: ..." |
| `HopeWakeService.java` | "Ei Hope" com o Porcupine 4.0.2: na 1ª vez baixa o modelo em português e treina a frase pela API; ao ouvir, abre a Hope por cima já escutando e, ao fechar, volta para o app em que você estava |
| `AssistActivity.java` | Faz a Hope aparecer em "App assistente digital" (segurar home/ligar) |
| `Avisos.java` | Notificações da Hope |
| `HopeLembretes.java` / `HopeBoot.java` | Alarmes dos lembretes (calculados por `lembretes.py`), refeitos quando o celular liga |
| `HopeContexto.java` / `HopeFala.java` | Decide se a Hope pode falar sozinha agora e fala (pausa o "Ei Hope" e abaixa a música) |
| `HopeOlhos.java` | Acessibilidade: lê a tela e toca/escreve/rola nos apps permitidos (socket local com senha) |
| `HopeLocal.java` | IA do celular: Qwen 2.5 1.5B via MediaPipe, reserva quando a NVIDIA não responde |
| `HopeTexto.java` | Prepara o texto para a voz neural (números, valores, horas e datas por extenso) |
| `manifesto_extra.xml` | Declara os serviços e a atividade no AndroidManifest |

### Depois de instalar, em Ajustes da Hope

1. **"Ei Hope"**: crie uma conta grátis em console.picovoice.ai, copie a AccessKey, cole e toque em
   *Salvar e ligar*. A frase pode ser ajustada à pronúncia ("ei hope", "ei rôupi").
2. **Permissões do celular**: toque em cada item (Acesso a notificações, Sobrepor a outros apps,
   Sem economia de bateria, Assistente padrão) e libere.

### Limites do Android
- O microfone fica com o aviso fixo "Hope ouvindo" (o Android exige).
- No Android 14+, depois de reiniciar o celular, abra a Hope uma vez para o "Ei Hope" voltar.
- Xiaomi/Samsung costumam matar apps em segundo plano: libere "Sem economia de bateria" e, na
  Xiaomi, também "Início automático".
- Avisos chegados com a Hope sem permissão de rodar em segundo plano ficam na fila e são anotados
  quando você abrir o app.

### Falar sozinha e lembretes (0.7)
Avisa os compromissos (X minutos antes), as tarefas com horário e dá o resumo do dia de manhã; também
fala quando anota um gasto. Só fala quando faz sentido: fica quieta no horário de silêncio (padrão
23h às 7h), no "Não perturbe", em ligações e com o celular no silencioso. No fone com fio ou num
Bluetooth marcado como "fone" fala tudo; com o som aberto (alto-falante, caixa, carro) fala a versão
discreta, sem valores nem nomes. Tudo em Ajustes > Falar sozinha e lembretes.

### Ver a tela e mexer em apps (0.7)
Serviço de acessibilidade (Ajustes > Ver a tela > Ligar em Acessibilidade). A IA ganha `ver_tela`,
`tocar_tela`, `escrever_tela`, `rolar_tela` e `botao_sistema`. Bancos, carteiras, senhas,
Configurações e a tela de bloqueio ficam bloqueados por padrão (dá para escolher app por app). Campos
de senha nunca são lidos nem preenchidos. Botões sem volta (enviar, pagar, excluir, ligar...) só são
tocados se a Hope perguntou antes e você respondeu "sim" na fala seguinte: a regra fica no código
(`ia._tocar` + `HopeOlhos.semVolta`), não depende da IA obedecer.

### IA do celular, sem internet (0.7)
Qwen 2.5 1.5B Instruct (1,6 GB, baixado uma vez com Wi-Fi, em Ajustes). Quando a NVIDIA não responde
(sem sinal, erro 5xx, limite 429, demora), a Hope responde com ela e ainda anota tarefas,
compromissos, gastos, notas e memórias. Opção de usar sempre (modo offline).

### Próximos passos possíveis
"Ei Hope" com a tela bloqueada; widget na tela inicial; perceber o barulho do ambiente antes de falar.

## Arquivos

- `src/main.py`: app, navegação, atalhos (Ctrl+Espaço, voltar)
- `src/db.py`: banco local e todas as funções de dados
- `src/ia.py`: Hope (API NVIDIA, ferramentas, memória, contexto)
- `src/acoes.py`: ações no aparelho (Android via pyjnius; simuladas no PC) e voz
- `src/captura.py`: leitura de avisos de compra/Pix
- `src/ui.py`: tema e componentes; `src/telas/`: uma tela por arquivo
