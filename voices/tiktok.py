import base64
import pathlib
import sys

import requests

from Network import ensure_network


class TikTokTTS:
    def __init__(self, text: str) -> None:
        self.text = text
        self.FileDir = str(pathlib.Path(__file__).resolve().parent.parent)
        self.TiktokTTSLink = "https://tiktok-tts.weilnet.workers.dev/"
        self.TiktokGenerate = "api/generation"
        self.TiktokTTSVoice = "Tiktok TTS hasnt been used yet!"

    def _requests(self, voice: str, text: str):
        ensure_network(check_url="https://www.tiktok.com/")
        chunks = text.split(".")
        for index, chunk in enumerate(chunks):
            if len(chunk) > 300:
                print("A chunk for tiktokTTS is too big. Trying to split it...")
                smaller_chunks = (
                    chunk.replace("?", ".")
                    .replace(";", ".")
                    .replace("(", ".")
                    .replace(")", ".")
                    .replace(",", ".")
                    .split(".")
                )
                chunks = chunks[:index] + smaller_chunks + chunks[index + 1 :]
        chunks = [chunk for chunk in chunks if chunk and chunk.replace("\n", " ").replace(" ", "")]

        requests_made = []
        for index, chunk in enumerate(chunks):
            data = {"text": chunk, "voice": voice}
            response = requests.post(self.TiktokTTSLink + self.TiktokGenerate, json=data)
            status = (
                "Done" if response.status_code == 200 else f"Error Code: {response.status_code}"
            )
            sys.stdout.write(
                f"Tiktok Voice {voice}: {status} "
                f"({index + 1} of {len(chunks)} - {(index + 1) / len(chunks):.2%})\r"
            )
            if response.status_code != 200:
                error = "Error details unknown"
                try:
                    error = response.json().get("error", error)
                except (requests.exceptions.JSONDecodeError, ValueError):
                    pass
                with open(pathlib.Path(self.FileDir) / "VoiceErrors.txt", "a") as error_file:
                    error_file.write(
                        f"Error {response.status_code} ({error}) "
                        f"({index + 1} of {len(chunks)}) with:\n{data['text']}\n"
                    )
            requests_made.append(response)
        sys.stdout.flush()
        return requests_made

    def synthesize(
        self,
        Voice: str = "en_uk_003",
        File: str = "TiktokTTS.mp3",
        Repeat: int = 1,
        OutputDirectory: str | pathlib.Path | None = None,
    ):
        self.TiktokTTSVoice = Voice
        responses = self._requests(Voice, self.text)
        for attempt in range(3):
            errors = any(
                response.status_code != 200 or response.json().get("error") is not None
                for response in responses
            )
            if not errors:
                break
            print(f"Trying again... Using {Voice} as the voice. Attempt: {attempt + 1}")
            responses = self._requests(Voice, self.text)
        if any(response.status_code != 200 for response in responses):
            return ("error", "Tiktok TTS resulted in an error!")

        output_directory = (
            pathlib.Path(OutputDirectory)
            if OutputDirectory is not None
            else pathlib.Path(self.FileDir) / "GeneratedVoices" / "Tiktok"
        )
        output_directory.mkdir(parents=True, exist_ok=True)
        output_path = output_directory / File
        with output_path.open("wb") as output_file:
            for response in responses * Repeat:
                output_file.write(base64.b64decode(response.json()["data"]))
        print(f"Done! File Located at: {output_path}")
        return output_path

    def create_all(self):
        voices = [
            "en_us_006",
            "en_us_009",
            "en_us_010",
            "en_uk_003",
            "en_au_002",
            "en_us_007",
            "en_us_001",
        ]
        for voice in voices:
            self.synthesize(voice, f"{voice}TikTokTTS.mp3")
        output_directory = pathlib.Path(self.FileDir) / "GeneratedVoices" / "Tiktok"
        selected = input("All voices have been made!\nSelect a voice:\n")
        return output_directory / f"{selected}TikTokTTS.mp3"
