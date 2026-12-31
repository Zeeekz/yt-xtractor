#!/usr/bin/env python3
"""Unit tests for yt-xtractor."""

import argparse
import copy
import email.message
import io
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ytxtractor  # noqa: E402


VIDEO_ID = "dQw4w9WgXcQ"
VIDEO_ID_2 = "abcdefghijk"
VIDEO_ID_3 = "bbbbbbbbbbb"
SHORT_ID = "zRWgfOtmH1U"


def raw_format(itag, mime, url, **extra):
    data = {"itag": itag, "mimeType": mime, "url": url, "bitrate": 1000000}
    data.update(extra)
    return data


def sample_adaptive():
    return [
        raw_format(
            137,
            'video/mp4; codecs="avc1.640028"',
            "https://rr1---sn.googlevideo.com/1080.mp4",
            width=1920,
            height=1080,
            qualityLabel="1080p",
            bitrate=4000000,
            contentLength="8000000",
            fps=30,
        ),
        raw_format(
            399,
            'video/mp4; codecs="av01.0.08M.08"',
            "https://rr1---sn.googlevideo.com/1080-av1.mp4",
            width=1920,
            height=1080,
            qualityLabel="1080p",
            bitrate=1600000,
            contentLength="3000000",
            fps=30,
        ),
        raw_format(
            248,
            'video/webm; codecs="vp9"',
            "https://rr1---sn.googlevideo.com/1080.webm",
            width=1920,
            height=1080,
            qualityLabel="1080p",
            bitrate=1500000,
            contentLength="2900000",
            fps=30,
        ),
        raw_format(
            136,
            'video/mp4; codecs="avc1.4D401F"',
            "https://rr1---sn.googlevideo.com/720.mp4",
            width=1280,
            height=720,
            qualityLabel="720p",
            bitrate=1000000,
            contentLength="2000000",
            fps=30,
        ),
        raw_format(
            140,
            'audio/mp4; codecs="mp4a.40.2"',
            "https://rr1---sn.googlevideo.com/audio.m4a",
            bitrate=130000,
            contentLength="300000",
        ),
        raw_format(
            251,
            'audio/webm; codecs="opus"',
            "https://rr1---sn.googlevideo.com/audio.webm",
            bitrate=136000,
            contentLength="310000",
        ),
    ]


def sample_progressive():
    return [
        raw_format(
            18,
            'video/mp4; codecs="avc1.42001E, mp4a.40.2"',
            "https://rr1---sn.googlevideo.com/360.mp4",
            width=640,
            height=360,
            qualityLabel="360p",
            bitrate=440000,
            contentLength="1400000",
            fps=30,
        )
    ]


def vertical_adaptive():
    return [
        raw_format(
            137,
            'video/mp4; codecs="avc1.640028"',
            "https://rr1---sn.googlevideo.com/vertical.mp4",
            width=1080,
            height=1920,
            qualityLabel="1080p",
            bitrate=2000000,
        ),
        raw_format(
            140,
            'audio/mp4; codecs="mp4a.40.2"',
            "https://rr1---sn.googlevideo.com/a.m4a",
            bitrate=130000,
        ),
    ]


def player_payload(
    video_id=VIDEO_ID,
    title="hello world",
    author="alice",
    length="100",
    adaptive=None,
    progressive=None,
    hls=None,
    status="OK",
    reason=None,
    is_live=False,
):
    streaming = {"formats": progressive or [], "adaptiveFormats": adaptive or []}
    if hls:
        streaming["hlsManifestUrl"] = hls
    payload = {
        "playabilityStatus": {"status": status},
        "videoDetails": {
            "videoId": video_id,
            "title": title,
            "author": author,
            "lengthSeconds": str(length),
            "isLiveContent": is_live,
        },
        "streamingData": streaming,
    }
    if reason is not None:
        payload["playabilityStatus"]["reason"] = reason
    return payload


def make_format(
    itag,
    mime,
    url,
    ext="mp4",
    width=0,
    height=0,
    quality=0,
    vcodec="",
    acodec="",
    bitrate=1000,
    content_length=0,
    fps=30,
    user_agent="test-agent",
):
    return {
        "id": str(itag),
        "itag": itag,
        "url": url,
        "mime": mime,
        "ext": ext,
        "container": ext,
        "width": width,
        "height": height,
        "fps": fps,
        "bitrate": bitrate,
        "content_length": content_length,
        "quality_label": f"{quality}p" if quality else "",
        "quality": quality,
        "vcodec": vcodec,
        "acodec": acodec,
        "codec_rank": 0,
        "user_agent": user_agent,
    }


def video_fixture(
    video_id=VIDEO_ID,
    author="alice",
    title="clip",
    date="2020-01-02",
    short=False,
    adaptive=True,
    progressive=False,
    hls=None,
):
    video = {
        "id": video_id,
        "title": title,
        "author": author,
        "date": date,
        "duration": 100,
        "is_live": False,
        "is_short": short,
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "video_formats": [],
        "audio_formats": [],
        "progressive_formats": [],
        "hls": hls,
    }
    if adaptive:
        width, height = (1080, 1920) if short else (1920, 1080)
        video["video_formats"] = [
            make_format(
                137,
                'video/mp4; codecs="avc1.640028"',
                "https://rr1---sn.googlevideo.com/v.mp4",
                "mp4",
                width,
                height,
                1080,
                "avc1",
                "",
                4000000,
                8000000,
            )
        ]
        video["audio_formats"] = [
            make_format(
                140,
                'audio/mp4; codecs="mp4a.40.2"',
                "https://rr1---sn.googlevideo.com/a.m4a",
                "m4a",
                0,
                0,
                0,
                "",
                "mp4a",
                130000,
                300000,
            )
        ]
    if progressive:
        video["progressive_formats"] = [
            make_format(
                18,
                'video/mp4; codecs="avc1.42001E, mp4a.40.2"',
                "https://rr1---sn.googlevideo.com/p.mp4",
                "mp4",
                640,
                360,
                360,
                "avc1",
                "mp4a",
                440000,
                1400000,
            )
        ]
    return video


class FakeClient:
    def __init__(self, videos, channel_videos=None, progressive=None):
        self.videos = videos
        self.channel_videos = channel_videos or {}
        self.progressive = progressive or {}

    def fetch_video(self, video_id):
        if video_id not in self.videos:
            raise ytxtractor.YTError("video unavailable: missing")
        return copy.deepcopy(self.videos[video_id])

    def fetch_channel_videos(self, channel, limit=20):
        key = channel.lstrip("@")
        if key not in self.channel_videos:
            raise ytxtractor.YTError(f"no videos found for channel {channel}")
        return list(self.channel_videos[key][:limit])

    def fetch_progressive(self, video_id):
        return copy.deepcopy(self.progressive.get(video_id, []))


def batch_args(tmpdir, **overrides):
    values = dict(
        output=Path(tmpdir),
        quality=None,
        format=None,
        audio_only=False,
        template=ytxtractor.DEFAULT_TEMPLATE,
        skip_existing=False,
        proxy=None,
        jobs=1,
        json=True,
        retries=3,
        limit=20,
        dry_run=False,
        min_size=None,
        manifest=None,
        cookie=None,
        cookie_file=None,
        cookies_from_browser=None,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def fake_download(
    url, dest, label, proxy=None, show_progress=True, quiet=False, min_size=None, user_agent=None
):
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    Path(dest).write_bytes(b"data")


def fake_mux(video_src, audio_src, dest, target):
    Path(dest).write_bytes(b"muxed")


def fake_convert(src, dest, target):
    Path(dest).write_bytes(b"converted")


class UrlParsingTests(unittest.TestCase):
    def test_extract_urls_strips_trailing_punctuation(self):
        text = (
            "watch https://www.youtube.com/watch?v=dQw4w9WgXcQ, "
            "and https://youtu.be/abcdefghijk!"
        )
        self.assertEqual(
            ytxtractor.extract_urls(text),
            [
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "https://youtu.be/abcdefghijk",
            ],
        )

    def test_extract_video_id_variants(self):
        for url in (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123",
            "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ?t=10",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ?feature=share",
            "https://www.youtube.com/embed/dQw4w9WgXcQ",
            "https://www.youtube.com/live/dQw4w9WgXcQ",
            "youtube.com/watch?v=dQw4w9WgXcQ",
        ):
            self.assertEqual(ytxtractor.extract_video_id(url), VIDEO_ID, url)

    def test_extract_video_id_rejects_non_video_urls(self):
        for url in (
            "https://www.youtube.com/@alice",
            "https://www.youtube.com/playlist?list=PL123",
            "https://example.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=short",
            "not a url",
        ):
            with self.assertRaises(ytxtractor.YTError, msg=url):
                ytxtractor.extract_video_id(url)

    def test_normalize_url_preserves_shorts(self):
        self.assertEqual(
            ytxtractor.normalize_url("https://youtu.be/dQw4w9WgXcQ"),
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )
        self.assertEqual(
            ytxtractor.normalize_url("https://www.youtube.com/shorts/zRWgfOtmH1U"),
            "https://www.youtube.com/shorts/zRWgfOtmH1U",
        )
        self.assertTrue(ytxtractor.is_shorts_url("https://www.youtube.com/shorts/zRWgfOtmH1U"))
        self.assertFalse(ytxtractor.is_shorts_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))

    def test_collect_urls_dedupes_by_video_id(self):
        urls = ytxtractor.collect_urls(
            [
                "youtube.com/watch?v=dQw4w9WgXcQ",
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "https://www.youtube.com/shorts/dQw4w9WgXcQ",
                "https://youtu.be/abcdefghijk",
            ]
        )
        self.assertEqual(
            urls,
            [
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "https://www.youtube.com/watch?v=abcdefghijk",
            ],
        )

    def test_clean_title(self):
        self.assertEqual(
            ytxtractor.clean_title("hello   world\nhttps://youtu.be/abc / path?"),
            "hello world path",
        )
        self.assertEqual(ytxtractor.clean_title("A &amp; B"), "A & B")
        self.assertEqual(len(ytxtractor.clean_title("x" * 200)), 80)

    def test_extract_json_object_with_braces_in_strings(self):
        html = (
            '<script>var ytInitialPlayerResponse = '
            '{"a": {"b": "}"}, "c": 1};</script>'
        )
        self.assertEqual(
            ytxtractor.extract_json_object(html, "ytInitialPlayerResponse"),
            {"a": {"b": "}"}, "c": 1},
        )
        self.assertIsNone(ytxtractor.extract_json_object("nothing here", "missing"))

    def test_parse_watch_page(self):
        player = player_payload(title="Watch Title", author="Channel")
        html = (
            '<meta itemprop="datePublished" content="2020-01-02T03:04:05-08:00">'
            "<script>var ytInitialPlayerResponse = " + json.dumps(player) + ";</script>"
        )
        parsed = ytxtractor.parse_watch_page(html)
        self.assertEqual(parsed["date"], "2020-01-02")
        self.assertEqual(parsed["title"], "Watch Title")
        self.assertEqual(parsed["author"], "Channel")
        self.assertIsInstance(parsed["player"], dict)


class FormatSelectionTests(unittest.TestCase):
    def test_parse_streaming_data_sorts_video_by_quality_and_codec(self):
        parsed = ytxtractor.parse_streaming_data(
            player_payload(
                adaptive=sample_adaptive(),
                progressive=sample_progressive(),
                hls="https://manifest.googlevideo.com/api/manifest/hls_variant/x.m3u8",
            ),
            user_agent="ua",
        )
        videos = parsed["video_formats"]
        self.assertEqual([f["quality"] for f in videos], [720, 1080, 1080, 1080])
        self.assertTrue(videos[-1]["vcodec"].startswith("avc1"))
        self.assertEqual(videos[-1]["codec_rank"], 3)
        self.assertEqual([f["quality"] for f in parsed["progressive_formats"]], [360])
        self.assertEqual(parsed["progressive_formats"][0]["ext"], "mp4")
        self.assertEqual(len(parsed["audio_formats"]), 2)
        self.assertIsNotNone(parsed["hls"])

    def test_parse_streaming_data_skips_cipher_and_disallowed_urls(self):
        adaptive = [
            {"itag": 18, "mimeType": "video/mp4", "signatureCipher": "s=xyz&url=..."},
            raw_format(134, "video/mp4", "file:///etc/passwd", qualityLabel="480p"),
            raw_format(135, "video/mp4", "https://evil.example/v.mp4", qualityLabel="480p"),
            raw_format(
                136,
                "video/mp4",
                "https://rr1---sn.googlevideo.com/ok.mp4",
                width=1280,
                height=720,
                qualityLabel="720p",
            ),
        ]
        parsed = ytxtractor.parse_streaming_data(player_payload(adaptive=adaptive))
        self.assertEqual(
            [f["url"] for f in parsed["video_formats"]],
            ["https://rr1---sn.googlevideo.com/ok.mp4"],
        )

    def test_pick_format_quality_cap_and_fallback(self):
        videos = ytxtractor.parse_streaming_data(
            player_payload(adaptive=sample_adaptive())
        )["video_formats"]
        self.assertEqual(ytxtractor.pick_format(videos, 720)["quality"], 720)
        self.assertEqual(ytxtractor.pick_format(videos, 2160)["quality"], 1080)
        self.assertEqual(ytxtractor.pick_format(videos, 100)["quality"], 1080)
        self.assertEqual(ytxtractor.pick_format(videos)["quality"], 1080)

    def test_pick_audio_format_prefers_container(self):
        audio = ytxtractor.parse_streaming_data(
            player_payload(adaptive=sample_adaptive())
        )["audio_formats"]
        self.assertEqual(ytxtractor.pick_audio_format(audio, "mp4")["ext"], "m4a")
        self.assertEqual(ytxtractor.pick_audio_format(audio, "webm")["ext"], "webm")
        self.assertEqual(ytxtractor.pick_audio_format(audio, "mkv")["bitrate"], 136000)

    def test_parse_player_response_short_detection(self):
        normal = ytxtractor.parse_player_response(
            player_payload(adaptive=sample_adaptive()), VIDEO_ID
        )
        self.assertFalse(normal["is_short"])
        self.assertEqual(normal["title"], "hello world")
        self.assertEqual(normal["author"], "alice")
        self.assertEqual(normal["duration"], 100)

        short = ytxtractor.parse_player_response(
            player_payload(video_id=SHORT_ID, adaptive=vertical_adaptive()), SHORT_ID
        )
        self.assertTrue(short["is_short"])
        self.assertEqual(short["video_formats"][-1]["quality"], 1080)

    def test_parse_quality(self):
        self.assertEqual(ytxtractor.parse_quality("720"), 720)
        self.assertEqual(ytxtractor.parse_quality("1080p"), 1080)
        with self.assertRaises(argparse.ArgumentTypeError):
            ytxtractor.parse_quality("best")

    def test_parse_jobs(self):
        self.assertEqual(ytxtractor.parse_jobs("3"), 3)
        for bad in ("0", "-1", "abc"):
            with self.assertRaises(argparse.ArgumentTypeError):
                ytxtractor.parse_jobs(bad)

    def test_parse_size(self):
        self.assertEqual(ytxtractor.parse_size("500"), 500)
        self.assertEqual(ytxtractor.parse_size("500kb"), 500 * 1024)
        self.assertEqual(ytxtractor.parse_size("1.5MB"), int(1.5 * 1024 ** 2))
        self.assertEqual(ytxtractor.parse_size("2GB"), 2 * 1024 ** 3)
        with self.assertRaises(argparse.ArgumentTypeError):
            ytxtractor.parse_size("huge")

    def test_parse_format(self):
        self.assertEqual(ytxtractor.parse_format("MKV"), "mkv")
        self.assertEqual(ytxtractor.parse_format(".mp4"), "mp4")
        self.assertEqual(ytxtractor.parse_format("mp3"), "mp3")
        with self.assertRaises(argparse.ArgumentTypeError):
            ytxtractor.parse_format("png")


class PlayabilityTests(unittest.TestCase):
    def test_playability_ok_returns_none(self):
        self.assertIsNone(
            ytxtractor.playability_message({"playabilityStatus": {"status": "OK"}})
        )

    def test_login_required_bot_mentions_cookies(self):
        message = ytxtractor.playability_message(
            {
                "playabilityStatus": {
                    "status": "LOGIN_REQUIRED",
                    "reason": "Sign in to confirm you're not a bot",
                }
            }
        )
        self.assertIn("requires sign-in", message)
        self.assertIn("--cookie", message)

    def test_error_unavailable(self):
        message = ytxtractor.playability_message(
            {
                "playabilityStatus": {
                    "status": "ERROR",
                    "reason": "Video unavailable",
                }
            }
        )
        self.assertIn("video unavailable", message.lower())

    def test_parse_player_response_raises_on_error_and_mismatch(self):
        with self.assertRaisesRegex(ytxtractor.YTError, "unavailable"):
            ytxtractor.parse_player_response(
                player_payload(status="ERROR", reason="Video unavailable"), VIDEO_ID
            )
        with self.assertRaisesRegex(ytxtractor.YTError, "unexpected video"):
            ytxtractor.parse_player_response(
                player_payload(video_id=VIDEO_ID_2, adaptive=sample_adaptive()),
                VIDEO_ID,
            )

    def test_malformed_payload_fields_are_tolerated(self):
        payload = player_payload(adaptive=sample_adaptive())
        payload["videoDetails"]["title"] = 123
        payload["videoDetails"]["author"] = None
        payload["videoDetails"]["lengthSeconds"] = "abc"
        payload["streamingData"]["formats"] = "oops"
        payload["streamingData"]["adaptiveFormats"].extend(
            [
                None,
                {"itag": "x", "mimeType": 123, "url": "file:///etc/passwd"},
            ]
        )
        video = ytxtractor.parse_player_response(payload, VIDEO_ID)
        self.assertEqual(video["title"], "123")
        self.assertEqual(video["author"], "")
        self.assertEqual(video["duration"], 0)
        self.assertTrue(video["video_formats"])
        self.assertFalse(video["progressive_formats"])


class TemplateTests(unittest.TestCase):
    def test_validate_template(self):
        self.assertEqual(ytxtractor.validate_template("{username}-{id}"), "{username}-{id}")
        self.assertEqual(
            ytxtractor.validate_template("{width}x{height}-{ext}-{type}"),
            "{width}x{height}-{ext}-{type}",
        )
        with self.assertRaises(argparse.ArgumentTypeError):
            ytxtractor.validate_template("{unknown}")
        with self.assertRaises(argparse.ArgumentTypeError):
            ytxtractor.validate_template("{username")

    def test_render_default_and_empty_title(self):
        self.assertEqual(
            ytxtractor.render_template(
                ytxtractor.DEFAULT_TEMPLATE, "alice", "123", "hello", "2020-01-02"
            ),
            Path("alice - 123 [hello]"),
        )
        self.assertEqual(
            ytxtractor.render_template(
                ytxtractor.DEFAULT_TEMPLATE, "alice", "123", "", "2020-01-02"
            ),
            Path("alice - 123"),
        )

    def test_render_subdirectories_and_date(self):
        self.assertEqual(
            ytxtractor.render_template(
                "{username}/{date}/{id} - {title}",
                "alice",
                "123",
                "clip",
                "2020-01-02",
            ),
            Path("alice/2020-01-02/123 - clip"),
        )

    def test_render_sanitizes_and_blocks_traversal(self):
        rendered = ytxtractor.render_template(
            "{title}", "alice", "1", "../../etc/passwd", "2020-01-02"
        )
        self.assertNotIn("..", rendered.parts)
        self.assertEqual(rendered, Path("etc/passwd"))
        rendered = ytxtractor.render_template(
            "{title}", "alice", "1", 'a<b>:c"d|e?f*g', "2020-01-02"
        )
        self.assertEqual(rendered, Path("a b c d e f g"))

    def test_render_new_placeholders(self):
        rendered = ytxtractor.render_template(
            "{width}x{height}/{type}/{id}.{ext}",
            "alice",
            "1",
            "clip",
            "2020-01-02",
            width=1280,
            height=720,
            ext="mkv",
            media_type="video",
        )
        self.assertEqual(rendered, Path("1280x720/video/1.mkv"))

    def test_render_fallback_when_empty(self):
        rendered = ytxtractor.render_template("{title}", "alice", "42", "", "")
        self.assertEqual(rendered, Path("alice - 42"))


class ClientTests(unittest.TestCase):
    def test_default_client(self):
        client = ytxtractor.YouTubeClient()
        self.assertFalse(client.authenticated)
        self.assertIsNone(client.cookie)

    def test_cookie_client_and_proxy(self):
        client = ytxtractor.YouTubeClient(
            proxy="http://127.0.0.1:8080",
            cookie="SID=abc; HSID=def",
        )
        self.assertTrue(client.authenticated)
        self.assertEqual(client.cookie, "SID=abc; HSID=def")

    def test_player_builds_request_and_uses_client_ua(self):
        captured = {}

        class FakeResponse:
            headers = {}

            def read(self):
                return json.dumps(
                    {"responseContext": {"visitorData": "visitor123"}}
                ).encode()

        class FakeOpener:
            def open(self, request, timeout=30):
                captured["request"] = request
                return FakeResponse()

        client = ytxtractor.YouTubeClient()
        client.opener = FakeOpener()
        client.player(VIDEO_ID, "visionos")
        self.assertEqual(client._visitor_data, "visitor123")
        request = captured["request"]
        self.assertIn("/youtubei/v1/player", request.full_url)
        headers = {k.lower(): v for k, v in request.header_items()}
        self.assertEqual(headers["x-youtube-client-name"], "101")
        self.assertEqual(
            headers["user-agent"],
            ytxtractor.INNERTUBE_CLIENTS["visionos"]["user_agent"],
        )
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(body["videoId"], VIDEO_ID)
        self.assertEqual(body["context"]["client"]["clientName"], "VISIONOS")

    def test_client_retries_on_429(self):
        client = ytxtractor.YouTubeClient(max_retries=2)
        headers = email.message.Message()
        headers["Retry-After"] = "1"
        error = ytxtractor.urllib.error.HTTPError(
            "https://www.youtube.com/x", 429, "Too Many Requests", headers, io.BytesIO(b"{}")
        )
        response = SimpleNamespace(headers={}, read=lambda: b"{}")
        client.opener = mock.Mock()
        client.opener.open = mock.Mock(side_effect=[error, response])
        with mock.patch.object(ytxtractor.time, "sleep") as sleep:
            result = client._open("https://www.youtube.com/test")
        self.assertIs(result, response)
        sleep.assert_called_once()

    def test_fetch_video_falls_back_to_next_client_and_merges_watch(self):
        client = ytxtractor.YouTubeClient()
        watch = {
            "player": player_payload(progressive=sample_progressive()),
            "date": "2020-01-02",
            "title": "",
            "author": "",
        }

        def fake_player(video_id, client_name):
            if client_name == "visionos":
                return player_payload(
                    video_id,
                    status="LOGIN_REQUIRED",
                    reason="Sign in to confirm you're not a bot",
                )
            if client_name == "ios_producer":
                return player_payload(
                    video_id,
                    title="short clip",
                    author="alice",
                    adaptive=vertical_adaptive(),
                )
            return player_payload(video_id, status="UNPLAYABLE", reason="nope")

        with mock.patch.object(client, "fetch_watch", return_value=watch), \
                mock.patch.object(client, "player", side_effect=fake_player):
            video = client.fetch_video(VIDEO_ID)
        self.assertEqual(video["title"], "short clip")
        self.assertEqual(video["author"], "alice")
        self.assertEqual(video["date"], "2020-01-02")
        self.assertTrue(video["is_short"])
        self.assertTrue(video["audio_formats"])
        self.assertEqual(len(video["progressive_formats"]), 1)

    def test_fetch_video_all_clients_bot_check_raises(self):
        client = ytxtractor.YouTubeClient()
        watch = {"player": None, "date": "", "title": "", "author": ""}
        bot = player_payload(
            status="LOGIN_REQUIRED",
            reason="Sign in to confirm you're not a bot",
        )
        with mock.patch.object(client, "fetch_watch", return_value=watch), \
                mock.patch.object(client, "player", return_value=bot):
            with self.assertRaisesRegex(ytxtractor.YTError, "requires sign-in"):
                client.fetch_video(VIDEO_ID)

    def test_fetch_progressive_tries_android(self):
        client = ytxtractor.YouTubeClient()

        def fake_player(video_id, client_name):
            if client_name == "android":
                return player_payload(progressive=sample_progressive())
            raise ytxtractor.YTError("no direct formats")

        with mock.patch.object(client, "player", side_effect=fake_player):
            formats = client.fetch_progressive(VIDEO_ID)
        self.assertEqual([f["id"] for f in formats], ["18"])

    def test_read_json_rejects_bad_payloads(self):
        client = ytxtractor.YouTubeClient()
        cases = [
            SimpleNamespace(headers={}, read=lambda: b"not-json"),
            SimpleNamespace(headers={}, read=lambda: b"[1, 2]"),
        ]
        for response in cases:
            with self.assertRaises(ytxtractor.YTError):
                client._read_json(response)

    def test_rate_limit_helpers(self):
        self.assertEqual(ytxtractor.rate_limit_delay({}, 0), 1)
        self.assertEqual(ytxtractor.rate_limit_delay({}, 1), 2)
        self.assertEqual(ytxtractor.rate_limit_delay({"Retry-After": "45"}, 0), 45)
        self.assertEqual(
            ytxtractor.rate_limit_message({"Retry-After": "95"}),
            "rate limited by YouTube — try again in 1m 35s",
        )
        self.assertEqual(
            ytxtractor.rate_limit_message({}),
            "rate limited by YouTube — wait a bit and try again",
        )


class ChannelTests(unittest.TestCase):
    def test_channel_base_url_variants(self):
        self.assertEqual(
            ytxtractor.channel_base_url("@MrBeast"),
            "https://www.youtube.com/@MrBeast",
        )
        self.assertEqual(
            ytxtractor.channel_base_url("MrBeast"),
            "https://www.youtube.com/@MrBeast",
        )
        self.assertEqual(
            ytxtractor.channel_base_url("UC" + "a" * 22),
            "https://www.youtube.com/channel/UC" + "a" * 22,
        )
        self.assertEqual(
            ytxtractor.channel_base_url("https://www.youtube.com/@MrBeast/videos"),
            "https://www.youtube.com/@MrBeast",
        )
        with self.assertRaises(ytxtractor.YTError):
            ytxtractor.channel_base_url("https://example.com/@MrBeast")

    def test_extract_channel_video_ids(self):
        videos_data = {
            "contents": [
                {"videoRenderer": {"videoId": VIDEO_ID}},
                {"lockupViewModel": {"contentId": VIDEO_ID_2, "contentType": "LOCKUP_CONTENT_TYPE_VIDEO"}},
                {"lockupViewModel": {"contentId": "PL1234567890", "contentType": "LOCKUP_CONTENT_TYPE_PLAYLIST"}},
            ]
        }
        self.assertEqual(
            ytxtractor.extract_channel_video_ids(videos_data, kind="video"),
            [VIDEO_ID, VIDEO_ID_2],
        )
        shorts_data = {
            "contents": [
                {"shortsLockupViewModel": {"entityId": "shorts-shelf-item-ccccccccccc"}},
                {
                    "shortsLockupViewModel": {
                        "onTap": {
                            "innertubeCommand": {
                                "reelWatchEndpoint": {"videoId": "ddddddddddd"}
                            }
                        }
                    }
                },
            ]
        }
        self.assertEqual(
            ytxtractor.extract_channel_video_ids(shorts_data, kind="short"),
            ["ccccccccccc", "ddddddddddd"],
        )

    def test_fetch_channel_videos_interleaves_and_limits(self):
        client = ytxtractor.YouTubeClient()
        videos_data = {
            "contents": [
                {"videoRenderer": {"videoId": "aaaaaaaaaaa"}},
                {"videoRenderer": {"videoId": VIDEO_ID_3}},
            ]
        }
        shorts_data = {
            "contents": [
                {"shortsLockupViewModel": {"entityId": "shorts-shelf-item-ccccccccccc"}},
                {"shortsLockupViewModel": {"entityId": "shorts-shelf-item-ddddddddddd"}},
            ]
        }

        def fake_tab(base, tab):
            return videos_data if tab == "videos" else shorts_data

        with mock.patch.object(client, "_fetch_channel_tab", side_effect=fake_tab):
            ids = client.fetch_channel_videos("@alice", limit=4)
        self.assertEqual(
            ids,
            [
                "aaaaaaaaaaa",
                "ccccccccccc",
                VIDEO_ID_3,
                "ddddddddddd",
            ],
        )
        with mock.patch.object(client, "_fetch_channel_tab", side_effect=fake_tab):
            ids = client.fetch_channel_videos("@alice", limit=3)
        self.assertEqual(ids, ["aaaaaaaaaaa", "ccccccccccc", VIDEO_ID_3])


class CookieTests(unittest.TestCase):
    def test_load_cookie_file(self):
        now = int(time.time())
        lines = [
            f"#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t{now + 3600}\tSID\tabc",
            ".google.com\tTRUE\t/\tTRUE\t0\tHSID\tdef",
            ".example.com\tTRUE\t/\tTRUE\t0\tfoo\tbar",
            f".youtube.com\tTRUE\t/\tTRUE\t{now - 10}\tstale\told",
            ".notyoutube.com\tTRUE\t/\tTRUE\t0\tevil\tbad",
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "cookies.txt"
            path.write_text("\n".join(lines) + "\n")
            cookie = ytxtractor.load_cookie_file(path)
        self.assertEqual(cookie, "SID=abc; HSID=def")

    def test_cookies_from_browser_firefox(self):
        now = int(time.time())
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "cookies.sqlite"
            conn = sqlite3.connect(str(db))
            conn.execute(
                "CREATE TABLE moz_cookies (host TEXT, name TEXT, value TEXT, expiry INTEGER)"
            )
            conn.executemany(
                "INSERT INTO moz_cookies VALUES (?, ?, ?, ?)",
                [
                    (".youtube.com", "SID", "abc", now + 3600),
                    (".google.com", "HSID", "def", 0),
                    (".example.com", "other", "no", 0),
                    ("notyoutube.com", "SID", "evil", 0),
                    ("evil.youtube.com.attacker.com", "HSID", "evil", 0),
                    (".youtube.com", "stale", "old", now - 10),
                ],
            )
            conn.commit()
            conn.close()
            with mock.patch.object(ytxtractor, "_browser_db_paths", return_value=[db]):
                cookie = ytxtractor.cookies_from_browser("firefox")
        self.assertEqual(cookie, "SID=abc; HSID=def")

    def test_build_client_cookie_file_and_retries(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "cookies.txt"
            path.write_text(
                f".youtube.com\tTRUE\t/\tTRUE\t{int(time.time()) + 3600}\tSID\tabc\n"
                ".youtube.com\tTRUE\t/\tTRUE\t0\tHSID\tdef\n"
            )
            args = SimpleNamespace(
                proxy="http://127.0.0.1:9",
                cookie=None,
                cookie_file=path,
                cookies_from_browser=None,
                retries=2,
            )
            client = ytxtractor.build_client(args)
        self.assertTrue(client.authenticated)
        self.assertEqual(client.cookie, "SID=abc; HSID=def")
        self.assertEqual(client.max_retries, 2)


class DownloadBehaviourTests(unittest.TestCase):
    def test_resume_partial_download(self):
        class FakeResponse:
            status = 206
            headers = {"Content-Length": "3", "Content-Range": "bytes 3-5/6"}

            def __init__(self):
                self._chunks = [b"def"]

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, size=-1):
                return self._chunks.pop(0) if self._chunks else b""

        class FakeOpener:
            def __init__(self):
                self.requests = []

            def open(self, request, timeout=30):
                self.requests.append(request)
                return FakeResponse()

        opener = FakeOpener()
        with tempfile.TemporaryDirectory() as tmpdir:
            dest = Path(tmpdir) / "clip.mp4"
            part = dest.with_name(dest.name + ".part")
            part.write_bytes(b"abc")
            with mock.patch.object(
                ytxtractor.urllib.request, "build_opener", return_value=opener
            ):
                status = ytxtractor.download_to(
                    "https://rr1---sn.googlevideo.com/videoplayback",
                    dest,
                    "clip",
                    show_progress=False,
                )
            self.assertIsNone(status)
            self.assertEqual(dest.read_bytes(), b"abcdef")
            self.assertFalse(part.exists())
            self.assertEqual(opener.requests[0].get_header("Range"), "bytes=3-")

    def test_min_size_filter(self):
        class FakeResponse:
            status = 200
            headers = {"Content-Length": "5"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, size=-1):
                return b"12345"

        class FakeOpener:
            def open(self, request, timeout=30):
                return FakeResponse()

        with tempfile.TemporaryDirectory() as tmpdir:
            dest = Path(tmpdir) / "small.mp4"
            with mock.patch.object(
                ytxtractor.urllib.request, "build_opener", return_value=FakeOpener()
            ):
                status = ytxtractor.download_to(
                    "https://rr1---sn.googlevideo.com/small.mp4",
                    dest,
                    "small",
                    show_progress=False,
                    min_size=10,
                )
            self.assertEqual(status, "filtered")
            self.assertFalse(dest.exists())
            self.assertFalse(dest.with_name(dest.name + ".part").exists())

    def test_resume_offset_mismatch_restarts_download(self):
        class Response:
            def __init__(self, status, headers, chunks):
                self.status = status
                self.headers = headers
                self._chunks = list(chunks)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, size=-1):
                return self._chunks.pop(0) if self._chunks else b""

        responses = [
            Response(
                206, {"Content-Length": "0", "Content-Range": "bytes 0-2/5"}, []
            ),
            Response(200, {"Content-Length": "3"}, [b"xyz"]),
        ]

        class Opener:
            def open(self, request, timeout=30):
                return responses.pop(0)

        with tempfile.TemporaryDirectory() as tmpdir:
            dest = Path(tmpdir) / "clip.mp4"
            part = dest.with_name(dest.name + ".part")
            part.write_bytes(b"abc")
            with mock.patch.object(
                ytxtractor.urllib.request, "build_opener", return_value=Opener()
            ), mock.patch.object(ytxtractor.time, "sleep"):
                status = ytxtractor.download_to(
                    "https://rr1---sn.googlevideo.com/videoplayback",
                    dest,
                    "clip",
                    show_progress=False,
                    quiet=True,
                )
            self.assertIsNone(status)
            self.assertEqual(dest.read_bytes(), b"xyz")

    def test_download_and_hls_reject_disallowed_urls(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch.object(ytxtractor.urllib.request, "build_opener") as opener:
                with self.assertRaises(ytxtractor.YTError):
                    ytxtractor.download_to(
                        "file:///etc/passwd",
                        Path(tmpdir) / "x.mp4",
                        "x",
                        show_progress=False,
                    )
                opener.assert_not_called()
            with self.assertRaises(ytxtractor.YTError):
                ytxtractor.download_hls(
                    "https://evil.example/pl.m3u8",
                    Path(tmpdir) / "x.mp4",
                    "x",
                    show_progress=False,
                )

    def test_hls_uses_protocol_whitelist_and_nostdin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dest = Path(tmpdir) / "clip.mp4"
            captured = []

            def fake_run(command, env=None):
                captured.append(command)
                Path(command[-1]).write_bytes(b"data")

            with mock.patch.object(ytxtractor, "_ffmpeg_path", return_value="ffmpeg"), \
                    mock.patch.object(ytxtractor, "_run_ffmpeg", side_effect=fake_run):
                status = ytxtractor.download_hls(
                    "https://manifest.googlevideo.com/api/manifest/hls_variant/pl.m3u8",
                    dest,
                    "clip",
                    show_progress=False,
                )
            self.assertIsNone(status)
            self.assertEqual(dest.read_bytes(), b"data")
            command = captured[0]
            self.assertIn("-nostdin", command)
            whitelist = command[command.index("-protocol_whitelist") + 1]
            self.assertNotIn("file", whitelist.split(","))

            with mock.patch.object(ytxtractor, "_ffmpeg_path", return_value="ffmpeg"), \
                    mock.patch.object(ytxtractor, "_run_ffmpeg") as run:
                ytxtractor.convert_to_mp3(Path(tmpdir) / "src.mp4", Path(tmpdir) / "out.mp3")
            self.assertIn("-nostdin", run.call_args.args[0])

    def test_mux_media_command_and_fallback(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dest = Path(tmpdir) / "out.mp4"
            calls = []

            def fake_run(command, capture_output=True, text=True, env=None):
                calls.append(command)
                if len(calls) == 1:
                    return SimpleNamespace(returncode=1, stderr="copy failed")
                Path(command[-1]).write_bytes(b"muxed")
                return SimpleNamespace(returncode=0, stderr="")

            with mock.patch.object(ytxtractor, "_ffmpeg_path", return_value="ffmpeg"), \
                    mock.patch.object(ytxtractor.subprocess, "run", side_effect=fake_run):
                ytxtractor.mux_media(
                    Path(tmpdir) / "v.mp4", Path(tmpdir) / "a.m4a", dest, "mp4"
                )
            self.assertEqual(len(calls), 2)
            command = calls[0]
            self.assertIn("-map", command)
            self.assertIn("0:v:0", command)
            self.assertIn("1:a:0", command)
            self.assertIn("-shortest", command)
            self.assertEqual(dest.read_bytes(), b"muxed")

    def test_convert_media_mp3(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch.object(ytxtractor, "convert_to_mp3") as convert:
                ytxtractor.convert_media(Path(tmpdir) / "a.mp4", Path(tmpdir) / "a.mp3", "mp3")
            convert.assert_called_once()


class BatchTests(unittest.TestCase):
    def make_videos(self):
        return {
            VIDEO_ID: video_fixture(VIDEO_ID, author="alice", title="first"),
            VIDEO_ID_2: video_fixture(VIDEO_ID_2, author="bob", title="second"),
        }

    def test_run_batch_template_and_json_summary(self):
        client = FakeClient(self.make_videos())
        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to", side_effect=fake_download), \
                    mock.patch.object(ytxtractor, "mux_media", side_effect=fake_mux), \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
                    batch_args(tmpdir, template="{username}/{id}"),
                )
            self.assertEqual(rc, 0)
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["downloaded"], 1)
            self.assertEqual(summary["failed"], 0)
            dest = Path(tmpdir) / "alice" / f"{VIDEO_ID}.mp4"
            self.assertTrue(dest.exists())
            self.assertEqual(summary["files"], [str(dest.resolve())])

    def test_run_batch_skip_existing(self):
        client = FakeClient(self.make_videos())
        with tempfile.TemporaryDirectory() as tmpdir:
            dest_dir = Path(tmpdir) / "alice"
            dest_dir.mkdir()
            dest = dest_dir / f"{VIDEO_ID}.mp4"
            dest.write_bytes(b"existing")
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to", side_effect=fake_download), \
                    mock.patch.object(ytxtractor, "mux_media", side_effect=fake_mux), \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
                    batch_args(
                        tmpdir,
                        template="{username}/{id}",
                        skip_existing=True,
                    ),
                )
            self.assertEqual(rc, 0)
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["downloaded"], 0)
            self.assertEqual(summary["skipped"], 1)
            self.assertEqual(dest.read_bytes(), b"existing")

    def test_run_batch_parallel(self):
        client = FakeClient(self.make_videos())
        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to", side_effect=fake_download), \
                    mock.patch.object(ytxtractor, "mux_media", side_effect=fake_mux), \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [
                        f"https://www.youtube.com/watch?v={VIDEO_ID}",
                        f"https://www.youtube.com/watch?v={VIDEO_ID_2}",
                    ],
                    batch_args(tmpdir, template="{username}/{id}", jobs=2),
                )
            self.assertEqual(rc, 0)
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["downloaded"], 2)
            self.assertTrue((Path(tmpdir) / "alice" / f"{VIDEO_ID}.mp4").exists())
            self.assertTrue((Path(tmpdir) / "bob" / f"{VIDEO_ID_2}.mp4").exists())

    def test_dry_run_json_plans_without_download(self):
        client = FakeClient(self.make_videos())
        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to") as download, \
                    mock.patch.object(ytxtractor, "mux_media") as mux, \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
                    batch_args(tmpdir, template="{username}/{id}", dry_run=True),
                )
            download.assert_not_called()
            mux.assert_not_called()
            self.assertEqual(rc, 0)
            summary = json.loads(out.getvalue())
            self.assertTrue(summary["dry_run"])
            self.assertEqual(summary["planned"], 1)
            dest = Path(tmpdir) / "alice" / f"{VIDEO_ID}.mp4"
            self.assertEqual(summary["planned_files"], [str(dest.resolve())])
            self.assertFalse(dest.exists())

    def test_manifest_writes_json_lines(self):
        client = FakeClient(self.make_videos())
        with tempfile.TemporaryDirectory() as tmpdir:
            manifest = Path(tmpdir) / "history.jsonl"
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to", side_effect=fake_download), \
                    mock.patch.object(ytxtractor, "mux_media", side_effect=fake_mux), \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
                    batch_args(tmpdir, template="{username}/{id}", manifest=manifest),
                )
            self.assertEqual(rc, 0)
            entries = [json.loads(line) for line in manifest.read_text().splitlines()]
            self.assertEqual(len(entries), 1)
            entry = entries[0]
            self.assertEqual(entry["status"], "downloaded")
            self.assertEqual(entry["media_id"], VIDEO_ID)
            self.assertEqual(entry["size"], 5)
            self.assertTrue(entry["dest"].endswith(f"{VIDEO_ID}.mp4"))

    def test_manifest_not_written_in_dry_run(self):
        client = FakeClient(self.make_videos())
        with tempfile.TemporaryDirectory() as tmpdir:
            manifest = Path(tmpdir) / "history.jsonl"
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to", side_effect=fake_download), \
                    mock.patch.object(ytxtractor, "mux_media", side_effect=fake_mux), \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
                    batch_args(tmpdir, dry_run=True, manifest=manifest),
                )
            self.assertEqual(rc, 0)
            self.assertFalse(manifest.exists())

    def test_min_size_filtered_summary(self):
        client = FakeClient(self.make_videos())
        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to", side_effect=fake_download), \
                    mock.patch.object(ytxtractor, "mux_media", side_effect=fake_mux), \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
                    batch_args(tmpdir, template="{username}/{id}", min_size=1024),
                )
            self.assertEqual(rc, 0)
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["filtered"], 1)
            self.assertEqual(summary["downloaded"], 0)
            self.assertEqual(len(summary["filtered_files"]), 1)

    def test_dedupe_video_ids_across_urls(self):
        client = FakeClient(self.make_videos())
        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to", side_effect=fake_download), \
                    mock.patch.object(ytxtractor, "mux_media", side_effect=fake_mux), \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [
                        f"https://www.youtube.com/watch?v={VIDEO_ID}",
                        f"https://www.youtube.com/shorts/{VIDEO_ID}",
                    ],
                    batch_args(tmpdir, template="{username}/{id}"),
                )
            self.assertEqual(rc, 0)
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["downloaded"], 1)
            self.assertEqual(summary["duplicates_skipped"], 1)

    def test_video_conversion_and_template_placeholders(self):
        videos = {
            VIDEO_ID: video_fixture(
                VIDEO_ID, author="alice", title="clip", adaptive=False, progressive=True
            )
        }
        client = FakeClient(videos)
        conversions = []

        def record_convert(src, dest, target):
            conversions.append((Path(src).suffix, Path(dest).suffix, target))
            Path(dest).write_bytes(b"converted")

        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to", side_effect=fake_download), \
                    mock.patch.object(ytxtractor, "convert_media", side_effect=record_convert), \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
                    batch_args(
                        tmpdir,
                        template="{username}/{id}-{ext}-{type}-{width}x{height}",
                        format="mkv",
                    ),
                )
            self.assertEqual(rc, 0)
            dest = Path(tmpdir) / "alice" / f"{VIDEO_ID}-mkv-video-640x360.mkv"
            self.assertTrue(dest.exists())
            self.assertEqual(conversions, [(".mp4", ".mkv", "mkv")])

    def test_format_mp3_audio_only(self):
        client = FakeClient(self.make_videos())
        conversions = []

        def record_convert(src, dest, target):
            conversions.append((Path(src).suffix, Path(dest).suffix, target))
            Path(dest).write_bytes(b"audio")

        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to", side_effect=fake_download), \
                    mock.patch.object(ytxtractor, "convert_media", side_effect=record_convert), \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
                    batch_args(tmpdir, template="{username}/{id}-{ext}", format="mp3"),
                )
            self.assertEqual(rc, 0)
            self.assertTrue((Path(tmpdir) / "alice" / f"{VIDEO_ID}-mp3.mp3").exists())
            self.assertEqual(conversions, [(".m4a", ".mp3", "mp3")])

    def test_hls_fallback_download(self):
        videos = {
            VIDEO_ID: video_fixture(
                VIDEO_ID,
                adaptive=False,
                progressive=False,
                hls="https://manifest.googlevideo.com/api/manifest/hls_variant/pl.m3u8",
            )
        }
        client = FakeClient(videos)

        def fake_hls(url, dest, label, proxy=None, show_progress=True, quiet=False, min_size=None):
            Path(dest).write_bytes(b"hls-data")

        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_hls", side_effect=fake_hls), \
                    mock.patch.object(ytxtractor, "download_to") as download, \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
                    batch_args(tmpdir, template="{username}/{id}"),
                )
            download.assert_not_called()
            self.assertEqual(rc, 0)
            self.assertTrue((Path(tmpdir) / "alice" / f"{VIDEO_ID}.mp4").exists())

    def test_channel_batch(self):
        client = FakeClient(
            self.make_videos(),
            channel_videos={"alice": [VIDEO_ID, VIDEO_ID_2]},
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to", side_effect=fake_download), \
                    mock.patch.object(ytxtractor, "mux_media", side_effect=fake_mux), \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [],
                    batch_args(tmpdir, template="{username}/{id}", limit=5),
                    channels=["alice"],
                )
            self.assertEqual(rc, 0)
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["downloaded"], 2)

    def test_no_ffmpeg_progressive_fallback(self):
        videos = {
            VIDEO_ID: video_fixture(
                VIDEO_ID, author="alice", adaptive=False, progressive=True
            )
        }
        client = FakeClient(videos)
        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value=None), \
                    mock.patch.object(ytxtractor, "download_to", side_effect=fake_download) as download, \
                    mock.patch.object(ytxtractor, "mux_media") as mux, \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
                    batch_args(tmpdir, template="{username}/{id}"),
                )
            self.assertEqual(rc, 0)
            mux.assert_not_called()
            self.assertTrue(download.called)
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["downloaded"], 1)

    def test_no_ffmpeg_adaptive_fails(self):
        client = FakeClient(self.make_videos())
        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value=None), \
                    mock.patch.object(ytxtractor, "download_to") as download, \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
                    batch_args(tmpdir, template="{username}/{id}"),
                )
            download.assert_not_called()
            self.assertEqual(rc, 1)
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["failed"], 1)
            self.assertIn("ffmpeg", summary["errors"][0]["error"])

    def test_audio_only_without_ffmpeg_fails(self):
        client = FakeClient(self.make_videos())
        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value=None), \
                    mock.patch.object(ytxtractor, "download_to") as download, \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
                    batch_args(tmpdir, audio_only=True),
                )
            download.assert_not_called()
            self.assertEqual(rc, 1)
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["failed"], 1)

    def test_list_formats_json(self):
        client = FakeClient(self.make_videos())
        args = SimpleNamespace(json=True, proxy=None, cookie=None)
        out = io.StringIO()
        with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                redirect_stdout(out):
            rc = ytxtractor.list_formats(
                [f"https://www.youtube.com/watch?v={VIDEO_ID}"], args
            )
        self.assertEqual(rc, 0)
        data = json.loads(out.getvalue())
        self.assertTrue(data[0]["ok"])
        self.assertEqual(data[0]["video_id"], VIDEO_ID)
        self.assertEqual(data[0]["formats"][-1]["id"], "137")
        self.assertEqual(data[0]["audio_formats"][0]["id"], "140")

    def test_colliding_template_destinations_are_disambiguated(self):
        client = FakeClient(self.make_videos())
        with tempfile.TemporaryDirectory() as tmpdir:
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to", side_effect=fake_download), \
                    mock.patch.object(ytxtractor, "mux_media", side_effect=fake_mux), \
                    redirect_stdout(out):
                rc = ytxtractor.run_batch(
                    [
                        f"https://www.youtube.com/watch?v={VIDEO_ID}",
                        f"https://www.youtube.com/watch?v={VIDEO_ID_2}",
                    ],
                    batch_args(tmpdir, template="same"),
                )
            self.assertEqual(rc, 0)
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["downloaded"], 2)
            self.assertTrue((Path(tmpdir) / "same.mp4").exists())
            self.assertTrue((Path(tmpdir) / f"same [{VIDEO_ID_2}].mp4").exists())


class CliTests(unittest.TestCase):
    def test_main_input_file_and_dry_run(self):
        client = FakeClient({VIDEO_ID: video_fixture(VIDEO_ID)})
        with tempfile.TemporaryDirectory() as tmpdir:
            input_file = Path(tmpdir) / "urls.txt"
            input_file.write_text(f"https://www.youtube.com/watch?v={VIDEO_ID}\n")
            output = Path(tmpdir) / "out"
            out = io.StringIO()
            with mock.patch.object(ytxtractor, "build_client", return_value=client), \
                    mock.patch.object(ytxtractor.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                    mock.patch.object(ytxtractor, "download_to") as download, \
                    redirect_stdout(out):
                rc = ytxtractor.main(
                    ["-i", str(input_file), "--dry-run", "--json", "-o", str(output)]
                )
            download.assert_not_called()
            self.assertEqual(rc, 0)
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["planned"], 1)

    def test_read_input_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "links.txt"
            path.write_text(f"https://www.youtube.com/watch?v={VIDEO_ID}\n")
            self.assertEqual(
                ytxtractor.read_input_files([path]),
                [f"https://www.youtube.com/watch?v={VIDEO_ID}\n"],
            )

    def test_pyproject_version_matches(self):
        text = (
            Path(__file__).resolve().parent.parent / "pyproject.toml"
        ).read_text()
        self.assertIn(f'version = "{ytxtractor.__version__}"', text)


def interactive_args(tmpdir):
    values = dict(ytxtractor.SETTING_DEFAULTS)
    values["output"] = Path(tmpdir)
    return SimpleNamespace(**values)


class InteractiveMenuTests(unittest.TestCase):
    def run_menu(self, args, inputs):
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=inputs), redirect_stdout(out):
            rc = ytxtractor.interactive_loop(args)
        return rc, out.getvalue()

    def test_menu_quit_shows_all_options(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            args = interactive_args(tmpdir)
            rc, output = self.run_menu(args, ["7"])
        self.assertEqual(rc, 0)
        self.assertIn("Extractor offline.", output)
        for label in (
            "Download a single URL",
            "Download multiple links",
            "Download a channel's recent uploads",
            "List available formats",
            "Download links from a file",
            "Settings",
            "Quit",
        ):
            self.assertIn(label, output)
        self.assertIn("active:", output)

    def test_menu_single_url_and_channel_actions(self):
        url = f"https://www.youtube.com/watch?v={VIDEO_ID}"
        with tempfile.TemporaryDirectory() as tmpdir:
            args = interactive_args(tmpdir)
            with mock.patch.object(ytxtractor, "run_batch", return_value=0) as run:
                out = io.StringIO()
                with mock.patch("builtins.input", side_effect=["1", url, "7"]), redirect_stdout(out):
                    rc = ytxtractor.interactive_loop(args)
            self.assertEqual(rc, 0)
            self.assertEqual(run.call_args.args[0], [url])
            self.assertIs(run.call_args.args[1], args)

            with mock.patch.object(ytxtractor, "run_batch", return_value=0) as run:
                out = io.StringIO()
                with mock.patch("builtins.input", side_effect=["3", "@alice", "7"]), redirect_stdout(out):
                    rc = ytxtractor.interactive_loop(args)
            self.assertEqual(rc, 0)
            self.assertEqual(run.call_args.args[0], [])
            self.assertEqual(run.call_args.kwargs, {"channels": ["@alice"]})

    def test_menu_list_formats_and_file_actions(self):
        url = f"https://www.youtube.com/watch?v={VIDEO_ID}"
        with tempfile.TemporaryDirectory() as tmpdir:
            args = interactive_args(tmpdir)
            path = Path(tmpdir) / "links.txt"
            path.write_text(url + "\n")

            with mock.patch.object(ytxtractor, "list_formats", return_value=0) as listing:
                out = io.StringIO()
                with mock.patch("builtins.input", side_effect=["4", url, "7"]), redirect_stdout(out):
                    rc = ytxtractor.interactive_loop(args)
            self.assertEqual(rc, 0)
            self.assertEqual(listing.call_args.args[0], [url])

            with mock.patch.object(ytxtractor, "run_batch", return_value=0) as run:
                out = io.StringIO()
                with mock.patch("builtins.input", side_effect=["5", str(path), "7"]), redirect_stdout(out):
                    rc = ytxtractor.interactive_loop(args)
            self.assertEqual(rc, 0)
            self.assertEqual(run.call_args.args[0], [url])

    def test_menu_settings_updates(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            args = interactive_args(tmpdir)
            manifest = Path(tmpdir) / "history.jsonl"
            inputs = [
                "6",
                "3", "mkv",
                "2", "720p",
                "5", "500KB",
                "7",
                "8",
                "9", "2",
                "10", "none",
                "12", str(manifest),
                "13",
                "14", "5",
                "15", "7",
                "17",
                "7",
            ]
            out = io.StringIO()
            with mock.patch("builtins.input", side_effect=inputs), redirect_stdout(out):
                rc = ytxtractor.interactive_loop(args)
        self.assertEqual(rc, 0)
        self.assertEqual(args.format, "mkv")
        self.assertEqual(args.quality, 720)
        self.assertEqual(args.min_size, 500 * 1024)
        self.assertTrue(args.skip_existing)
        self.assertTrue(args.dry_run)
        self.assertEqual(args.jobs, 2)
        self.assertIsNone(args.proxy)
        self.assertEqual(args.manifest, manifest)
        self.assertTrue(args.json)
        self.assertEqual(args.retries, 5)
        self.assertEqual(args.limit, 7)

    def test_menu_cookie_file_and_reset(self):
        now = int(time.time())
        with tempfile.TemporaryDirectory() as tmpdir:
            args = interactive_args(tmpdir)
            cookie_file = Path(tmpdir) / "cookies.txt"
            cookie_file.write_text(
                f".youtube.com\tTRUE\t/\tTRUE\t{now + 3600}\tSID\tabc\n"
                ".youtube.com\tTRUE\t/\tTRUE\t0\tHSID\tdef\n"
            )
            inputs = [
                "6",
                "11", "2", str(cookie_file), "5",
                "17",
                "7",
            ]
            out = io.StringIO()
            with mock.patch("builtins.input", side_effect=inputs), redirect_stdout(out):
                rc = ytxtractor.interactive_loop(args)
            self.assertEqual(rc, 0)
            self.assertEqual(args.cookie_file, cookie_file)
            self.assertIsNone(args.cookie)

            inputs = [
                "6",
                "3", "webm",
                "2", "1080p",
                "16",
                "17",
                "7",
            ]
            out = io.StringIO()
            with mock.patch("builtins.input", side_effect=inputs), redirect_stdout(out):
                rc = ytxtractor.interactive_loop(args)
            self.assertEqual(rc, 0)
            self.assertIsNone(args.format)
            self.assertIsNone(args.quality)

    def test_menu_audio_only_conflicts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            args = interactive_args(tmpdir)
            inputs = [
                "6",
                "4",
                "3", "mp4",
                "4",
                "3", "mp3",
                "4",
                "17",
                "7",
            ]
            out = io.StringIO()
            with mock.patch("builtins.input", side_effect=inputs), redirect_stdout(out):
                rc = ytxtractor.interactive_loop(args)
        self.assertEqual(rc, 0)
        self.assertFalse(args.audio_only)
        self.assertIsNone(args.format)


class HardeningTests(unittest.TestCase):
    def test_media_url_allowlist(self):
        for url in (
            "https://rr1---sn.googlevideo.com/videoplayback",
            "https://manifest.googlevideo.com/api/manifest/hls_variant/pl.m3u8",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ):
            self.assertTrue(ytxtractor._is_allowed_media_url(url), url)
        for url in (
            "http://rr1---sn.googlevideo.com/videoplayback",
            "https://example.com/v.mp4",
            "https://evil-googlevideo.com/v.mp4",
            "https://googlevideo.com.attacker.com/v.mp4",
            "file:///etc/passwd",
            "https://user:pass@rr1---sn.googlevideo.com/v.mp4",
            "not a url",
            None,
        ):
            self.assertFalse(ytxtractor._is_allowed_media_url(url), url)

    def test_redirect_guard_blocks_and_strips_cookie(self):
        handler = ytxtractor._RedirectGuard(
            ytxtractor.YOUTUBE_ALLOWED_DOMAINS, strip_sensitive=True
        )
        request = ytxtractor.urllib.request.Request(
            "https://www.youtube.com/watch?v=x", headers={"Cookie": "SID=secret"}
        )
        headers = email.message.Message()
        with self.assertRaises(ytxtractor.urllib.error.URLError):
            handler.redirect_request(
                request, None, 302, "Found", headers, "https://evil.example/steal"
            )
        with self.assertRaises(ytxtractor.urllib.error.URLError):
            handler.redirect_request(
                request, None, 302, "Found", headers, "http://www.youtube.com/insecure"
            )
        cross_host = handler.redirect_request(
            request, None, 302, "Found", headers, "https://music.youtube.com/other"
        )
        self.assertIsNotNone(cross_host)
        self.assertIsNone(cross_host.get_header("Cookie"))
        same_host = handler.redirect_request(
            request, None, 302, "Found", headers, "https://www.youtube.com/same"
        )
        self.assertEqual(same_host.get_header("Cookie"), "SID=secret")

    def test_player_request_sends_no_api_key(self):
        client = ytxtractor.YouTubeClient()
        response = io.BytesIO(b"{}")
        with mock.patch.object(client, "_open", return_value=response) as opened:
            client.player(VIDEO_ID, "visionos")
        url = opened.call_args.args[0]
        self.assertNotIn("key=", url)
        header_names = {name.lower() for name in opened.call_args.kwargs["headers"]}
        self.assertNotIn("x-goog-api-key", header_names)

    def test_source_contains_no_google_api_key(self):
        source = Path(ytxtractor.__file__).read_text(encoding="utf-8")
        self.assertNotRegex(source, r"AIza[0-9A-Za-z_-]{35}")

    def test_cookie_control_characters_rejected(self):
        with self.assertRaises(ytxtractor.YTError):
            ytxtractor.YouTubeClient(cookie="SID=abc\nX-Evil: 1")

    def test_validate_template_rejects_attribute_and_index_access(self):
        self.assertEqual(ytxtractor.validate_template("{id:>10}"), "{id:>10}")
        for template in (
            "{username.__class__}",
            "{id[0]}",
            "{username:>{id.__class__}}",
        ):
            with self.assertRaises(argparse.ArgumentTypeError, msg=template):
                ytxtractor.validate_template(template)

    def test_clean_title_strips_terminal_controls(self):
        title = ytxtractor.clean_title("hi\x1b[31mred\x1b[0m\u202e")
        self.assertNotIn("\x1b", title)
        self.assertNotIn("\u202e", title)

    def test_parse_size_overflow(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            ytxtractor.parse_size("9" * 400 + "GB")


if __name__ == "__main__":
    unittest.main()
