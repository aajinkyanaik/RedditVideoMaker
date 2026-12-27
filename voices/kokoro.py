import pathlib

try:
    import numpy as np
    import soundfile as sf
    import torch

    from kokoro import KPipeline
except ImportError:
    np = None
    sf = None
    torch = None
    KPipeline = None


class KokoroTTS:
    def __init__(self, text: str) -> None:
        self.text = text
        self.FileDir = str(pathlib.Path(__file__).resolve().parent.parent)

    def synthesize(
        self,
        voice: str = "am_adam",
        File: str = "KokoroTTS.wav",
        speed: float = 1.0,
    ):
        if KPipeline is None or sf is None or np is None or torch is None:
            raise RuntimeError(
                "Kokoro is not installed. Run configure.py and choose the optional "
                "Kokoro backend, or install 'kokoro>=0.9.4' and 'soundfile'."
            )
        if not hasattr(torch.jit, "script"):
            raise RuntimeError(
                "The installed PyTorch is incompatible with Kokoro "
                "(torch.jit.script is missing). Install torch==2.7.1."
            )

        pipeline = KPipeline(lang_code="a")
        chunks = []
        for result in pipeline(self.text, voice=voice, speed=speed):
            if result.audio is not None:
                chunks.append(result.audio.detach().cpu().numpy())
        if not chunks:
            raise RuntimeError("Kokoro generated no audio.")

        output_directory = pathlib.Path(self.FileDir) / "GeneratedVoices" / "Kokoro"
        output_directory.mkdir(parents=True, exist_ok=True)
        output_path = output_directory / File
        sf.write(str(output_path), np.concatenate(chunks), 24000)
        print(f"Done! File Located at: {output_path}")
        return output_path
