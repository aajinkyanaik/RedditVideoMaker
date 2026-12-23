import configparser
import os
import pathlib
import random
import subprocess
import time
from pathlib import Path

import faster_whisper
import imageio_ffmpeg
import moviepy.config as moviepy_config
import moviepy.editor
import moviepy.video.fx.all as vfx
import praw.models

import Background
import Reddit
import TextParser
import Voices
from Network import ensure_network

moviepy_config.FFMPEG_BINARY = imageio_ffmpeg.get_ffmpeg_exe()


class VideoMaker:
    def __init__(
        self, Subreddit: str = "", Multi: bool = False, TitleOnly: bool = False
    ) -> None:
        self.reddit = Reddit.Reddit()
        self.UseMultipleSubreddits: bool = Multi
        self.TitleOnly = TitleOnly
        self.UsedURL = False  # True when self.GetSubmissionURL is used
        self.Subreddit: str | praw.models.Subreddit = self.SubredditGetterHelper(
            Subreddit
        )
        self.OGText: str = ""
        self.Text: str = ""
        self.VoiceText: str = ""
        self.Replace: tuple[str, ...] = ("'", "aita", "AITA")
        self.ReplaceWith: tuple[str, ...] = ("'", "am I the asshole", "Am I The Asshole")
        self.TiktokPath: str | pathlib.Path = ""
        self.gTTSPath: str | pathlib.Path = ""
        self.PyPath: str | pathlib.Path = ""
        self.PiperPath: str | pathlib.Path = ""
        self.KokoroPath: str | pathlib.Path = ""

    def SubredditGetterHelper(
        self, Subreddit: str | praw.models.Subreddit = ""
    ) -> str | praw.models.Subreddit:
        if isinstance(Subreddit, praw.models.Subreddit):
            return Subreddit
        if Subreddit and Subreddit != "random":
            return Subreddit
        return self.reddit.getRandomSubreddit(UseMulti=self.UseMultipleSubreddits)

    """
    (For reference)
    self.Submission = Submission
    self.SubmissionTitle = Submission.title
    self.SubmissionScore = Submission.score
    self.SubmissionCommentAmount = Submission.num_comments
    self.SubmissionAuthorName = Submission.author.name 
    self.SubmissionCommentsForest = Submission.comments
    self.SubmissionNSFW = Submission.over_18
    self.SubmissionBody = Submission.selftext
    self.SubmissionBodyOnly = Submission.is_self
    self.SubmissionLink = Submission.url
    self.SubmissionModPost = Submission.stickied
    """

    def GetSubmission(
        self,
        Subreddit: str | praw.models.Subreddit = "",
        Sortby: str = "h",
        limit: int = 20,
        ScoreGreaterThan: int = 0,
    ) -> None:
        if not Subreddit:  # if subreddit param is a empty str
            Subreddit = self.Subreddit
        self.reddit.getSubmissionSubreddit(
            self.SubredditGetterHelper(Subreddit), Sortby=Sortby, limit=limit
        )
        SubmissionBool = False
        if not self.TitleOnly:  # Submission body matters
            SubmissionBool = not bool(
                self.reddit.SubmissionBodyOnly
            )  # is True if no submission body
        elif self.TitleOnly:  # submission body doesn't matter, title matters
            SubmissionBool = not bool(self.reddit.SubmissionTitle)  # is True if not a title
        while self.reddit.SubmissionModPost or SubmissionBool:  # mod post or no submission
            print(
                "The post is not a submission only post.\n"
                if not self.reddit.SubmissionBodyOnly
                else "The post is stickied. (Probably a mod post!)\n"
                if self.reddit.SubmissionModPost
                else "\r",
                end="",
            )
            print(
                f"The post is: {self.reddit.Submission.shortlink} (or https://www.reddit.com{self.reddit.Submission.permalink})"
            )
            print("Getting a submission again")
            self.reddit.getSubmissionSubreddit(
                self.SubredditGetterHelper(Subreddit), Sortby=Sortby, limit=limit
            )
        print(
            f"The post is: {self.reddit.Submission.shortlink} (or https://www.reddit.com{self.reddit.Submission.permalink})"
        )
        self.Reroll(Sortby=Sortby, limit=limit)

    def GetSubmissionURL(self, URL: str) -> bool:
        self.reddit.getSubmissionURL(URL)
        self.UsedURL = True
        self.Subreddit = (
            self.reddit.Submission.subreddit
        )  # The subreddit parameter in __init__ is overridden
        print(
            f"The post is: {self.reddit.Submission.shortlink} (or https://www.reddit.com{self.reddit.Submission.permalink})"
        )
        self.OGText = f"{self.reddit.SubmissionTitle}\n\n\n{self.reddit.SubmissionBody}"
        if self.TitleOnly:
            self.OGText = f"{self.reddit.SubmissionTitle}"  # i just like f-strings lol
        self.Text = self.OGText
        for x, y in zip(self.Replace, self.ReplaceWith, strict=True):
            self.Text = self.Text.replace(x, y)
        return False  # return is used in self.Voice - acts same as self.Reroll

    def Reroll(
        self,
        Subreddit: str | praw.models.Subreddit = "",
        Sortby: str = "h",
        limit: int = 20,
    ) -> bool:
        Reroll = input("R for reroll, else press enter\n")
        Rerolled = False
        while "r" in Reroll.lower():
            Rerolled = True
            self.GetSubmission(Subreddit=Subreddit, Sortby=Sortby, limit=limit)
            Reroll = input("R for reroll, else press enter\n")
            if "r" in Reroll.lower():
                break
        self.OGText = f"{self.reddit.SubmissionTitle}\n\n\n{self.reddit.SubmissionBody}"
        self.Text = self.OGText
        for x, y in zip(self.Replace, self.ReplaceWith, strict=True):
            self.Text = self.Text.replace(x, y)
        return Rerolled  # return is used in self.Voice

    def Voice(
        self,
        Voice: str | None = None,
        Repeats: int = 1,
        CreateALL: bool = False,
        Rate: int = 200,
        Backend: str = "tiktok",
        VoiceModel: str = "",
    ) -> None:
        self.VoiceText = TextParser.ManualParser(self.Text)
        # self.VoiceText = self.Text
        if not self.UsedURL:
            print("Last chance to reroll!")
            if self.Reroll():
                self.VoiceText = TextParser.ManualParser(self.Text)
        TTSs = Voices.TTS(self.VoiceText)
        if CreateALL:
            all_voices = TTSs.CreateALLTiktokVoices()
            self.TiktokPath = all_voices
        elif Backend.lower() == "piper":
            if not VoiceModel:
                raise ValueError("tts.voice_model is required for the piper backend.")
            self.PiperPath = TTSs.PiperTTS(model_path=VoiceModel, Repeat=Repeats)
        elif Backend.lower() == "gtts":
            self.gTTSPath = TTSs.GoogleTranslateTTS(Repeat=Repeats)
        elif Backend.lower() == "kokoro":
            self.KokoroPath = TTSs.KokoroTTS(voice=VoiceModel or "am_adam")
        elif Backend.lower() == "pyttsx3":
            self.PyPath = TTSs.PyTTS(Repeat=Repeats, Rate=Rate, VoiceID=Voice or None)
        else:
            generated = TTSs.TiktokTTS(Voice=Voice or "en_uk_003", Repeat=Repeats)
            if isinstance(generated, tuple):
                raise RuntimeError(f"TikTok TTS failed: {generated}")
            self.TiktokPath = generated


if __name__ == "__main__":  # driver code
    print("[RedditVideoMaker] Starting main.py")
    ConfigPath = Path(__file__).resolve().parent / "config.ini"
    if not ConfigPath.is_file():
        raise SystemExit(f"Missing {ConfigPath}. Run configure.py, then premain.py.")
    print(f"[Config] Loading {ConfigPath}")
    Config = configparser.ConfigParser()
    Config.read(ConfigPath, encoding="utf-8")
    FinalVidName = Config["general"]["output_name"]
    FinalVidsDir = Config["general"]["output_directory"]
    Subreddits = Config["content"]["subreddits"]
    PostURL = Config["content"]["post_url"].strip()
    UseMultiple = Config["content"].getboolean("use_multiple_subreddits")
    TitleOnly = Config["content"].getboolean("title_only")
    SortBy = Config["content"]["sort_by"]
    Limit = Config["content"].getint("submission_limit") or 20
    Backend = Config["tts"]["voice_backend"].lower()
    VoiceModel = Config["tts"]["voice_model"].strip()
    TikTokVoice = Config["tts"]["tiktok_voice"]
    TTSRepeats = Config["tts"].getint("tts_repeats") or 1
    PyTTSRate = Config["tts"].getint("pyttsx3_rate") or 200
    PyTTSVoiceID = Config["tts"]["pyttsx3_voice_id"].strip()
    BackgroundURL = Config["background"]["youtube_url"]
    BackgroundFile = Config["background"]["background_file"]
    WhisperModelName = Config["whisper"]["model"]
    WhisperDevice = Config["whisper"]["device"]
    WhisperComputeType = Config["whisper"]["compute_type"]
    WhisperBeamSize = Config["whisper"].getint("beam_size") or 10
    SubtitleFont = Config["subtitles"]["font"]
    SubtitleColor = Config["subtitles"]["color"]
    SubtitleStroke = Config["subtitles"]["stroke_color"]
    SubtitleStrokeWidth = int(
        float(Config["subtitles"].get("stroke_width", "1")) or 1
    )
    RenderHeight = Config["render"].getint("height") or 1080
    FPS = Config["render"].getint("fps") or 30
    Threads = Config["render"].getint("threads") or (os.cpu_count() or 1)
    if UseMultiple is None:
        UseMultiple = False
    if TitleOnly is None:
        TitleOnly = False
    ensure_network()
    print("[Network] Preflight passed.")
    print(
        f"[Configuration] backend={Backend}, whisper={WhisperModelName}, "
        f"background={BackgroundFile}, output={FinalVidsDir}/{FinalVidName}"
    )
    TimeStart = time.perf_counter()
    if not os.path.exists(f".\\{FinalVidsDir}\\"):
        print(f"Creating .\\{FinalVidsDir}\\")
        os.mkdir(f".\\{FinalVidsDir}\\")
    if not os.path.exists(BackgroundFile):
        print(f"[Download] Background missing; downloading {BackgroundURL}")
        Background.YoutubeMinecraftParkour(BackgroundURL, filename=BackgroundFile)
    print(f"[Background] Using {Path(BackgroundFile).resolve()}")
    maker = VideoMaker(Subreddits, Multi=UseMultiple, TitleOnly=TitleOnly)
    if PostURL:
        print(f"[Reddit] Loading post URL: {PostURL}")
        maker.GetSubmissionURL(PostURL)
    else:
        print(f"[Reddit] Selecting submission from: {Subreddits}")
        maker.GetSubmission(Subreddits, Sortby=SortBy, limit=Limit)
    CustomNarration = Config["text"].get("custom_narration", "").strip()
    if CustomNarration:
        maker.Text = CustomNarration
        maker.OGText = CustomNarration
    VoiceSelection = TikTokVoice if Backend == "tiktok" else (PyTTSVoiceID or None)
    maker.Voice(
        VoiceSelection,
        Repeats=TTSRepeats,
        Rate=PyTTSRate,
        Backend=Backend,
        VoiceModel=VoiceModel,
    )
    TTSChoice = {
        "tiktok": getattr(maker, "TiktokPath", ""),
        "gtts": getattr(maker, "gTTSPath", ""),
        "kokoro": getattr(maker, "KokoroPath", ""),
        "pyttsx3": getattr(maker, "PyPath", ""),
        "piper": getattr(maker, "PiperPath", ""),
    }[Backend]
    if not TTSChoice:
        raise RuntimeError(f"Voice backend '{Backend}' did not create an audio file.")
    TTSClip = moviepy.editor.AudioFileClip(str(TTSChoice))
    print(f"[TTS] Using {Path(TTSChoice).resolve()} ({TTSClip.duration:.2f}s)")
    TTSClipDuration = TTSClip.duration  # duration in seconds
    BackgroundClip = moviepy.editor.VideoFileClip(
        str(Path(__file__).resolve().parent / BackgroundFile)
    )
    BackgroundClipDuration = BackgroundClip.duration
    RandomStartPoint = random.randint(0, int(BackgroundClipDuration - TTSClipDuration))
    BackgroundClip = BackgroundClip.subclip(RandomStartPoint, RandomStartPoint + TTSClipDuration)
    w, h = BackgroundClip.size
    # print(f"16/9 is {16/9}, 9/16 is {9/16}")
    # print(w, h, w/h, h/w)
    NewWidth = h * (h / w)
    NewHeight = w * (h / w)  # height should be the same
    # print(NewWidth, NewHeight, NewWidth/NewHeight, NewHeight/NewWidth)
    XTranslate1 = w / 2 - NewWidth / 2  # translate to center it
    # x = width
    # y = height
    BackgroundClip = BackgroundClip.fx(
        vfx.crop,  # pyright: ignore[reportAttributeAccessIssue]
        x1=0 + XTranslate1,
        y1=0,
        x2=NewWidth + XTranslate1,
        y2=NewHeight,
    )
    SubtitlesText = maker.VoiceText
    WhisperAudioFile = f".\\{FinalVidsDir}\\{FinalVidName}.mp3"
    TTSClip.write_audiofile(WhisperAudioFile)
    print(f"[Whisper] Wrote temporary audio: {Path(WhisperAudioFile).resolve()}")
    print("Using (faster) Whisper to make subtitles...")
    model = faster_whisper.WhisperModel(
        WhisperModelName, device=WhisperDevice, compute_type=WhisperComputeType
    )
    print(
        f"[Whisper] Loading model={WhisperModelName}, "
        f"device={WhisperDevice}, compute_type={WhisperComputeType}"
    )
    segments, info = model.transcribe(
        WhisperAudioFile, beam_size=WhisperBeamSize, language="en", word_timestamps=True
    )
    print("Transcribing done! Making Subtitle file...")
    WhisperSubtitlesList = []
    Count = 0
    for segment in segments:
        if segment.words is None:
            continue
        for word in segment.words:
            Count += 1
            WhisperSubtitlesList.append(
                f"{word.start} --> {word.end}:{word.word}"
            )  # basically like a .srt file format
    print("Done creating subtitle file contents!")
    with open("SubtitlesReference.txt", "w") as f:
        f.write(maker.VoiceText.replace(" ", "\n"))
        f.flush()
        os.fsync(f.fileno())
    print("Done with subtitle file generation!")
    print(f"[Subtitle] Reference: {Path('SubtitlesReference.txt').resolve()}")
    print("opening subtitle file for manual editing")
    subprocess.run(["code", f"{os.getcwd()}\\SubtitlesReference.txt", "-r"], shell=True)
    WhisperSubtitleLines = TextParser.ManualParser(
        "\n".join(WhisperSubtitlesList), filename=f".\\{FinalVidsDir}\\{FinalVidName}_Subtitles.txt"
    ).split("\n")
    print("Extracting values from subtitle file")
    ParsedSubtitles: list[tuple[float, float, str]] = []
    for x in WhisperSubtitleLines:
        if not x.strip():
            continue
        Start = float(x[: x.index("-->")])
        End = float(x[x.index("--> ") + 4 : x.index(":")])
        Word = x[x.index(":") + 2 :]
        ParsedSubtitles.append((Start, End, Word))
    ColorList = list(map(lambda x: x.decode(), moviepy.editor.TextClip.list("color")))
    for x in ColorList:
        if "grey" in x or "gray" in x:
            ColorList.remove(x)
    Color = SubtitleColor
    ColorStroke = SubtitleStroke
    SubtitleClips = []
    print(f"There are {len(ParsedSubtitles)} words! Generating subtitles...")
    for Start, End, Word in ParsedSubtitles:
        SubtitleClip = (
            moviepy.editor.TextClip(
                Word,
                color=Color,
                font=SubtitleFont,
                stroke_color=ColorStroke,
                method="caption",
                stroke_width=SubtitleStrokeWidth,
                size=(w / 1.2, h / 12),
            )
            .set_duration(End - Start)
            .set_position("center")
            .set_start(Start)
            .crossfadein(0.1)
        )
        # Color = random.choice(ColorList)
        SubtitleClips.append(SubtitleClip)
    print("Subtitles done!")
    BackgroundClip = BackgroundClip.fx(vfx.resize, height=RenderHeight)  # pyright: ignore[reportAttributeAccessIssue]
    w, h = BackgroundClip.size
    BackgroundClip = moviepy.editor.CompositeVideoClip(
        [BackgroundClip, *SubtitleClips], use_bgclip=True
    )
    BackgroundClip = BackgroundClip.set_audio(TTSClip)
    # On my computer these work best (with a mp4 file extension): (a=audio codec, v=video codec)
    # aac (a)
    # libx264 (v)
    # h264_nvenc (v)
    # libvpx-vp9 (v)
    TimeWriteStart = time.perf_counter()
    BackgroundClip.write_videofile(
        f".\\{FinalVidsDir}\\{FinalVidName}.mp4",
        threads=Threads,
        audio_codec=Config["render"]["audio_codec"],
        codec=Config["render"]["video_codec"],
        fps=FPS,
    )
    # BackgroundClip.write_videofile(f"TEST.webm", threads=8)
    VideoTime = time.perf_counter() - TimeWriteStart
    TotalTime = time.perf_counter() - TimeStart
    print(f"Video created in {VideoTime} seconds! :)")
    print(f"Total script time: {TotalTime} seconds! :)")
    print(
        f"[Output] Video written to "
        f"{(Path(FinalVidsDir).resolve() / f'{FinalVidName}.mp4')}"
    )
    BackgroundClip.close()
    TTSClip.close()
    print(Color, ColorStroke)
