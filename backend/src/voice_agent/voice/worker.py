import os
from textwrap import dedent
import psycopg
from datetime import datetime

from livekit import agents
from livekit.agents import AgentServer, AgentSession, Agent, inference, room_io, TurnHandlingOptions, InterruptionOptions
from livekit.plugins import openai

from voice_agent.agent.prompt import CLINIC_NAME, build_instructions
from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.voice.local_speech import PiperTTS, WhisperSTT, load_piper, load_whisper
from voice_agent.voice.logging_context import add_conversation_id, start_call_logs
from voice_agent.voice.recording import ConversationRecorder
from .tools import build_tools


NVIDIA_MODEL = os.environ["NVIDIA_MODEL"]
DATABASE_URL = os.environ["DATABASE_URL"]


def build_llm() -> openai.LLM:
    """LLM da recepcionista: um modelo do NVIDIA NIM, pela API Chat Completions."""
    return openai.LLM(
        model=NVIDIA_MODEL,
        base_url="https://integrate.api.nvidia.com/v1",
        api_key=os.environ["NVIDIA_API_KEY"],
        # Sem raciocínio: numa ligação, cada segundo de silêncio conta.
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )


class Receptionist(Agent):
    def __init__(self, conn: psycopg.AsyncConnection | None, now: datetime | None = None) -> None:
        super().__init__(
            instructions = build_instructions(now or datetime.now(CLINIC_TZ)),
            tools = build_tools(conn)
            )

server = AgentServer(num_idle_processes=1)


def prewarm(proc: agents.JobProcess) -> None:
    """Carrega os modelos de fala antes da ligação, para o paciente não esperar."""
    load_whisper()
    load_piper()


server.setup_fnc = prewarm

@server.rtc_session(agent_name="receptionist")
async def entrypoint(ctx: agents.JobContext):
    start_call_logs(ctx)

    conn = await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True)
    ctx.add_shutdown_callback(conn.close)
    
    agent = Receptionist(conn)
    session = AgentSession(
        stt=WhisperSTT(),
        llm=build_llm(),
        tts=PiperTTS(),
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(version="v1-mini"),
            # O Whisper local entrega o texto ~1 s depois da fala; com o padrão (0,5 s)
            # o turno fechava antes do texto chegar.
            endpointing={"min_delay": 1.0},
            interruption = InterruptionOptions(mode = "vad", min_words=2),
        ),
        max_tool_steps=5
    )

    recorder = ConversationRecorder()
    await recorder.start(
        DATABASE_URL, 
        ctx.job.room.name,
    )
    add_conversation_id(ctx, recorder.conversation_id)

    session.on("conversation_item_added", recorder.on_item_added)
    session.on("function_tools_executed", recorder.on_tools_executed)
    ctx.add_shutdown_callback(lambda: recorder.close(session.usage.model_usage))

    await session.start(
        room=ctx.room,
        agent=agent,
        record=False,
        room_options=room_io.RoomOptions(delete_room_on_close=True)
    )

    await session.say(
        text = f"Olá, você ligou para a {CLINIC_NAME}. Esta conversa é registrada para o seu atendimento. Como posso ajudar?",
        allow_interruptions=False,
        add_to_chat_ctx=True
    )

    


if __name__ == "__main__":
    agents.cli.run_app(server)