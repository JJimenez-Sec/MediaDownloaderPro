"""Tests unitarios del núcleo (sin red, sin GUI). Ejecutar: python -m unittest discover -s tests"""
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import downloader as d                      # noqa: E402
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
        c = d.build_ytdlp_cmd(req(mode="Audio", audio_format="FLAC", template="%(title)s"), "yt-dlp", None)
        self.assertIn("-x", c)
        self.assertEqual(c[c.index("--audio-format") + 1], "flac")
        self.assertTrue(c[c.index("-o") + 1].endswith("%(title)s.%(ext)s"))   # añade la extensión
        self.assertNotIn("--ffmpeg-location", c)
        self.assertIn("--embed-thumbnail", c)
        c2 = d.build_ytdlp_cmd(req(mode="Audio", audio_format="WAV"), "yt-dlp", None)
        self.assertNotIn("--embed-thumbnail", c2)

    def test_playlist_items(self):
        c = d.build_ytdlp_cmd(req(playlist_mode="all", playlist_items="1-3, 5"), "yt-dlp", None)
        self.assertIn("--yes-playlist", c)
        self.assertEqual(c[c.index("--playlist-items") + 1], "1-3,5")

    def test_spotdl(self):
        c = d.build_spotdl_cmd(req(engine=d.ENGINE_SPOTDL, mode="Audio", audio_format="MP3"), "spotdl", "ff")
        self.assertEqual(c[:3], ["spotdl", "download", "https://youtu.be/abc.def"])
        self.assertEqual(c[c.index("--bitrate") + 1], "320k")


class FilePath(unittest.TestCase):
    def test_extract(self):
        self.assertEqual(d.extract_filepath("[download] Destination: C:\\a\\b.mp4"), "C:\\a\\b.mp4")
        self.assertEqual(d.extract_filepath('[Merger] Merging formats into "C:\\a\\b.mp4"'), "C:\\a\\b.mp4")
        self.assertIsNone(d.extract_filepath("[download] Destination: C:\\a\\b.en.vtt"))
        self.assertIsNone(d.extract_filepath("[info] otra cosa"))


class FakeDownloader:
    def __init__(self):
        self.calls, self.cancelled = [], threading.Event()

    def run(self, r, on_progress, on_log):
        self.calls.append(r.url)
        on_progress(50.0, "50%")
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
    def make(self):
        self.idle = threading.Event()
        self.done = []
        fd = FakeDownloader()
        m = qm.QueueManager(lambda i: None, lambda s: None, self.done.append, self.idle.set, fd)
        return m, fd

    def test_sequence_and_errors(self):
        m, fd = self.make()
        for u in ("https://a.com/1", "https://a.com/fail", "https://a.com/3"):
            m.add(req(url=u), u)
        self.assertTrue(self.idle.wait(5))
        self.assertEqual([i.status for i in m.items], [qm.DONE, qm.ERROR, qm.DONE])
        self.assertEqual(m.batch_done, 2)
        self.assertEqual(m.items[1].error, "boom")
        self.assertEqual(m.items[0].filepath, "file.mp4")

    def test_cancel_and_restart(self):
        m, fd = self.make()
        it = m.add(req(url="https://a.com/slow"), "s")
        m.add(req(url="https://a.com/2"), "2")
        time.sleep(0.3)
        m.cancel_all()
        self.assertTrue(self.idle.wait(5))
        self.assertEqual(it.status, qm.CANCELLED)
        self.assertEqual(m.items[1].status, qm.CANCELLED)
        # tras quedar ocioso, un nuevo add debe arrancar de nuevo
        self.idle.clear()
        it3 = m.add(req(url="https://a.com/ok"), "ok")
        self.assertTrue(self.idle.wait(5))
        self.assertEqual(it3.status, qm.DONE)


if __name__ == "__main__":
    unittest.main()
