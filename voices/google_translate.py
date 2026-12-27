import pathlib

import gtts

from Network import ensure_network


class GoogleTranslateTTS:
    def __init__(self, text: str) -> None:
        self.text = text
        self.FileDir = str(pathlib.Path(__file__).resolve().parent.parent)

    def synthesize(self, File: str = "gtts.mp3", Repeat: int = 1):
        ensure_network(check_url="https://translate.google.com/")
        output_directory = pathlib.Path(self.FileDir) / "GeneratedVoices" / "GoogleTranslate"
        output_directory.mkdir(parents=True, exist_ok=True)
        output_path = output_directory / File
        gtts.gTTS(self.text).save(str(output_path))

        with output_path.open("rb") as output_file:
            audio = output_file.read()
        with output_path.open("wb") as output_file:
            output_file.write(audio * Repeat)

        print(f"Done! File Located at: {output_path}")
        return output_path
