from pathlib import Path

from .google_translate import GoogleTranslateTTS
from .kokoro import KokoroTTS
from .piper import PiperTTS
from .pyttsx3_backend import Pyttsx3TTS
from .tiktok import TikTokTTS


class TTS:
    def __init__(self, text: str) -> None:
        self.text = text
        self.FileDir = str(Path(__file__).resolve().parent.parent)
        self.PyTTSengine = None

    def GoogleTranslateTTS(self, File: str = "gtts.mp3", Repeat: int = 1):
        return GoogleTranslateTTS(self.text).synthesize(File=File, Repeat=Repeat)

    def TiktokTTS(
        self,
        Voice: str = "en_uk_003",
        File: str = "TiktokTTS.mp3",
        Repeat: int = 1,
    ):
        return TikTokTTS(self.text).synthesize(Voice=Voice, File=File, Repeat=Repeat)

    def CreateALLTiktokVoices(self):
        return TikTokTTS(self.text).create_all()

    def GetpyTTSVoices(self):
        return Pyttsx3TTS(self.text).list_voices()

    def PyTTS(
        self,
        File: str = "PyTTS.wav",
        VoiceID: str | None = None,
        Repeat: int = 1,
        Rate: int = 200,
    ):
        return Pyttsx3TTS(self.text).synthesize(
            File=File, VoiceID=VoiceID, Repeat=Repeat, Rate=Rate
        )

    def PiperTTS(
        self,
        model_path: str | Path,
        File: str = "PiperTTS.wav",
        Repeat: int = 1,
        use_cuda: bool = False,
    ):
        return PiperTTS(self.text).synthesize(
            model_path=model_path,
            File=File,
            Repeat=Repeat,
            use_cuda=use_cuda,
        )

    def KokoroTTS(
        self,
        voice: str = "am_adam",
        File: str = "KokoroTTS.wav",
        speed: float = 1.0,
    ):
        return KokoroTTS(self.text).synthesize(
            voice=voice,
            File=File,
            speed=speed,
        )

    def GetPiperVoices(self) -> list[str]:
        return PiperTTS.list_available_voices()

    def GetInstalledPiperVoices(self) -> list[dict[str, str]]:
        return PiperTTS(self.text).list_installed_voices()
