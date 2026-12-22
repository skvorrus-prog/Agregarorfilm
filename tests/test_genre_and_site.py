"""Unit tests for genre normalization and static site SEO/escaping safety."""
import tempfile
from pathlib import Path

from scripts.build_site import generate_individual_movie_pages, generate_robots, generate_sitemap
from src.config.settings import config
from src.models.movie import Movie
from src.models.release_event import ReleaseEvent
from src.normalizers.genre_normalizer import normalize_genre, normalize_genres


def test_normalize_genre_en_and_ru():
    assert normalize_genre("Drama") == "Драма"
    assert normalize_genre("драма") == "Драма"
    assert normalize_genre("Science Fiction") == "Фантастика"
    assert normalize_genre("Sci-Fi") == "Фантастика"
    assert normalize_genre("фантастика") == "Фантастика"
    assert normalize_genre("TV Movie") == "ТВ-фильм"
    assert normalize_genre("телевизионный фильм") == "ТВ-фильм"
    assert normalize_genre("  ") is None
    assert normalize_genre("CustomGenre") == "CustomGenre"


def test_normalize_genres_deduplicates_preserving_order():
    raw = ["Drama", "драма", "Action", "боевик", "Sci-Fi", "Science Fiction", "Comedy"]
    assert normalize_genres(raw) == ["Драма", "Боевик", "Фантастика", "Комедия"]
    assert normalize_genres([]) == []
    assert normalize_genres(None) == []


def test_sitemap_and_robots_use_project_base_url():
    m = Movie(id="tt1234567", title="Test", last_updated_at="2026-12-22T10:00:00+00:00")
    with tempfile.TemporaryDirectory() as tmp_dir:
        out = Path(tmp_dir)
        generate_sitemap([m], out)
        generate_robots(out)

        sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
        robots = (out / "robots.txt").read_text(encoding="utf-8")

        assert config.site_base_url in sitemap
        assert f"{config.site_base_url}/movie/tt1234567.html" in sitemap
        assert "digitalreleases.github.io" not in sitemap
        assert f"Sitemap: {config.site_base_url}/sitemap.xml" in robots


def test_movie_page_escapes_html_and_rejects_unsafe_poster():
    movie = Movie(
        id="tt0000001",
        title='<script>alert("xss")</script>',
        original_title='Orig "<b>bad</b>"',
        year=2026,
        overview="Plot <img src=x onerror=alert(1)>",
        poster="javascript:alert(1)",
        genres=["Драма<script>"],
        countries=["США&Co"],
        imdb_id='tt0000001"><script>',
        events=[
            ReleaseEvent.create(
                movie_id="tt0000001",
                source_name="RSS<bad>",
                quality="WEB-DL",
                resolution="1080p",
                release_group="Grp<b>1</b>",
            )
        ],
    )
    with tempfile.TemporaryDirectory() as tmp_dir:
        out = Path(tmp_dir)
        generate_individual_movie_pages([movie], out)
        html = (out / "movie" / "tt0000001.html").read_text(encoding="utf-8")

        assert "<script>alert" not in html
        assert "<img src=x onerror=alert(1)>" not in html
        assert "&lt;img src=x onerror=alert(1)&gt;" in html
        assert "javascript:alert(1)" not in html
        assert "../images/no-poster.svg" in html
        assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in html
        assert "Grp&lt;b&gt;1&lt;/b&gt;" in html
        assert "RSS&lt;bad&gt;" in html


def test_compact_web_export_strips_details_and_injects_version():
    import json
    from scripts.build_site import inject_data_version
    from src.config.settings import Settings
    from src.storage.history_exporter import HistoryExporter

    movie = Movie(
        id="tt0000002",
        title="Фильм",
        year=2026,
        events=[
            ReleaseEvent.create(
                movie_id="tt0000002",
                source_name="ReleaseRSS",
                quality="WEB-DL",
                resolution="1080p",
                raw_title="Movie.2026.1080p.WEB-DL",
                details={"overview": "HUGE DUPLICATED OVERVIEW" * 20},
            )
        ],
    )
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)
        settings = Settings(
            base_dir=tmp,
            data_dir=tmp / "data",
            history_dir=tmp / "data" / "history",
            website_dir=tmp / "website",
            website_data_dir=tmp / "website" / "data",
            database_path=tmp / "data" / "releases.db",
            logs_dir=tmp / "logs",
        )
        settings.ensure_directories()
        (settings.website_dir / "index.html").write_text(
            '<html><head><meta name="data-version" content=""></head></html>',
            encoding="utf-8",
        )

        exporter = HistoryExporter(settings)
        version = exporter.export_website_data([movie], {"total_releases": 1})
        assert len(version) == 12

        catalog = json.loads((settings.website_data_dir / "catalog.json").read_text(encoding="utf-8"))
        assert len(catalog) == 1
        assert "details" not in catalog[0]["events"][0]
        assert "raw_title" not in catalog[0]["events"][0]
        assert catalog[0]["events"][0]["quality"] == "WEB-DL"

        inject_data_version(settings.website_dir, version)
        index_html = (settings.website_dir / "index.html").read_text(encoding="utf-8")
        assert f'<meta name="data-version" content="{version}">' in index_html

