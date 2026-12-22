"""Telegram notification service for newly detected digital releases."""
import html
import logging
from typing import Any, Dict, List
import requests

from src.models.enums import PipelineStatus
from src.models.movie import Movie
from src.config.settings import Settings, config

logger = logging.getLogger(__name__)


class TelegramNotifier:
    """Sends release notifications to a Telegram chat if credentials are provided."""

    def __init__(self, settings: Settings = config):
        self.bot_token = settings.telegram_bot_token
        self.chat_id = settings.telegram_chat_id
        self.enabled = bool(self.bot_token and self.chat_id)

    def format_movie_message(self, movie: Movie) -> str:
        """Constructs a clean Telegram message for a digital release."""
        orig = f" ({movie.original_title})" if movie.original_title and movie.original_title != movie.title else ""
        year_str = f" [{movie.year}]" if movie.year else ""

        rating_str = f"⭐ IMDb: {movie.imdb_rating}" if movie.imdb_rating is not None else "⭐ IMDb: —"
        if movie.imdb_vote_count:
            rating_str += f" ({movie.imdb_vote_count:,} голосов)"

        pop_str = f"🔥 Популярность: {movie.popularity} ({movie.popularity_source or 'TMDB'})" if movie.popularity else ""

        tags = []
        if movie.best_quality != "unknown":
            tags.append(movie.best_quality)
        if movie.best_resolution != "unknown":
            tags.append(movie.best_resolution)
        if movie.has_4k:
            tags.append("4K")
        if movie.has_hdr:
            tags.append("HDR")
        if movie.has_ru_audio:
            tags.append("RU audio")

        tags_line = " • ".join(tags) if tags else "Цифровой релиз"
        date_line = f"📅 Digital release: {movie.digital_release_date or movie.first_detected_at[:10]}"

        lines = [
            f"🎬 <b>{movie.title}</b>{orig}{year_str}",
            "",
            rating_str,
        ]
        if pop_str:
            lines.append(pop_str)
        lines.extend([
            f"🎞 <code>{tags_line}</code>",
            date_line,
        ])

        if movie.overview:
            short_overview = movie.overview[:180] + "..." if len(movie.overview) > 180 else movie.overview
            lines.append(f"\n<i>{short_overview}</i>")

        return "\n".join(lines)

    def _send_message(self, text: str, disable_web_page_preview: bool = False) -> bool:
        """Sends a single HTML message via Telegram Bot API."""
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": disable_web_page_preview,
        }
        try:
            resp = requests.post(url, json=payload, timeout=8.0)
            if resp.status_code == 200:
                return True
            logger.warning(f"Telegram API warning: {resp.status_code} - {resp.text}")
        except Exception as e:
            logger.error(f"Failed to send Telegram notification: {e}")
        return False

    def format_alert_message(self, status: PipelineStatus, source_summaries: Dict[str, Any]) -> str:
        """Constructs an HTML-escaped Telegram alert message for pipeline degradation/failure."""
        icon = "🚨" if status == PipelineStatus.FAILED else "⚠️"
        title = "Сбой пайплайна релизов" if status == PipelineStatus.FAILED else "Частичный сбой пайплайна релизов"

        lines = [
            f"{icon} <b>{title}</b>",
            f"Статус: <code>{html.escape(status.value)}</code>",
            "",
            "<b>Источники:</b>",
        ]

        problem_sources = {
            name: info
            for name, info in source_summaries.items()
            if info.get("status") != PipelineStatus.SUCCESS.value
        }
        entries = problem_sources or source_summaries

        for src_name, info in entries.items():
            src_status = html.escape(str(info.get("status", "UNKNOWN")))
            items_count = info.get("count", 0)
            line = f"• <b>{html.escape(str(src_name))}</b>: <code>{src_status}</code> ({items_count} items)"
            error = info.get("error")
            if error:
                error_text = str(error)
                if len(error_text) > 300:
                    error_text = error_text[:297] + "..."
                line += f"\n  <i>{html.escape(error_text)}</i>"
            lines.append(line)

        return "\n".join(lines)

    def notify_new_releases(self, new_movies: List[Movie]) -> int:
        """Sends notifications for newly detected movies. Returns count sent."""
        if not self.enabled:
            logger.info("Telegram notification skipped: credentials not configured.")
            return 0

        sent_count = 0
        # Limit to 10 per run to prevent flood limit
        for movie in new_movies[:10]:
            text = self.format_movie_message(movie)
            if self._send_message(text, disable_web_page_preview=False):
                sent_count += 1

        return sent_count

    def notify_pipeline_alert(self, status: PipelineStatus, source_summaries: Dict[str, Any]) -> bool:
        """Sends a Telegram alert when pipeline finishes with PARTIAL_SUCCESS or FAILED."""
        if not self.enabled:
            logger.info("Telegram alert skipped: credentials not configured.")
            return False

        text = self.format_alert_message(status, source_summaries)
        return self._send_message(text, disable_web_page_preview=True)
