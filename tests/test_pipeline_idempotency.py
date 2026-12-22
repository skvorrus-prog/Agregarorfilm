"""Integration tests verifying multi-run idempotency and duplicate elimination."""
import json
import tempfile
from pathlib import Path

from src.collectors.fixture import FixtureSource
from src.config.settings import Settings
from src.pipeline.runner import PipelineRunner
from src.storage.repository import MovieRepository


def test_pipeline_multi_run_idempotency():
    """Verifies that running pipeline multiple times does not duplicate movies or events."""
    fixture_path = Path(__file__).parent / "fixtures" / "sample_releases.json"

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

        repo = MovieRepository(settings.database_path)
        source = FixtureSource(fixture_path)
        runner = PipelineRunner(repository=repo, sources=[source], settings=settings)

        # 1. First Run
        res1 = runner.run()
        assert res1["status"] == "SUCCESS"
        assert res1["total_movies"] == 3
        assert res1["new_movies_count"] == 3
        assert res1["new_events_count"] == 3

        # 2. Second Run with identical data
        res2 = runner.run()
        assert res2["status"] == "SUCCESS"
        assert res2["total_movies"] == 3
        assert res2["new_movies_count"] == 0  # No new movies!
        assert res2["new_events_count"] == 0  # No duplicate events!

        # 3. Third Run
        res3 = runner.run()
        assert res3["status"] == "SUCCESS"
        assert res3["total_movies"] == 3
        assert res3["new_movies_count"] == 0
        assert res3["new_events_count"] == 0

        # Check database directly
        all_movies = repo.get_all_movies(load_events=True)
        assert len(all_movies) == 3
        for m in all_movies:
            assert len(m.events) == 1

        # Check generated daily history snapshot
        oct_snap = settings.history_dir / "2024" / "10" / "01.json"
        assert oct_snap.exists()
        with open(oct_snap, "r", encoding="utf-8") as f:
            snap_data = json.load(f)
            assert snap_data["date"] == "2024-10-01"
            assert snap_data["count"] == 1
            assert snap_data["movies"][0]["title"] == "Дэдпул и Росомаха"

        repo.close()


def test_pipeline_enrichment_deduplicates_by_imdb_id():
    """Two releases with different titles that enrich to the same IMDb ID must merge into one movie."""
    from src.collectors.base import BaseSource, RawRelease, SourceResult
    from src.collectors.cinemeta import CinemetaSource
    from src.models.enums import PipelineStatus

    class StubRSS(BaseSource):
        def __init__(self):
            super().__init__(name="ReleaseRSS")

        def fetch_releases(self, date_from=None, date_to=None):
            return SourceResult(
                source_name=self.name,
                status=PipelineStatus.SUCCESS,
                items_count=2,
                releases=[
                    RawRelease(
                        raw_title="Блеф / The Bluff (2026) WEB-DL",
                        source_name="ReleaseRSS",
                        parsed_title="Блеф",
                        parsed_original_title="The Bluff",
                        parsed_year=2026,
                        metadata={"quality": "WEB-DL", "resolution": "1080p"},
                    ),
                    RawRelease(
                        raw_title="Утёс / Cliff (2026) WEB-DL 2160p",
                        source_name="ReleaseRSS",
                        parsed_title="Утёс",
                        parsed_original_title="Cliff",
                        parsed_year=2026,
                        metadata={"quality": "WEB-DL", "resolution": "2160p"},
                    ),
                ],
            )

    class StubCinemeta(CinemetaSource):
        def fetch_releases(self, date_from=None, date_to=None):
            return SourceResult(source_name=self.name, status=PipelineStatus.SUCCESS, items_count=0, releases=[])

        def search_movie(self, title, year=None):
            return {
                "imdb_id": "tt14181714",
                "poster": "https://example.com/poster.jpg",
                "imdb_rating": 5.8,
            }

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
        repo = MovieRepository(settings.database_path)
        runner = PipelineRunner(repository=repo, sources=[StubCinemeta(), StubRSS()], settings=settings)

        res = runner.run()
        assert res["status"] == "SUCCESS"
        assert res["total_movies"] == 1
        assert res["new_movies_count"] == 1

        movies = repo.get_all_movies(load_events=True)
        assert len(movies) == 1
        assert movies[0].id == "tt14181714"
        assert movies[0].imdb_id == "tt14181714"
        assert movies[0].best_resolution == "2160p"
        assert len(movies[0].events) == 2

        repo.close()

