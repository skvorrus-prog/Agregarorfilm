"""Unit and integration tests for Telegram pipeline health alerts."""
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.collectors.base import BaseSource, SourceResult
from src.config.settings import Settings
from src.models.enums import PipelineStatus
from src.pipeline.runner import PipelineRunner
from src.pipeline.telegram import TelegramNotifier
from src.storage.repository import MovieRepository


class _StaticSource(BaseSource):
    def __init__(self, name: str, status: PipelineStatus, error_message: str | None = None):
        super().__init__(name)
        self._status = status
        self._error_message = error_message

    def fetch_releases(self, date_from=None, date_to=None) -> SourceResult:
        return SourceResult(
            source_name=self.name,
            status=self._status,
            releases=[],
            error_message=self._error_message,
            items_count=0,
        )


def _make_settings(tmp: Path, token: str = "", chat_id: str = "") -> Settings:
    return Settings(
        base_dir=tmp,
        data_dir=tmp / "data",
        history_dir=tmp / "data" / "history",
        website_dir=tmp / "website",
        website_data_dir=tmp / "website" / "data",
        database_path=tmp / "data" / "releases.db",
        logs_dir=tmp / "logs",
        telegram_bot_token=token,
        telegram_chat_id=chat_id,
    )


def test_format_alert_message_escapes_html_and_truncates_error():
    with tempfile.TemporaryDirectory() as tmp_dir:
        notifier = TelegramNotifier(_make_settings(Path(tmp_dir), "tok", "123"))
        long_err = "<urlopen error> & " + ("x" * 400)
        msg = notifier.format_alert_message(
            PipelineStatus.PARTIAL_SUCCESS,
            {
                "TMDB": {"status": "SUCCESS", "count": 20, "error": None},
                "ReleaseRSS": {"status": "PARTIAL_SUCCESS", "count": 5, "error": long_err},
            },
        )

        assert "PARTIAL_SUCCESS" in msg
        assert "ReleaseRSS" in msg
        assert "TMDB" not in msg
        assert "&lt;urlopen error&gt; &amp;" in msg
        assert "<urlopen error>" not in msg
        assert "..." in msg


def test_notify_pipeline_alert_skipped_without_credentials():
    with tempfile.TemporaryDirectory() as tmp_dir:
        notifier = TelegramNotifier(_make_settings(Path(tmp_dir), "", ""))
        with patch("src.pipeline.telegram.requests.post") as mock_post:
            sent = notifier.notify_pipeline_alert(
                PipelineStatus.FAILED,
                {"TMDB": {"status": "FAILED", "count": 0, "error": "boom"}},
            )

        assert sent is False
        mock_post.assert_not_called()


def test_runner_alerts_on_source_partial_success_and_failed_not_success():
    mock_resp = MagicMock()
    mock_resp.status_code = 200

    with tempfile.TemporaryDirectory() as tmp_dir:
        settings = _make_settings(Path(tmp_dir), "bot-token", "chat-1")
        repo = MovieRepository(settings.database_path)

        # 1. All SUCCESS -> no alert
        ok_runner = PipelineRunner(
            repository=repo,
            sources=[_StaticSource("TMDB", PipelineStatus.SUCCESS)],
            settings=settings,
        )
        with patch("src.pipeline.telegram.requests.post", return_value=mock_resp) as mock_post:
            res_ok = ok_runner.run()
        assert res_ok["status"] == "SUCCESS"
        assert res_ok["alert_sent"] is False
        mock_post.assert_not_called()

        # 2. One source returns PARTIAL_SUCCESS -> overall PARTIAL_SUCCESS + alert sent
        partial_runner = PipelineRunner(
            repository=repo,
            sources=[
                _StaticSource("TMDB", PipelineStatus.SUCCESS),
                _StaticSource("ReleaseRSS", PipelineStatus.PARTIAL_SUCCESS, "feed timeout"),
            ],
            settings=settings,
        )
        with patch("src.pipeline.telegram.requests.post", return_value=mock_resp) as mock_post:
            res_partial = partial_runner.run()
        assert res_partial["status"] == "PARTIAL_SUCCESS"
        assert res_partial["alert_sent"] is True
        mock_post.assert_called_once()
        payload = mock_post.call_args.kwargs["json"]
        assert payload["parse_mode"] == "HTML"
        assert payload["disable_web_page_preview"] is True
        assert "ReleaseRSS" in payload["text"]
        assert "feed timeout" in payload["text"]

        # 3. All sources FAILED -> overall FAILED + alert sent
        failed_runner = PipelineRunner(
            repository=repo,
            sources=[_StaticSource("TMDB", PipelineStatus.FAILED, "500 error")],
            settings=settings,
        )
        with patch("src.pipeline.telegram.requests.post", return_value=mock_resp) as mock_post:
            res_failed = failed_runner.run()
        assert res_failed["status"] == "FAILED"
        assert res_failed["alert_sent"] is True
        mock_post.assert_called_once()
        assert "FAILED" in mock_post.call_args.kwargs["json"]["text"]
