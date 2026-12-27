import pathlib
import random

import moviepy.editor
import pyttsx3


class Pyttsx3TTS:
    def __init__(self, text: str) -> None:
        self.text = text
        self.FileDir = str(pathlib.Path(__file__).resolve().parent.parent)
        self.engine = pyttsx3.init()

    def list_voices(self):
        return self.engine.getProperty("voices")

    def synthesize(
        self,
        File: str = "PyTTS.wav",
        VoiceID: str | None = None,
        Repeat: int = 1,
        Rate: int = 200,
    ):
        if VoiceID is None:
            VoiceID = random.choice(self.list_voices()).id
        output_directory = pathlib.Path(self.FileDir) / "GeneratedVoices" / "PyTTS"
        output_directory.mkdir(parents=True, exist_ok=True)
        output_path = output_directory / File

        self.engine.setProperty("voice", VoiceID)
        self.engine.setProperty("rate", Rate)
        self.engine.save_to_file(self.text, str(output_path))
        self.engine.runAndWait()

        clip = moviepy.editor.AudioFileClip(str(output_path))
        temp_path = pathlib.Path(self.FileDir) / "temp.wav"
        moviepy.editor.concatenate_audioclips([clip] * Repeat).write_audiofile(str(temp_path))
        moviepy.editor.AudioFileClip(str(temp_path)).write_audiofile(str(output_path))
        print(f"Done! File Located at: {output_path}")
        return output_path
