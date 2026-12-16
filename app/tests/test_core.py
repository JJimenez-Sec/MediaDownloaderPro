"""Tests unitarios del núcleo (sin red, sin GUI). Ejecutar: python -m unittest discover -s tests"""
import io
import os
import ssl
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import dependencies as deps                 # noqa: E402
from core import downloader as d                      # noqa: E402
from core import paths as p                           # noqa: E402
from core import queue_manager as qm                  # noqa: E402


def req(**kw):
    base = dict(url="https://youtu.be/abc.def", engine=d.ENGINE_YTDLP, mode="Video", out_dir="out")
    base.update(kw)
    return d.DownloadRequest(**base)


class DetectEngine(unittest.TestCase):
    def test_spotify(self):
        for u in ("https://open.spotify.com/track/1", "https://open.spotify.com/album/2?si=x",
                  "https://open.spotify.com/playlist/3"):
            self.assertEqual(d.detect_engine(u), d.ENGINE_SPOTDL)

    def test_others(self):
        for u in ("https://www.youtube.com/watch?v=1", "https://soundcloud.com/a/b", "https://www.tiktok.com/@u/video/1"):
            self.assertEqual(d.detect_engine(u), d.ENGINE_YTDLP)

    def test_invalid(self):
        for u in ("", "hola", "ftp://x.com/a", "http://", "https://nodot", "https://a b.com"):
            self.assertIsNone(d.detect_engine(u))


class Formats(unittest.TestCase):
    FORMATS = [
        {"vcodec": "vp09.0", "acodec": "none", "height": 2160, "fps": 60, "tbr": 9000},
        {"vcodec": "avc1.64", "acodec": "none", "height": 1080, "fps": 30, "tbr": 3000},
        {"vcodec": "avc1.64", "acodec": "none", "height": 1080, "fps": 60, "tbr": 4000},
        {"vcodec": "none", "acodec": "opus", "abr": 160},
        {"vcodec": "none", "acodec": "mp4a.40", "abr": 128},
    ]

    def test_video_options(self):
        o = d._video_options(self.FORMATS)
        self.assertEqual(len(o), 2)
        self.assertTrue(o[0].label.startswith("★ Máxima: 2160p"))
        self.assertEqual(o[0].selector, "bestvideo+bestaudio/best")
        self.assertIn("60 fps", o[1].label)          # elige el mejor fps a 1080p
        self.assertIn("height<=1080", o[1].selector)

    def test_best_audio(self):
        self.assertEqual(d._best_audio(self.FORMATS), "160 kbps · OPUS")

    def test_audio_options_rank_and_lossless_detection(self):
        yt_formats = [
            {"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 129, "asr": 44100},
            {"format_id": "251", "vcodec": "none", "acodec": "opus", "abr": 125, "asr": 48000},
            {"format_id": "249", "vcodec": "none", "acodec": "opus", "abr": 50, "asr": 48000},
        ]
        opts, is_lossless = d._audio_options(yt_formats)
        self.assertFalse(is_lossless)
        self.assertEqual(len(opts), 3)
        self.assertIn("OPUS", opts[0].label)
        self.assertEqual(opts[0].selector, "251/bestaudio/best")
        self.assertIn("AAC", opts[1].label)
        self.assertEqual(opts[1].selector, "140/bestaudio/best")
        self.assertEqual(d._best_audio(yt_formats), "125 kbps · OPUS")

        bc_formats = [
            {"format_id": "mp3-320", "vcodec": "none", "acodec": "mp3", "abr": 320, "asr": 44100},
            {"format_id": "flac", "vcodec": "none", "acodec": "flac", "ext": "flac", "abr": 900, "asr": 44100},
        ]
        opts_ll, is_ll = d._audio_options(bc_formats)
        self.assertTrue(is_ll)
        self.assertIn("Lossless · FLAC", opts_ll[0].label)
        self.assertEqual(opts_ll[0].selector, "flac/bestaudio/best")
        self.assertEqual(d._best_audio(bc_formats), "Lossless · FLAC")

    def test_parse_playlist(self):
        info = d.parse_info({"_type": "playlist", "title": "L", "playlist_count": 5,
                             "entries": [{"title": "v1", "duration": 65, "formats": self.FORMATS,
                                          "thumbnail": "http://t/x.jpg"}]})
        self.assertTrue(info.is_playlist)
        self.assertEqual(info.playlist_count, 5)
        self.assertEqual(info.thumbnail, "http://t/x.jpg")
        self.assertIn("lista de 5", info.summary())


class Validation(unittest.TestCase):
    def test_ok(self):
        self.assertIsNone(d.validate_request(req(trim_start="0:30", trim_end="1:02:03", rate_limit="2M",
                                                 playlist_items="1-5,8")))

    def test_bad(self):
        self.assertIsNotNone(d.validate_request(req(url="x")))
        self.assertIsNotNone(d.validate_request(req(trim_start="abc")))
        self.assertIsNotNone(d.validate_request(req(rate_limit="fast")))
        self.assertIsNotNone(d.validate_request(req(playlist_items="a;b")))
        self.assertIsNotNone(d.validate_request(req(template="../x.%(ext)s")))


class Commands(unittest.TestCase):
    def test_video(self):
        c = d.build_ytdlp_cmd(req(video_selector="bestvideo[height<=720]+bestaudio/best[height<=720]",
                                  subs_mode="embed", trim_start="0:10", cookies_browser="firefox",
                                  rate_limit="1M"), "yt-dlp", "ffmpeg")
        self.assertIn("--merge-output-format", c)
        self.assertIn("--embed-subs", c)
        self.assertIn("--no-playlist", c)
        self.assertEqual(c[c.index("--download-sections") + 1], "*0:10-inf")
        self.assertEqual(c[c.index("--cookies-from-browser") + 1], "firefox")
        self.assertEqual(c[-1], "https://youtu.be/abc.def")

    def test_audio_and_template(self):
        c = d.build_ytdlp_cmd(req(mode="Audio", audio_format="FLAC", audio_selector="flac/bestaudio/best",
                                  template="%(title)s"), "yt-dlp", None)
        self.assertIn("-x", c)
        self.assertEqual(c[c.index("-f") + 1], "flac/bestaudio/best")
        self.assertEqual(c[c.index("--audio-format") + 1], "flac")
        self.assertNotIn("--audio-quality", c)
        self.assertTrue(c[c.index("-o") + 1].endswith("%(title)s.%(ext)s"))   # añade la extensión
        self.assertNotIn("--ffmpeg-location", c)
        self.assertIn("--embed-thumbnail", c)

        c2 = d.build_ytdlp_cmd(req(mode="Audio", audio_format="WAV"), "yt-dlp", None)
        self.assertNotIn("--embed-thumbnail", c2)
        self.assertNotIn("--audio-quality", c2)

        c3 = d.build_ytdlp_cmd(req(mode="Audio", audio_format="MP3", audio_quality="320",
                                   audio_selector="251/bestaudio/best"), "yt-dlp", None)
        self.assertEqual(c3[c3.index("-f") + 1], "251/bestaudio/best")
        self.assertEqual(c3[c3.index("--audio-quality") + 1], "320K")

        c4 = d.build_ytdlp_cmd(req(mode="Audio", audio_format="MP3", audio_quality="vbr0"), "yt-dlp", None)
        self.assertEqual(c4[c4.index("--audio-quality") + 1], "0")

    def test_playlist_items(self):
        c = d.build_ytdlp_cmd(req(playlist_mode="all", playlist_items="1-3, 5"), "yt-dlp", None)
        self.assertIn("--yes-playlist", c)
        self.assertEqual(c[c.index("--playlist-items") + 1], "1-3,5")

    def test_spotdl(self):
        c = d.build_spotdl_cmd(req(engine=d.ENGINE_SPOTDL, mode="Audio", audio_format="MP3"), "spotdl", "ff")
        self.assertEqual(c[:4], ["spotdl", "download", "https://youtu.be/abc.def", "--simple-tui"])
        self.assertEqual(c[c.index("--bitrate") + 1], "320k")


class ProgressParsing(unittest.TestCase):
    def test_ytdlp_progress_variants(self):
        pct, txt = d.parse_ytdlp_progress("[PROG]  42.3%|  3.2MiB/s| 00:12")
        self.assertAlmostEqual(pct, 42.3)
        self.assertIn("42.3%", txt)
        self.assertIn("3.2MiB/s", txt)
        self.assertIn("ETA 00:12", txt)

        pct_approx, txt_approx = d.parse_ytdlp_progress("[PROG] ~ 88.5%|N/A|Unknown", "[1/3] ")
        self.assertAlmostEqual(pct_approx, 88.5)
        self.assertTrue(txt_approx.startswith("[1/3] 88.5%"))
        self.assertNotIn("N/A", txt_approx)
        self.assertNotIn("Unknown", txt_approx)

        pct_na, txt_na = d.parse_ytdlp_progress("[PROG] NA%| 1.0MiB/s|NA")
        self.assertIsNone(pct_na)
        self.assertIn("Descargando", txt_na)
        self.assertIn("1.0MiB/s", txt_na)

        pct_fb, txt_fb = d.parse_ytdlp_progress("[download]  65.0% of ~12.4MiB at 2.1MiB/s ETA 00:05")
        self.assertAlmostEqual(pct_fb, 65.0)
        self.assertIn("2.1MiB/s", txt_fb)

        for line in ("[Merger] Merging formats into \"a.mp4\"", "[ExtractAudio] Destination: a.mp3",
                     "[EmbedThumbnail] ffmpeg: Adding thumbnail to \"a.mp3\""):
            pct_pp, txt_pp = d.parse_ytdlp_progress(line)
            self.assertIsNone(pct_pp)
            self.assertIn("ffmpeg", txt_pp.lower())

    def test_spotdl_progress(self):
        state = {"total": 0, "done": 0}
        res = d.parse_spotdl_line("\x1b[32mFound 4 songs in Playlist\x1b[0m", state)
        self.assertEqual(res[0], 0.0)
        self.assertEqual(state["total"], 4)

        res2 = d.parse_spotdl_line('Downloaded "Artist - 100% Pure Love": https://...', state)
        self.assertAlmostEqual(res2[0], 25.0)
        self.assertIn("1/4", res2[1])

        res3 = d.parse_spotdl_line('Downloaded "Artist - Track 2": https://...', state)
        self.assertAlmostEqual(res3[0], 50.0)

        single = {"total": 0, "done": 0}
        d.parse_spotdl_line("Found 1 song in Track", single)
        self.assertIsNone(d.parse_spotdl_line('Downloaded "Artist - 100% Love"', single)[0])
        self.assertIsNone(d.parse_spotdl_line("Searching for query...", single)[0])
        # Porcentaje aleatorio no reconocido como progreso si no es línea de estado
        self.assertIsNone(d.parse_spotdl_line("Title with 99% text", single))


class FilePath(unittest.TestCase):
    def test_extract(self):
        self.assertEqual(d.extract_filepath("[download] Destination: C:\\a\\b.mp4"), "C:\\a\\b.mp4")
        self.assertEqual(d.extract_filepath('[Merger] Merging formats into "C:\\a\\b.mp4"'), "C:\\a\\b.mp4")
        self.assertIsNone(d.extract_filepath("[download] Destination: C:\\a\\b.en.vtt"))
        self.assertIsNone(d.extract_filepath("[info] otra cosa"))


class PathsAndDeps(unittest.TestCase):
    def test_standard_paths_windows(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": td}), mock.patch.object(p.sys, "platform", "win32"):
                base = Path(td) / p.DATA_NAME
                self.assertEqual(p.app_dir(), base)
                self.assertEqual(p.bin_dir(), base / "bin")
                self.assertEqual(p.logs_dir(), base / "logs")
                self.assertEqual(p.cache_dir(), base / "cache")
                self.assertEqual(p.config_file(), base / "config.json")
                self.assertEqual(p.history_file(), base / "history.json")
                p.ensure_app_dirs()
                for sub in (p.app_dir(), p.bin_dir(), p.logs_dir(), p.cache_dir()):
                    self.assertTrue(sub.is_dir())

    def test_ssl_and_find_tool(self):
        self.assertIsInstance(deps._ssl_context(), ssl.SSLContext)
        with tempfile.TemporaryDirectory() as td:
            bdir = Path(td) / "bin"
            bdir.mkdir()
            exe = bdir / f"yt-dlp{deps.EXE}"
            exe.write_bytes(b"MZ")
            with mock.patch.object(deps, "bin_dir", return_value=bdir):
                self.assertEqual(deps.find_tool("yt-dlp"), str(exe))

    def test_extract_zip_binaries_and_failures(self):
        with tempfile.TemporaryDirectory() as td:
            bdir = Path(td) / "bin"
            zpath = Path(td) / "ffmpeg.zip"
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("ffmpeg-build/bin/ffmpeg.exe", b"FFMPEG-BIN")
                zf.writestr("ffmpeg-build/bin/ffprobe.exe", b"FFPROBE-BIN")
                zf.writestr("ffmpeg-build/README.txt", b"ignore")
            with mock.patch.object(deps, "bin_dir", return_value=bdir):
                deps._extract_zip_binaries(zpath, {"ffmpeg.exe", "ffprobe.exe"}, "ffmpeg.exe",
                                           lambda: False, require_bin_parent=True)
                self.assertEqual((bdir / "ffmpeg.exe").read_bytes(), b"FFMPEG-BIN")
                self.assertEqual((bdir / "ffprobe.exe").read_bytes(), b"FFPROBE-BIN")
                self.assertEqual(list(bdir.glob("*.part")), [])

            bad_zip = Path(td) / "bad.zip"
            bad_zip.write_bytes(b"not a zip")
            with mock.patch.object(deps, "bin_dir", return_value=bdir):
                with self.assertRaises(deps.InstallError):
                    deps._extract_zip_binaries(bad_zip, {"ffmpeg.exe"}, "ffmpeg.exe",
                                               lambda: False, require_bin_parent=True)

            missing_zip = Path(td) / "missing.zip"
            with zipfile.ZipFile(missing_zip, "w") as zf:
                zf.writestr("ffmpeg-build/bin/ffprobe.exe", b"ONLY-PROBE")
            with mock.patch.object(deps, "bin_dir", return_value=bdir):
                with self.assertRaises(deps.InstallError):
                    deps._extract_zip_binaries(missing_zip, {"ffmpeg.exe", "ffprobe.exe"}, "ffmpeg.exe",
                                               lambda: False, require_bin_parent=True)

    def test_match_spotdl_asset(self):
        assets = [
            {"name": "spotdl-4.2.8-linux", "browser_download_url": "https://x/linux"},
            {"name": "spotdl-4.2.8-win32.exe", "browser_download_url": "https://x/win"},
            {"name": "spotdl-4.2.8-darwin", "browser_download_url": "https://x/mac"},
        ]
        self.assertEqual(deps._match_spotdl_asset(assets, is_win=True)["name"], "spotdl-4.2.8-win32.exe")
        self.assertEqual(deps._match_spotdl_asset(assets, is_win=False)["name"], "spotdl-4.2.8-darwin")
        fallback = [{"name": "spotdl-windows-x64.exe", "browser_download_url": "https://x/w64"}]
        self.assertEqual(deps._match_spotdl_asset(fallback, is_win=True)["name"], "spotdl-windows-x64.exe")

    def test_download_progress_content_length_and_unknown(self):
        class FakeResp(io.BytesIO):
            def __init__(self, data: bytes, length: str | None):
                super().__init__(data)
                self.headers = {"Content-Length": length} if length is not None else {}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "a.bin"
            seen_known = []
            with mock.patch.object(deps, "http_open", return_value=FakeResp(b"x" * 1000, "1000")):
                deps._download("https://example.com/a", dest, "a", lambda f, t: seen_known.append((f, t)),
                               lambda: False)
            self.assertTrue(any(f == 1.0 and "100%" in t for f, t in seen_known))

            seen_unknown = []
            with mock.patch.object(deps, "http_open", return_value=FakeResp(b"y" * 512, None)):
                deps._download("https://example.com/b", dest, "b", lambda f, t: seen_unknown.append((f, t)),
                               lambda: False)
            self.assertTrue(seen_unknown and all(f is None for f, _ in seen_unknown))


class FakeDownloader:
    def __init__(self, gate: threading.Event | None = None, emit_ffmpeg: bool = False):
        self.calls, self.cancelled = [], threading.Event()
        self.gate = gate
        self.emit_ffmpeg = emit_ffmpeg

    def run(self, r, on_progress, on_log):
        if self.gate:
            self.gate.wait(5)
        self.calls.append(r.url)
        on_progress(50.0, "50%")
        if self.emit_ffmpeg:
            on_progress(100.0, "100%")
            on_progress(None, "Procesando con ffmpeg…")
        if r.url.endswith("fail"):
            raise d.DownloadError("boom")
        if r.url.endswith("slow"):
            self.cancelled.clear()
            if self.cancelled.wait(5):
                raise d.DownloadCancelled()
        return "file.mp4"

    def cancel(self):
        self.cancelled.set()


class Queue(unittest.TestCase):
    def make(self, gate: threading.Event | None = None, emit_ffmpeg: bool = False):
        self.idle = threading.Event()
        self.done = []
        self.updates = []
        fd = FakeDownloader(gate, emit_ffmpeg=emit_ffmpeg)
        m = qm.QueueManager(self.updates.append, lambda s: None, self.done.append, self.idle.set, fd)
        return m, fd

    def test_sequence_and_errors(self):
        gate = threading.Event()
        m, fd = self.make(gate)
        for u in ("https://a.com/1", "https://a.com/fail", "https://a.com/3"):
            m.add(req(url=u), u)
        gate.set()
        self.assertTrue(self.idle.wait(5))
        self.assertEqual([i.status for i in m.items], [qm.DONE, qm.ERROR, qm.DONE])
        self.assertEqual(m.batch_done, 2)
        self.assertEqual(m.items[1].error, "boom")
        self.assertEqual(m.items[1].pct, 0.0)
        self.assertEqual(m.items[0].filepath, "file.mp4")

    def test_mode_switch_not_dropped_by_throttle(self):
        m, _ = self.make(emit_ffmpeg=True)
        m.add(req(url="https://a.com/1"), "1")
        self.assertTrue(self.idle.wait(5))
        pcts = [u.pct for u in self.updates if u.status == qm.RUNNING]
        self.assertIn(100.0, pcts)
        self.assertIn(None, pcts)

    def test_cancel_and_restart(self):
        m, fd = self.make()
        it = m.add(req(url="https://a.com/slow"), "s")
        m.add(req(url="https://a.com/2"), "2")
        time.sleep(0.3)
        m.cancel_all()
        self.assertTrue(self.idle.wait(5))
        self.assertEqual(it.status, qm.CANCELLED)
        self.assertEqual(it.pct, 0.0)
        self.assertEqual(m.items[1].status, qm.CANCELLED)
        # tras quedar ocioso, un nuevo add debe arrancar de nuevo
        self.idle.clear()
        it3 = m.add(req(url="https://a.com/ok"), "ok")
        self.assertTrue(self.idle.wait(5))
        self.assertEqual(it3.status, qm.DONE)


class Instagram(unittest.TestCase):
    def test_url_helpers(self):
        carousel = "https://www.instagram.com/p/DWWTnQqDQ0d/?img_index=2&gwpx=MW8wMHFjeHV2aG16NQ=="
        self.assertTrue(d.is_instagram_url(carousel))
        self.assertTrue(d.is_instagram_post(carousel))
        self.assertEqual(d.instagram_img_index(carousel), 2)

        user_post = "https://instagram.com/trending.estudio/p/DWWTnQqDQ0d/?img_index=3#frag"
        self.assertTrue(d.is_instagram_url(user_post))
        self.assertTrue(d.is_instagram_post(user_post))
        self.assertEqual(d.instagram_img_index(user_post), 3)

        tv = "https://www.instagram.com/tv/BkfuX9UB-eK/"
        self.assertTrue(d.is_instagram_url(tv))
        self.assertTrue(d.is_instagram_post(tv))
        self.assertIsNone(d.instagram_img_index(tv))

        reel = "https://www.instagram.com/reel/Chunk8-jurw/?img_index=0"
        self.assertTrue(d.is_instagram_url(reel))
        self.assertFalse(d.is_instagram_post(reel))
        self.assertIsNone(d.instagram_img_index(reel))

        spoofed = "https://evil-instagram.com/p/ABC/?img_index=2"
        self.assertFalse(d.is_instagram_url(spoofed))
        self.assertFalse(d.is_instagram_post(spoofed))
        self.assertIsNone(d.instagram_img_index(spoofed))

    def test_commands_instagram(self):
        c_idx = d.build_ytdlp_cmd(
            req(url="https://www.instagram.com/p/DWWTnQqDQ0d/?img_index=2&gwpx=abc"),
            "yt-dlp", "ffmpeg",
        )
        self.assertEqual(c_idx[c_idx.index("--playlist-items") + 1], "2")
        self.assertNotIn("--no-playlist", c_idx)
        self.assertTrue(c_idx[c_idx.index("-o") + 1].endswith("%(title)s [%(id)s].%(ext)s"))

        c_post = d.build_ytdlp_cmd(req(url="https://www.instagram.com/p/DWWTnQqDQ0d/"), "yt-dlp", None)
        self.assertIn("--ignore-no-formats-error", c_post)
        self.assertEqual(c_post[c_post.index("--match-filter") + 1], "format_id")
        self.assertNotIn("--no-playlist", c_post)

        c_all = d.build_ytdlp_cmd(
            req(url="https://www.instagram.com/p/DWWTnQqDQ0d/", playlist_mode="all"),
            "yt-dlp", None,
        )
        self.assertIn("--yes-playlist", c_all)
        self.assertIn("--ignore-no-formats-error", c_all)
        self.assertEqual(c_all[c_all.index("--match-filter") + 1], "format_id")

        c_reel = d.build_ytdlp_cmd(req(url="https://www.instagram.com/reel/Chunk8-jurw/"), "yt-dlp", None)
        self.assertIn("--no-playlist", c_reel)
        self.assertTrue(c_reel[c_reel.index("-o") + 1].endswith("%(title)s [%(id)s].%(ext)s"))

        c_custom = d.build_ytdlp_cmd(
            req(url="https://www.instagram.com/p/DWWTnQqDQ0d/?img_index=2", template="%(uploader)s_%(title)s"),
            "yt-dlp", None,
        )
        self.assertTrue(c_custom[c_custom.index("-o") + 1].endswith("%(uploader)s_%(title)s.%(ext)s"))

    def test_parse_info_skips_photo_entries(self):
        info = d.parse_info({
            "_type": "playlist",
            "title": "Post by trending.estudio",
            "entries": [
                {"id": "photo1", "title": "Photo 1", "formats": []},
                {
                    "id": "vid2",
                    "title": "Video 2",
                    "uploader": "trending.estudio",
                    "thumbnail": "https://cdn.example/v2.jpg",
                    "formats": Formats.FORMATS,
                },
            ],
        })
        self.assertEqual(info.thumbnail, "https://cdn.example/v2.jpg")
        self.assertTrue(info.video_options[0].label.startswith("★ Máxima: 2160p"))

    def test_classify_error_instagram(self):
        tail = (
            "[download] Downloading item 5 of 5\n"
            "ERROR: [Instagram] DWWTjfyDXwF: No video formats found!; please report this issue\n"
            "[download] Finished downloading playlist: Post by trending.estudio"
        )
        self.assertEqual(
            d._classify_error(tail),
            "Esta publicación o elemento no contiene vídeo (solo imagen).",
        )

        generic_tail = (
            "[download] Downloading item 1 of 1\n"
            "ERROR: fallo inesperado del extractor\n"
            "[download] Finished downloading playlist: Post"
        )
        self.assertEqual(d._classify_error(generic_tail), "ERROR: fallo inesperado del extractor")
        self.assertIn("iniciar sesión", d._classify_error("ERROR: [Instagram] empty media response"))

    def test_analyze_instagram_flags_and_counts(self):
        import json

        fake_proc = mock.Mock(
            returncode=0,
            stderr="",
            stdout=json.dumps({
                "_type": "playlist",
                "title": "Post by trending.estudio",
                "entries": [
                    {"id": "p1", "formats": []},
                    {"id": "v2", "thumbnail": "https://cdn.example/v2.jpg", "formats": Formats.FORMATS},
                    {"id": "v3", "formats": Formats.FORMATS},
                ],
            }),
        )
        with mock.patch.object(d, "find_tool", return_value="yt-dlp"), \
                mock.patch.object(d.subprocess, "run", return_value=fake_proc) as run_mock:
            info = d.analyze("https://www.instagram.com/p/DWWTnQqDQ0d/")
        cmd = run_mock.call_args[0][0]
        self.assertIn("--ignore-no-formats-error", cmd)
        self.assertEqual(cmd[cmd.index("--playlist-end") + 1], "20")
        self.assertTrue(info.is_playlist)
        self.assertEqual(info.playlist_count, 2)

        single_proc = mock.Mock(
            returncode=0,
            stderr="",
            stdout=json.dumps({
                "_type": "playlist",
                "title": "Post by trending.estudio",
                "entries": [{"id": "v2", "formats": Formats.FORMATS}],
            }),
        )
        with mock.patch.object(d, "find_tool", return_value="yt-dlp"), \
                mock.patch.object(d.subprocess, "run", return_value=single_proc) as run_mock2:
            info2 = d.analyze("https://www.instagram.com/p/DWWTnQqDQ0d/?img_index=2&gwpx=abc")
        cmd2 = run_mock2.call_args[0][0]
        self.assertEqual(cmd2[cmd2.index("--playlist-items") + 1], "2")
        self.assertFalse(info2.is_playlist)
        self.assertEqual(info2.playlist_count, 0)


if __name__ == "__main__":
    unittest.main()
