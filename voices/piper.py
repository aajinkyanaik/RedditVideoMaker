import pathlib
import tempfile
import wave

try:
    from piper_tts import PiperVoice
    from piper_tts.download_voices import get_voices
    from piper_tts.config import SynthesisConfig
except ImportError:
    PiperVoice = None
    get_voices = None
    SynthesisConfig = None


class PiperTTS:
    def __init__(self, text: str) -> None:
        self.text = text
        self.FileDir = str(pathlib.Path(__file__).resolve().parent.parent)

    @staticmethod
    def list_available_voices() -> list[str]:
        if get_voices is None:
            raise RuntimeError("Piper is not installed. Install it with 'pip install piper-tts'.")

        catalog = get_voices()
        usable = []
        for name, details in catalog.items():
            files = details.get("files", {})
            if any(path.endswith(".onnx") for path in files) and any(
                path.endswith(".onnx.json") for path in files
            ):
                usable.append(name)
        return sorted(usable)

    def list_installed_voices(self) -> list[dict[str, str]]:
        search_roots = [
            pathlib.Path(self.FileDir) / "voices",
            pathlib.Path(self.FileDir) / "GeneratedVoices" / "Piper",
            pathlib.Path.cwd(),
        ]
        found = []
        seen = set()
        for root in search_roots:
            if not root.exists():
                continue
            for model_path in root.rglob("*.onnx"):
                config_path = pathlib.Path(str(model_path) + ".json")
                if not config_path.exists():
                    continue
                resolved = str(model_path.resolve())
                if resolved in seen:
                    continue
                seen.add(resolved)
                found.append(
                    {
                        "name": model_path.stem,
                        "model": resolved,
                        "config": str(config_path.resolve()),
                    }
                )
        return sorted(found, key=lambda voice: voice["name"].lower())

    def synthesize(
        self,
        model_path: str | pathlib.Path,
        File: str = "PiperTTS.wav",
        Repeat: int = 1,
        use_cuda: bool = False,
        speed: float = 1.0,
    ):
        if PiperVoice is None:
            raise RuntimeError("Piper is not installed. Install it with 'pip install piper-tts'.")

        model_path = pathlib.Path(model_path)
        if not model_path.is_file():
            raise FileNotFoundError(f"Piper voice model not found: {model_path}")
        config_path = pathlib.Path(str(model_path) + ".json")
        if not config_path.is_file():
            raise FileNotFoundError(f"Piper voice config not found: {config_path}")

        output_directory = pathlib.Path(self.FileDir) / "GeneratedVoices" / "Piper"
        output_directory.mkdir(parents=True, exist_ok=True)
        output_path = output_directory / File

        voice = PiperVoice.load(model_path, config_path=config_path, use_cuda=use_cuda)
        repeat = max(1, Repeat)
        synthesis_config = (
            SynthesisConfig(length_scale=1.0 / max(0.25, speed))
            if SynthesisConfig is not None
            else None
        )
        with tempfile.TemporaryDirectory(prefix="piper-tts-") as temp_directory:
            temp_directory_path = pathlib.Path(temp_directory)
            audio_frames = []
            sample_rate = None
            sample_width = None
            sample_channels = None

            for index in range(repeat):
                temp_path = temp_directory_path / f"{index}.wav"
                with wave.open(str(temp_path), "wb") as wav_file:
                    voice.synthesize_wav(self.text, wav_file, syn_config=synthesis_config)

                with wave.open(str(temp_path), "rb") as wav_file:
                    if sample_rate is None:
                        sample_rate = wav_file.getframerate()
                        sample_width = wav_file.getsampwidth()
                        sample_channels = wav_file.getnchannels()
                    audio_frames.append(wav_file.readframes(wav_file.getnframes()))

            if sample_rate is None or sample_width is None or sample_channels is None:
                raise RuntimeError("Piper did not produce valid WAV parameters.")
            with wave.open(str(output_path), "wb") as wav_file:
                wav_file.setframerate(sample_rate)
                wav_file.setsampwidth(sample_width)
                wav_file.setnchannels(sample_channels)
                for frames in audio_frames:
                    wav_file.writeframes(frames)

        print(f"Done! File Located at: {output_path}")
        return output_path
