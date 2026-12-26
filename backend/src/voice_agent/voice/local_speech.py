"""Ouvido e voz da recepcionista rodando nesta máquina: Whisper e Piper.

Sem conta, sem chave e sem limite de uso; o áudio não sai do computador.
Baixe os modelos uma vez (cerca de 210 MB), a partir de backend/:
    uv run python -m voice_agent.voice.local_speech
"""

import asyncio
from functools import lru_cache
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel, download_model
from livekit import rtc
from livekit.agents import DEFAULT_API_CONNECT_OPTIONS, APIConnectionError, LanguageCode, stt, tts, utils
from piper_tts import PiperVoice
from piper_tts.download_voices import download_voice

MODELS_DIR = Path(__file__).parents[3] / "models"
WHISPER = "base"  # o "small" levou ~2 s por frase num i7-10510U; o "base", ~0,7 s
WHISPER_RATE = 16_000
VOICE = "pt_BR-faber-medium"
# Dá ao Whisper o vocabulário da clínica.
PROMPT = "Clínica Serelua. Consulta, retorno, avaliação, agendar, remarcar, cancelar, DDD."


@lru_cache(maxsize=1)
def load_whisper() -> WhisperModel:
    return WhisperModel(str(MODELS_DIR / WHISPER), device="cpu", compute_type="int8", cpu_threads=4)


@lru_cache(maxsize=1)
def load_piper() -> PiperVoice:
    return PiperVoice.load(MODELS_DIR / f"{VOICE}.onnx")


def transcribe(frame: rtc.AudioFrame) -> str:
    if frame.sample_rate != WHISPER_RATE or frame.num_channels != 1:
        raise ValueError("o Whisper espera áudio mono de 16 kHz")
    audio = np.frombuffer(frame.data, dtype=np.int16).astype(np.float32) / 32768
    segments, _ = load_whisper().transcribe(
        audio, language="pt", beam_size=1, initial_prompt=PROMPT, condition_on_previous_text=False
    )
    return " ".join(segment.text.strip() for segment in segments)


class WhisperSTT(stt.STT):
    """Transcreve a frase inteira depois que a pessoa para de falar (sem streaming)."""

    def __init__(self) -> None:
        super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))

    @property
    def model(self) -> str:
        return f"whisper-{WHISPER}"

    @property
    def provider(self) -> str:
        return "local"

    async def _recognize_impl(self, buffer, *, language=None, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        frame = rtc.combine_audio_frames(buffer)
        if frame.sample_rate != WHISPER_RATE:
            resampler = rtc.AudioResampler(frame.sample_rate, WHISPER_RATE)
            frame = rtc.combine_audio_frames(resampler.push(frame) + resampler.flush())
        try:
            text = await asyncio.to_thread(transcribe, frame)
        except Exception as error:
            raise APIConnectionError("o Whisper local falhou") from error
        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            alternatives=[stt.SpeechData(language=LanguageCode("pt-BR"), text=text)],
        )


class PiperTTS(tts.TTS):
    def __init__(self) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=load_piper().config.sample_rate,
            num_channels=1,
        )

    @property
    def model(self) -> str:
        return VOICE

    @property
    def provider(self) -> str:
        return "local"

    def synthesize(self, text, *, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        return _PiperStream(tts=self, input_text=text, conn_options=conn_options)


class _PiperStream(tts.ChunkedStream):
    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        output_emitter.initialize(
            request_id=utils.shortuuid(),
            sample_rate=self._tts.sample_rate,
            num_channels=1,
            mime_type="audio/pcm",
        )
        try:
            chunks = await asyncio.to_thread(
                lambda: [c.audio_int16_bytes for c in load_piper().synthesize(self._input_text)]
            )
        except Exception as error:
            raise APIConnectionError("o Piper local falhou") from error
        for chunk in chunks:
            output_emitter.push(chunk)
        output_emitter.flush()


if __name__ == "__main__":
    MODELS_DIR.mkdir(exist_ok=True)
    download_model(WHISPER, output_dir=str(MODELS_DIR / WHISPER))
    download_voice(VOICE, MODELS_DIR)
    # Confere os dois de uma vez: a voz fala e o ouvido entende.
    voice = load_piper()
    audio = b"".join(c.audio_int16_bytes for c in voice.synthesize("Quero marcar uma consulta para segunda-feira."))
    rate = voice.config.sample_rate
    resampler = rtc.AudioResampler(rate, WHISPER_RATE)
    frames = resampler.push(rtc.AudioFrame(audio, rate, 1, len(audio) // 2)) + resampler.flush()
    heard = transcribe(rtc.combine_audio_frames(frames))
    assert "consulta" in heard.lower() and "segunda" in heard.lower(), heard
    print("tudo certo; ouvi:", heard)
