# coding=utf-8
from __future__ import annotations

import io
import unittest
from unittest.mock import MagicMock, patch

from octoprint_octocamrtc.webrtc_engine import (
    EngineConfig,
    WebRTCEngine,
    resolve_go2rtc_mjpeg_url,
    resolve_go2rtc_snapshot_url,
    resolve_go2rtc_streams_url,
    resolve_go2rtc_webrtc_url,
)


class TestWebRTCEngine(unittest.TestCase):
    def test_url_resolvers(self) -> None:
        # Base URL resolver
        webrtc_url = resolve_go2rtc_webrtc_url("http://127.0.0.1:1984", "mycam")
        self.assertEqual(webrtc_url, "http://127.0.0.1:1984/api/webrtc?src=mycam")

        # Full URL resolver preserves path
        direct_url = resolve_go2rtc_webrtc_url(
            "http://127.0.0.1:1984/api/webrtc?src=custom"
        )
        self.assertEqual(direct_url, "http://127.0.0.1:1984/api/webrtc?src=custom")

        # Snapshot URL resolvers
        snap1 = resolve_go2rtc_snapshot_url("http://127.0.0.1:1984", "mycam")
        self.assertEqual(snap1, "http://127.0.0.1:1984/api/frame.jpeg?src=mycam")

        snap2 = resolve_go2rtc_snapshot_url(
            "http://127.0.0.1:1984/api/webrtc?src=custom"
        )
        self.assertEqual(snap2, "http://127.0.0.1:1984/api/frame.jpeg?src=custom")

        # MJPEG URL resolvers
        mjpeg1 = resolve_go2rtc_mjpeg_url("http://127.0.0.1:1984", "mycam")
        self.assertEqual(mjpeg1, "http://127.0.0.1:1984/api/stream.mjpeg?src=mycam")

        mjpeg2 = resolve_go2rtc_mjpeg_url(
            "http://127.0.0.1:1984/api/webrtc?src=custom"
        )
        self.assertEqual(mjpeg2, "http://127.0.0.1:1984/api/stream.mjpeg?src=custom")

        # Streams API URL resolver
        streams_url = resolve_go2rtc_streams_url("http://127.0.0.1:1984")
        self.assertEqual(streams_url, "http://127.0.0.1:1984/api/streams")

        streams_url_from_api = resolve_go2rtc_streams_url("http://127.0.0.1:1984/api/webrtc?src=cam")
        self.assertEqual(streams_url_from_api, "http://127.0.0.1:1984/api/streams")

    def test_get_available_streams(self) -> None:
        engine = WebRTCEngine()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = '{"stream2": {}, "stream1": {}}'
        mock_resp.json.return_value = {"stream2": {}, "stream1": {}}

        with patch("octoprint_octocamrtc.webrtc_engine.requests.get", return_value=mock_resp):
            streams = engine.get_available_streams("http://127.0.0.1:1984")

        self.assertEqual(streams, ["stream1", "stream2"])

    def test_get_available_streams_failure_returns_empty_list(self) -> None:
        engine = WebRTCEngine()
        with patch("octoprint_octocamrtc.webrtc_engine.requests.get", side_effect=RuntimeError("connection refused")):
            streams = engine.get_available_streams("http://127.0.0.1:1984")
        self.assertEqual(streams, [])

    def test_handle_offer_proxies_to_go2rtc_text_answer(self) -> None:
        engine = WebRTCEngine()
        config = EngineConfig(
            go2rtc_url="http://127.0.0.1:1984",
            go2rtc_stream="octocamrtc",
        )

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "v=0\r\no=- 0 0 IN IP4 127.0.0.1\r\n"
        mock_resp.headers = {"Content-Type": "application/sdp"}

        with patch(
            "octoprint_octocamrtc.webrtc_engine.requests.post", return_value=mock_resp
        ) as mock_post:
            answer = engine.handle_offer(
                sdp="v=0\r\no=client 0 0 IN IP4 127.0.0.1\r\n",
                sdp_type="offer",
                config=config,
            )

        self.assertEqual(answer["type"], "answer")
        self.assertIn("v=0", answer["sdp"])
        mock_post.assert_called_once_with(
            "http://127.0.0.1:1984/api/webrtc?src=octocamrtc",
            data=b"v=0\r\no=client 0 0 IN IP4 127.0.0.1\r\n",
            headers={"Content-Type": "application/sdp", "Accept": "application/sdp, application/json"},
            timeout=10.0,
        )

    def test_handle_offer_with_stream_override_and_json_response(self) -> None:
        engine = WebRTCEngine()
        config = EngineConfig(
            go2rtc_url="http://127.0.0.1:1984",
            go2rtc_stream="default_stream",
        )

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"Content-Type": "application/json"}
        mock_resp.text = '{"type": "answer", "sdp": "v=0...json_answer"}'
        mock_resp.json.return_value = {"type": "answer", "sdp": "v=0...json_answer"}

        with patch(
            "octoprint_octocamrtc.webrtc_engine.requests.post", return_value=mock_resp
        ) as mock_post:
            answer = engine.handle_offer(
                sdp="v=0...offer",
                sdp_type="offer",
                config=config,
                stream_override="bed_cam",
            )

        self.assertEqual(answer["sdp"], "v=0...json_answer")
        self.assertEqual(answer["type"], "answer")
        mock_post.assert_called_once_with(
            "http://127.0.0.1:1984/api/webrtc?src=bed_cam",
            data=b"v=0...offer",
            headers={"Content-Type": "application/sdp", "Accept": "application/sdp, application/json"},
            timeout=10.0,
        )

    def test_handle_offer_uses_configured_connection_timeout(self) -> None:
        engine = WebRTCEngine()
        config = EngineConfig(
            go2rtc_url="http://127.0.0.1:1984",
            go2rtc_stream="octocamrtc",
            connection_timeout=30.0,
        )

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "v=0\r\n"
        mock_resp.headers = {"Content-Type": "application/sdp"}

        with patch(
            "octoprint_octocamrtc.webrtc_engine.requests.post", return_value=mock_resp
        ) as mock_post:
            engine.handle_offer(
                sdp="v=0\r\n",
                sdp_type="offer",
                config=config,
            )

        self.assertEqual(mock_post.call_args.kwargs["timeout"], 30.0)

    def test_handle_offer_clamps_invalid_connection_timeout(self) -> None:
        engine = WebRTCEngine()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "v=0\r\n"
        mock_resp.headers = {"Content-Type": "application/sdp"}

        cases = [
            (0.0, 1.0),
            (999.0, 120.0),
            (float("nan"), 10.0),
        ]
        for raw_timeout, expected_timeout in cases:
            config = EngineConfig(
                go2rtc_url="http://127.0.0.1:1984",
                go2rtc_stream="octocamrtc",
                connection_timeout=raw_timeout,
            )
            with patch(
                "octoprint_octocamrtc.webrtc_engine.requests.post", return_value=mock_resp
            ) as mock_post:
                engine.handle_offer(sdp="v=0\r\n", sdp_type="offer", config=config)
            self.assertEqual(mock_post.call_args.kwargs["timeout"], expected_timeout)

    def test_capture_snapshot(self) -> None:
        engine = WebRTCEngine()
        config = EngineConfig(
            go2rtc_url="http://127.0.0.1:1984",
            go2rtc_stream="nozzle_cam",
        )

        fake_jpeg = b"\xff\xd8\xff\xe0fake_jpeg_bytes"
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = fake_jpeg

        with patch("octoprint_octocamrtc.webrtc_engine.requests.get", return_value=mock_resp) as mock_get:
            result = engine.capture_snapshot(config)

        self.assertEqual(result, fake_jpeg)
        mock_get.assert_called_once_with(
            "http://127.0.0.1:1984/api/frame.jpeg?src=nozzle_cam",
            timeout=5.0,
        )
        # Snapshot should now be cached
        cached = engine.get_cached_snapshot("nozzle_cam")
        self.assertEqual(cached, fake_jpeg)

    def test_get_cached_snapshot_with_max_age(self) -> None:
        engine = WebRTCEngine()
        config = EngineConfig(go2rtc_url="http://127.0.0.1:1984", go2rtc_stream="cam")
        mock_resp = MagicMock(status_code=200, content=b"jpeg1")

        with patch("octoprint_octocamrtc.webrtc_engine.requests.get", return_value=mock_resp):
            engine.capture_snapshot(config)

        # Fresh within 10s
        self.assertEqual(engine.get_cached_snapshot("cam", max_age=10.0), b"jpeg1")

        # Expired with 0s max_age
        self.assertIsNone(engine.get_cached_snapshot("cam", max_age=-1.0))

        # Missing stream
        self.assertIsNone(engine.get_cached_snapshot("nonexistent"))

    def test_update_snapshot_cache_handles_errors_gracefully(self) -> None:
        engine = WebRTCEngine()
        config = EngineConfig(go2rtc_url="http://127.0.0.1:1984", go2rtc_stream="cam")

        with patch(
            "octoprint_octocamrtc.webrtc_engine.requests.get",
            side_effect=RuntimeError("connection failed"),
        ):
            result = engine.update_snapshot_cache(config)

        self.assertIsNone(result)
        self.assertIsNone(engine.get_cached_snapshot("cam"))

    def test_clear_snapshot_cache(self) -> None:
        engine = WebRTCEngine()
        config = EngineConfig(go2rtc_url="http://127.0.0.1:1984", go2rtc_stream="cam1")
        mock_resp = MagicMock(status_code=200, content=b"data")

        with patch("octoprint_octocamrtc.webrtc_engine.requests.get", return_value=mock_resp):
            engine.capture_snapshot(config, stream_override="cam1")
            engine.capture_snapshot(config, stream_override="cam2")

        self.assertIsNotNone(engine.get_cached_snapshot("cam1"))
        self.assertIsNotNone(engine.get_cached_snapshot("cam2"))

        engine.clear_snapshot_cache("cam1")
        self.assertIsNone(engine.get_cached_snapshot("cam1"))
        self.assertIsNotNone(engine.get_cached_snapshot("cam2"))

        engine.clear_snapshot_cache()
        self.assertIsNone(engine.get_cached_snapshot("cam2"))


if __name__ == "__main__":
    unittest.main()
