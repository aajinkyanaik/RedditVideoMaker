import os
from pathlib import Path

import imageio_ffmpeg
import yt_dlp

from Network import ensure_network

MinecraftParkour = "https://www.youtube.com/watch?v=n_Dv4JMiwK8&ab_channel=bbswitzer"


def YoutubeMinecraftParkour(
    MinecraftParkour: str = "https://www.youtu.be/watch?v=n_Dv4JMiwK8",
    output_path: str | None = None,
    filename_prefix: str | None = "",
    filename: str | None = None,
    skip_existing: bool = True,
    Res: str = "720p",
) -> Path:
    print(f"[Background] Requested YouTube URL: {MinecraftParkour}")
    print(f"[Background] Requested resolution: {Res}")
    ensure_network(check_url="https://www.youtube.com/")

    output_directory = Path(output_path or os.path.dirname(__file__))
    output_directory.mkdir(parents=True, exist_ok=True)
    requested_filename = filename or "MinecraftVid.mp4"
    requested_path = output_directory / requested_filename
    if filename_prefix:
        requested_path = output_directory / f"{filename_prefix}{requested_filename}"

    if skip_existing and requested_path.exists():
        print(f"[Background] Using existing file: {requested_path.resolve()}")
        return requested_path

    height = "".join(character for character in Res if character.isdigit()) or "720"
    output_template = str(requested_path.with_suffix(".%(ext)s"))
    options = {
        "outtmpl": output_template,
        "format": f"b[ext=mp4][height<={height}]/b[ext=mp4]/best",
        "noplaylist": True,
        "quiet": False,
        "no_warnings": False,
        "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
        "overwrites": not skip_existing,
        "js_runtimes": {"node": {}},
    }

    with yt_dlp.YoutubeDL(options) as downloader:
        print(f"[Background] Downloading to: {requested_path.resolve()}")
        downloader.download([MinecraftParkour])

    if requested_path.exists():
        print(f"[Background] Downloaded: {requested_path.resolve()}")
        return requested_path

    matches = list(output_directory.glob(requested_path.with_suffix("").name + ".*"))
    if matches:
        if requested_path.suffix.lower() == ".mp4":
            mp4_matches = [match for match in matches if match.suffix.lower() == ".mp4"]
            if mp4_matches:
                print(f"[Background] Downloaded: {mp4_matches[0].resolve()}")
                return mp4_matches[0]
        print(f"[Background] Downloaded: {matches[0].resolve()}")
        return matches[0]

    raise RuntimeError(f"YouTube download finished but no file was found near {requested_path}")


if __name__ == "__main__":
    YoutubeMinecraftParkour(MinecraftParkour, filename="MinecraftVid.mp4")
