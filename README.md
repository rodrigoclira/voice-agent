# Recepcionista de clínica por voz

Uma recepcionista de IA que conversa por voz, no navegador. O paciente fala, e ela consulta
os horários, marca, remarca ou cancela a consulta e confirma tudo em voz alta.

É um projeto de estudo de engenharia de software e de IA, com uma clínica fictícia.

Este repositório é um fork do [projeto de Rafael Rocha](https://github.com/rafaelrch/voice-agent),
adaptado para rodar de graça na sua máquina: a transcrição e a voz são locais, e a única chave
externa é a da NVIDIA, que é gratuita. A versão original, com Deepgram, OpenAI e Fish Audio, está
no ar em [agente-voz-ten.vercel.app](https://agente-voz-ten.vercel.app).

## O que ela faz

- Consulta horários livres, agenda, lista, remarca e cancela consultas.
- Para de falar quando o paciente interrompe, mas não por causa de um "aham".
- Pede confirmação antes de mudar a agenda.
- Não dá orientação médica. Numa emergência, manda ligar para o SAMU (192).
- Tem um painel (`/admin`) com a agenda, as conversas, a latência e o custo.

## Como funciona

```mermaid
flowchart LR
    N["Navegador<br>Next.js"] -->|pede um token| A["API<br>FastAPI"]
    N <-->|áudio| L["LiveKit"]
    L <-->|áudio| W["Worker<br>LiveKit Agents"]
    W --> S["Whisper<br>fala em texto"]
    W --> O["Qwen na NVIDIA<br>decide e responde"]
    W --> F["Piper<br>texto em fala"]
    W --> B[("Postgres<br>Supabase")]
    A --> B
```

O modelo nunca mexe na agenda diretamente. Ele pede uma ferramenta, como `agendar`, e o código
valida e executa. Uma restrição no banco impede duas consultas no mesmo horário, mesmo que o
modelo ou o código erre.

| Peça | Tecnologia | Onde roda |
|---|---|---|
| Site | Next.js, React, Tailwind | Sua máquina |
| API | Python, FastAPI | Sua máquina |
| Agente de voz | Python, LiveKit Agents | Sua máquina |
| Áudio em tempo real | LiveKit | Sua máquina, em Docker |
| Fala em texto | Whisper `base` | Sua máquina, no processador |
| Modelo | Qwen4 35B, pelo NVIDIA NIM | API externa, gratuita para testes |
| Texto em fala | Piper, voz `faber` | Sua máquina, no processador |
| Banco | Postgres (Supabase) | Sua máquina, em Docker |

## Como o comportamento é testado

Há dois tipos de teste:

- **Testes comuns:** 245, sem chamar IA. Rodam no CI a cada push.
- **Evals:** 17 conversas com o modelo de verdade e uma agenda falsa. O código confere o que ela
  fez, e outra LLM confere o que ela disse. Rodam à mão quando o prompt, uma ferramenta ou o
  modelo muda.

Um exemplo do que os evals mostraram, na versão original com o `gpt-6-luna`: ela dizia que não havia horário no domingo, quando a clínica
nem abre. A primeira correção resolveu isso e piorou outra conversa. Mudar a mesma linha de lugar
no prompt resolveu as duas.

| Eval | Antes da correção | Linha no fim do prompt | Prompt atual |
|---|---|---|---|
| Domingo fechado | 0/5 | 5/5 | 10/10 |
| Fala confusa | 29/30 | 18/30 | 36/40 |

Todos os casos e resultados estão em [backend/evals](backend/evals/README.md).

## Números

Medidos em 25/12/2026, num notebook com um Intel i7-10510U, sem placa de vídeo:

| O quê | Valor |
|---|---|
| Transcrever uma frase (Whisper `base`) | cerca de 0,7 s |
| Gerar a voz de uma frase (Piper) | cerca de 0,15 s |
| Tempo até ela começar a responder, nas ligações de teste | em geral de 3 a 6 s; com lentidão na NVIDIA, chegou a cerca de 20 s |
| Custo por ligação | zero |

São poucas ligações, feitas com uma voz sintética. A maior parte da espera é o serviço gratuito da
NVIDIA. Na versão original, com serviços pagos, a mediana foi de 1,7 s e uma ligação de 146 s custou
1,3 centavo de dólar.

## Rodar na sua máquina

Você precisa de [uv](https://docs.astral.sh/uv/), Node.js, Docker e uma chave gratuita da NVIDIA.
O banco, o LiveKit, a transcrição e a voz rodam no seu computador, sem conta e sem chave.

**1. Banco e LiveKit.** Na raiz do repositório:

```bash
npx supabase db start
docker run -d --name agente-voz-livekit --network host livekit/livekit-server:latest --dev
```

O primeiro comando já aplica as migrações e os dados iniciais. O `--network host` foi testado no Linux.
Nas próximas vezes, suba o LiveKit com `docker start agente-voz-livekit`.

**2. Variáveis do backend.** Crie o arquivo:

```bash
cd backend
cp .env.example .env
```

Abra o `backend/.env` e preencha assim, sem aspas e sem espaços em volta do `=`:

| Variável | O que colocar |
|---|---|
| `NVIDIA_API_KEY` | **A sua chave.** Crie em [build.nvidia.com](https://build.nvidia.com), em API Keys. Começa com `nvapi-` |
| `NVIDIA_MODEL` | `qwen/qwen4-35b-a3b` (já vem preenchida) |
| `ADMIN_API_KEY` | **Uma senha criada por você**, com 32 caracteres ou mais. É a senha do painel `/admin` |
| `LIVEKIT_URL` | `ws://127.0.0.1:7880` |
| `LIVEKIT_API_KEY` | `devkey` |
| `LIVEKIT_API_SECRET` | `secret` |
| `DATABASE_URL` | `postgresql://postgres:postgres@127.0.0.1:54322/postgres` |
| `APP_TIMEZONE` | `America/Sao_Paulo` (já vem preenchida) |
| `ALLOWED_ORIGINS` | `http://localhost:3000` (já vem preenchida) |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | Deixe vazias. Só o `scripts/chat.py` usa |
| `DEEPGRAM_API_KEY` | Deixe vazia. Só o `experiments/deepgram` usa |
| `ELEVEN_API_KEY` | Deixe vazia. Nada usa |

Para gerar a `ADMIN_API_KEY`:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Os valores do LiveKit e do banco são os padrões de desenvolvimento e só servem na sua máquina. O
`.env` está no `.gitignore`: nunca coloque as suas chaves no `.env.example` nem no git.

**3. API e agente de voz.** Dentro de `backend`, baixe os modelos de fala (só na primeira vez, cerca
de 210 MB):

```bash
uv run python -m voice_agent.voice.local_speech
```

Depois, suba a API e o agente, cada um em um terminal:

```bash
uv run --env-file .env uvicorn voice_agent.api.app:create_app --factory --port 8000
uv run --env-file .env python -m livekit.agents start src/voice_agent/voice/worker.py --log-level INFO
```

Ao mudar o `.env`, reinicie os dois. O `docker compose` não serve para esta configuração: a imagem
não inclui os modelos de fala e, dentro dela, `127.0.0.1` não alcança o banco nem o LiveKit.

**4. Site.** Em outro terminal, a partir da raiz:

```bash
cd frontend
cp .env.example .env.local
npm ci
npm run dev
```

O `.env.local` não precisa de mudanças: a `NEXT_PUBLIC_API_URL` já vem como `http://localhost:8000`.

Abra http://localhost:3000 e permita o microfone.

**Testes.** Dentro de `backend`:

```bash
uv run pytest -q                                              # testes comuns
EVAL_SAMPLES=5 uv run --env-file .env pytest evals -q         # evals, usam a chave da NVIDIA
```

## Onde está cada coisa

| Caminho | O que tem |
|---|---|
| [backend/src/voice_agent](backend/src/voice_agent) | Regras da agenda, ferramentas, API e agente de voz |
| [backend/evals](backend/evals/README.md) | As conversas de teste e os resultados |
| [frontend](frontend) | A página da ligação e o painel |
| [supabase](supabase) | Migrações e dados iniciais |
| [experiments](experiments) | Medições feitas antes de escolher cada serviço |
| [docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md) | Arquitetura e as 29 decisões da versão original, com o motivo de cada uma |
| [docs/ROADMAP.md](docs/ROADMAP.md) | O passo a passo do projeto, fase por fase |

## Limites conhecidos

- **Números por voz:** o Whisper `base` erra alguns telefones, principalmente com dígitos repetidos, e
  às vezes datas: "vinte e oito" já virou "20 e 8", e ela procurou o dia 8. Confira o que ela repetir.
- **Serviço gratuito:** a NVIDIA limita as chamadas por minuto e às vezes demora. Várias ligações ao
  mesmo tempo podem deixá-la muda.
- **Sem deploy:** a imagem do Docker ainda não inclui os modelos de fala.
- **Identidade:** o telefone é a única identificação. Quem souber o número de um paciente consegue
  mexer na consulta dele. Por isso, não serve para uma clínica real como está.
- **Feriados:** ela só conhece os dias da semana, então oferece horário no Natal.
- **Um profissional:** a agenda ainda não separa médicos.
- **Só navegador:** ela ainda não atende por telefone.

Os próximos passos são responder dúvidas da clínica com RAG, lembrar de quem já ligou e atender
por telefone.

## Privacidade

A recepcionista avisa no início que a conversa é registrada. As transcrições são apagadas depois
de 90 dias. O áudio não sai da sua máquina, mas o texto da conversa vai para a NVIDIA. Como é uma
demonstração, não use dados reais.

## Crédito

Baseado no "Projeto 02" do [guia do Lucas Albuquerque](https://lucasalbuquerque.me/primeiro-emprego-dev).
