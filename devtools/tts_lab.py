import shutil
import subprocess
import sys
import tempfile
import tkinter as tk
import winsound
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, cast

import imageio_ffmpeg
import pyttsx3

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class TTSLab:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("RedditVideoMaker TTS Lab")
        self.root.geometry("860x620")
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.preview_directory = tempfile.TemporaryDirectory(prefix="RedditVideoMaker-TTS-")

        theme_dir = Path(__file__).resolve().parent / "azure_theme"
        root.tk.call("lappend", "auto_path", str(theme_dir))
        root.tk.call("source", str(theme_dir / "azure.tcl"))
        root.tk.call("set_theme", "light")

        self.backend = tk.StringVar(value="pyttsx3")
        self.voice = tk.StringVar()
        self.download_directory = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.rate = tk.IntVar(value=200)

        main = ttk.Frame(root, padding=12)
        main.grid(row=0, column=0, sticky="nsew")
        root.rowconfigure(0, weight=1)
        root.columnconfigure(0, weight=1)
        main.columnconfigure(1, weight=1)

        ttk.Label(main, text="Text").grid(row=0, column=0, sticky="nw")
        self.text = tk.Text(main, height=10, wrap="word")
        self.text.grid(row=0, column=1, sticky="nsew")
        main.rowconfigure(0, weight=1)

        ttk.Label(main, text="Backend").grid(row=1, column=0, sticky="w", pady=(12, 0))
        backend_box = ttk.Combobox(
            main,
            textvariable=self.backend,
            values=("pyttsx3", "piper", "kokoro", "gtts", "tiktok"),
            state="readonly",
        )
        backend_box.grid(row=1, column=1, sticky="ew", pady=(12, 0))
        backend_box.bind("<<ComboboxSelected>>", lambda _event: self.refresh_settings())

        ttk.Label(main, text="Voice/model").grid(row=2, column=0, sticky="w")
        self.voice_box = ttk.Combobox(main, textvariable=self.voice, state="readonly")
        self.voice_box.grid(row=2, column=1, sticky="ew")

        self.settings = ttk.Frame(main)
        self.settings.grid(row=3, column=0, columnspan=2, sticky="ew")
        ttk.Label(self.settings, text="Rate").grid(row=0, column=0)
        ttk.Scale(
            self.settings,
            from_=80,
            to=400,
            variable=self.rate,
            orient="horizontal",
        ).grid(row=0, column=1, sticky="ew")
        self.rate_label = ttk.Label(self.settings, textvariable=self.rate)
        self.rate_label.grid(row=0, column=2, padx=(8, 0))
        self.settings.columnconfigure(1, weight=1)

        ttk.Label(main, text="Download folder").grid(row=4, column=0, sticky="w")
        ttk.Entry(main, textvariable=self.download_directory).grid(row=4, column=1, sticky="ew")
        ttk.Button(main, text="Browse", command=self.choose_download_directory).grid(
            row=5, column=1, sticky="e"
        )
        ttk.Button(main, text="Generate WAV", command=self.generate).grid(
            row=6, column=1, sticky="e", pady=12
        )
        controls = ttk.Frame(main)
        controls.grid(row=7, column=1, sticky="e")
        ttk.Button(controls, text="Play", command=self.play_last).grid(row=0, column=0)
        ttk.Button(controls, text="Rewind", command=self.rewind).grid(row=0, column=1)
        ttk.Button(controls, text="Stop", command=self.stop).grid(row=0, column=2)
        ttk.Button(controls, text="Download WAV", command=self.download_last).grid(row=0, column=3)

        self.status = tk.StringVar()
        ttk.Label(main, textvariable=self.status).grid(row=8, column=0, columnspan=2, sticky="w")
        self.last_wav: Path | None = None
        print(f"[TTS Lab] Temporary preview directory: {self.preview_directory.name}")
        self.refresh_settings()

    def choose_download_directory(self) -> None:
        directory = filedialog.askdirectory(initialdir=self.download_directory.get())
        if directory:
            self.download_directory.set(directory)

    def preview_path(self, backend: str) -> Path:
        safe_voice = "".join(
            character if character.isalnum() or character in "._-" else "_"
            for character in self.voice.get()
        )
        return Path(self.preview_directory.name) / f"{backend}_{safe_voice}_preview.wav"

    def refresh_settings(self) -> None:
        backend = self.backend.get()
        values: list[str] = []
        if backend == "pyttsx3":
            engine = pyttsx3.init()
            pyttsx3_voices = cast(list[Any], engine.getProperty("voices"))
            values = [voice.id for voice in pyttsx3_voices]
            self.voice_box.configure(state="readonly", values=values)
        elif backend == "piper":
            try:
                from piper_tts.download_voices import get_voices

                from voices.piper import PiperTTS

                values = [voice["model"] for voice in PiperTTS(" ").list_installed_voices()]
                catalog = cast(dict[str, object], get_voices())
                catalog_names = sorted(catalog.keys())
                values.extend(f"[download] {name}" for name in catalog_names)
                if not values:
                    values = ["No Piper voices available"]
            except Exception as exc:
                values = [f"Error loading Piper voices: {exc}"]
            self.voice_box.configure(state="readonly", values=values)
        elif backend == "gtts":
            values = ["default"]
            self.voice_box.configure(state="readonly", values=values)
        elif backend == "kokoro":
            values = [
                "am_adam",
                "am_echo",
                "am_eric",
                "am_fenrir",
                "am_liam",
                "am_michael",
                "am_onyx",
                "am_puck",
                "am_santa",
            ]
            self.voice_box.configure(state="readonly", values=values)
        elif backend == "tiktok":
            values = [
                "en_us_006",
                "en_us_009",
                "en_us_010",
                "en_uk_003",
                "en_au_002",
                "en_us_007",
                "en_us_001",
            ]
            self.voice_box.configure(state="readonly", values=values)
        if values:
            self.voice.set(values[0])

    def generate(self) -> None:
        text = self.text.get("1.0", "end").strip()
        if not text:
            messagebox.showwarning("TTS Lab", "Enter text to synthesize.")
            return

        backend = self.backend.get()
        voice = self.voice.get()
        output_dir = Path(self.preview_directory.name)
        output = self.preview_path(backend)

        try:
            print(f"[TTS Lab] Backend={backend}, voice={voice}")
            print(f"[TTS Lab] Preview output={output}")
            if backend == "pyttsx3":
                engine = pyttsx3.init()
                engine.setProperty("voice", voice)
                engine.setProperty("rate", self.rate.get())
                engine.save_to_file(text, str(output))
                engine.runAndWait()
            elif backend == "piper":
                from piper_tts import PiperVoice
                from piper_tts.download_voices import download_voice

                if voice.startswith("[download] "):
                    voice_name = voice.removeprefix("[download] ").strip()
                    model_directory = ROOT / "voices" / "piper"
                    model_directory.mkdir(parents=True, exist_ok=True)
                    self.status.set(f"Downloading Piper voice {voice_name}...")
                    self.root.update_idletasks()
                    download_voice(voice_name, model_directory)
                    model = model_directory / f"{voice_name}.onnx"
                    print(f"[Piper] Downloaded/located model: {model}")
                    self.refresh_settings()
                    self.voice.set(str(model))
                else:
                    model = Path(voice)
                if not model.is_file():
                    raise FileNotFoundError(f"Piper model not found: {model}")
                voice_engine = PiperVoice.load(model, config_path=str(model) + ".json")
                import wave

                with wave.open(str(output), "wb") as wav_file:
                    voice_engine.synthesize_wav(text, wav_file)
            elif backend == "gtts":
                from gtts import gTTS

                mp3 = output_dir / f"{backend}_{voice}_preview.mp3"
                gTTS(text=text).save(str(mp3))
                subprocess.check_call(
                    [
                        imageio_ffmpeg.get_ffmpeg_exe(),
                        "-y",
                        "-i",
                        str(mp3),
                        str(output),
                    ]
                )
            elif backend == "kokoro":
                from voices.kokoro import KokoroTTS

                KokoroTTS(text).synthesize(
                    voice=voice,
                    File=output.name,
                )
                kokoro_output = Path(ROOT) / "Kokoro" / output.name
                if kokoro_output != output and kokoro_output.exists():
                    shutil.copy2(kokoro_output, output)
            else:
                from voices.tiktok import TikTokTTS

                generated = TikTokTTS(text).synthesize(
                    voice,
                    "tiktok_preview.mp3",
                    OutputDirectory=output_dir,
                )
                subprocess.check_call(
                    [
                        imageio_ffmpeg.get_ffmpeg_exe(),
                        "-y",
                        "-i",
                        str(generated),
                        str(output),
                    ]
                )
            self.last_wav = output
            self.status.set(f"Generated {output}")
            print(f"[TTS Lab] Generated preview: {output.resolve()}")
            self.play_last()
        except Exception as exc:
            messagebox.showerror("TTS Lab", str(exc))

    def play_last(self) -> None:
        if not self.last_wav or not self.last_wav.exists():
            messagebox.showwarning("TTS Lab", "Generate a WAV first.")
            return
        try:
            winsound.PlaySound(
                str(self.last_wav),
                winsound.SND_FILENAME | winsound.SND_ASYNC,
            )
        except RuntimeError as exc:
            messagebox.showerror("TTS Lab", f"Unable to play preview: {exc}")

    def rewind(self) -> None:
        if not self.last_wav or not self.last_wav.exists():
            messagebox.showwarning("TTS Lab", "Generate a WAV first.")
            return
        winsound.PlaySound(None, winsound.SND_PURGE)
        winsound.PlaySound(
            str(self.last_wav),
            winsound.SND_FILENAME | winsound.SND_ASYNC,
        )

    def stop(self) -> None:
        winsound.PlaySound(None, winsound.SND_PURGE)

    def download_last(self) -> None:
        if not self.last_wav or not self.last_wav.exists():
            messagebox.showwarning("TTS Lab", "Generate a WAV first.")
            return
        initial_directory = Path(self.download_directory.get())
        initial_directory.mkdir(parents=True, exist_ok=True)
        safe_name = "".join(
            character if character.isalnum() or character in "._-" else "_"
            for character in f"{self.backend.get()}_{self.voice.get()}_preview.wav"
        )
        destination = filedialog.asksaveasfilename(
            initialdir=str(initial_directory),
            initialfile=safe_name,
            defaultextension=".wav",
            filetypes=[("WAV audio", "*.wav")],
        )
        if not destination:
            return
        shutil.copy2(self.last_wav, destination)
        self.status.set(f"Downloaded {destination}")
        print(f"[TTS Lab] Downloaded WAV: {Path(destination).resolve()}")

    def close(self) -> None:
        winsound.PlaySound(None, winsound.SND_PURGE)
        print(f"[TTS Lab] Removing temporary preview directory: {self.preview_directory.name}")
        self.preview_directory.cleanup()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    TTSLab(root)
    root.mainloop()
