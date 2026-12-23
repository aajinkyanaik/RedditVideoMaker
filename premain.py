from pathlib import Path
from typing import ClassVar

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Footer, Header, Input, Label, Select, TextArea

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.ini"


class PreMain(App):
    CSS = """
    Screen { layout: vertical; }
    #form { height: 1fr; overflow-y: auto; }
    Label { margin-top: 1; }
    Input, TextArea, Select { margin-bottom: 1; }
    """
    BINDINGS: ClassVar[list[tuple[str, str, str]]] = [
        ("ctrl+s", "save", "Save"),
        ("ctrl+q", "quit", "Quit"),
    ]

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="form"):
            yield Label("Voice backend")
            yield Select(
                [(name, name) for name in ("pyttsx3", "piper", "kokoro", "gtts", "tiktok")],
                value="pyttsx3",
                id="backend",
            )
            yield Label("Voice model (Piper .onnx or leave blank)")
            yield Input(id="voice_model")
            yield Label("Subreddits (+ separated)")
            yield Input(id="subreddits")
            yield Label("Post URL (optional)")
            yield Input(id="post_url")
            yield Label("Background YouTube URL")
            yield Input(id="background")
            yield Label("Whisper model")
            yield Select(
                [
                    (name, name)
                    for name in ("tiny.en", "base.en", "small.en", "medium.en", "distil-small.en")
                ],
                value="tiny.en",
                id="whisper",
            )
            yield Label("Subtitle font")
            yield Input(id="font")
            yield Label("Subtitle color")
            yield Input(id="subtitle_color")
            yield Label("Subtitle stroke color")
            yield Input(id="stroke_color")
            yield Label("Output name")
            yield Input(id="output_name")
            yield Label("Narration text (optional; replaces Reddit text)")
            yield TextArea(id="narration")
            with Horizontal():
                yield Button("Save config", id="save", variant="primary")
                yield Button("Quit", id="quit")
        yield Footer()

    def on_mount(self) -> None:
        defaults = {
            "subreddits": (
                "AskReddit+nosleep+tifu+relationship_advice+"
                "AmItheAsshole+UnresolvedMysteries+humansoflatecapitalism"
            ),
            "background": "https://www.youtube.com/watch?v=n_Dv4JMiwK8&ab_channel=bbswitzer",
            "font": "Source-Sans-Pro-Black",
            "subtitle_color": "cyan",
            "stroke_color": "black",
            "output_name": "RedditVideo",
        }
        for widget_id, value in defaults.items():
            widget = self.query_one("#" + widget_id)
            if isinstance(widget, Input):
                widget.value = value

    def action_save(self) -> None:
        self.save_config()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save":
            self.save_config()
        elif event.button.id == "quit":
            self.exit()

    def save_config(self) -> None:
        from configparser import ConfigParser

        parser = ConfigParser()
        parser.read(CONFIG_PATH, encoding="utf-8")
        if not parser.has_section("general"):
            parser.read_dict(
                {
                    "general": {
                        "output_name": "RedditVideo",
                        "output_directory": "GeneratedVideos",
                    },
                    "content": {
                        "subreddits": "",
                        "post_url": "",
                        "use_multiple_subreddits": "true",
                        "title_only": "false",
                        "sort_by": "h",
                        "submission_limit": "20",
                    },
                    "tts": {
                        "voice_backend": "pyttsx3",
                        "voice_model": "",
                        "tiktok_voice": "en_uk_003",
                        "tts_repeats": "1",
                        "pyttsx3_rate": "200",
                        "pyttsx3_voice_id": "",
                    },
                    "background": {
                        "youtube_url": "",
                        "background_file": "MinecraftVid.mp4",
                        "resolution": "720p",
                    },
                    "whisper": {
                        "model": "tiny.en",
                        "device": "cpu",
                        "compute_type": "float32",
                        "beam_size": "10",
                    },
                    "subtitles": {
                        "font": "Source-Sans-Pro-Black",
                        "color": "cyan",
                        "stroke_color": "black",
                        "stroke_width": "1.5",
                    },
                    "render": {
                        "height": "1080",
                        "fps": "30",
                        "threads": "0",
                        "audio_codec": "aac",
                        "video_codec": "libx264",
                    },
                    "text": {"edit_narration": "true", "editor": "code"},
                }
            )

        parser["general"]["output_name"] = self.query_one("#output_name", Input).value
        parser["content"]["subreddits"] = self.query_one("#subreddits", Input).value
        parser["content"]["post_url"] = self.query_one("#post_url", Input).value
        parser["background"]["youtube_url"] = self.query_one("#background", Input).value
        parser["tts"]["voice_backend"] = str(self.query_one("#backend", Select).value)
        parser["tts"]["voice_model"] = self.query_one("#voice_model", Input).value
        parser["whisper"]["model"] = str(self.query_one("#whisper", Select).value)
        parser["subtitles"]["font"] = self.query_one("#font", Input).value
        parser["subtitles"]["color"] = self.query_one("#subtitle_color", Input).value
        parser["subtitles"]["stroke_color"] = self.query_one("#stroke_color", Input).value
        narration = self.query_one("#narration", TextArea).text
        parser["text"]["custom_narration"] = narration

        with CONFIG_PATH.open("w", encoding="utf-8") as config_file:
            parser.write(config_file)
        self.notify("Saved config.ini")


if __name__ == "__main__":
    PreMain().run()
