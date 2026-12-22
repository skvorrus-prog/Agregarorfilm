"""Deduplicate movies by IMDb/TMDB ID, clean orphan rows, and enforce unique indexes."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Any, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from src.config.settings import config
from src.models.movie import Movie
from src.models.release_event import ReleaseEvent


def has_cyrillic(text: Optional[str]) -> bool:
    return bool(text and any("\u0400" <= ch <= "\u04ff" for ch in text))


def choose_canonical_id(rows: List[Dict[str, Any]], imdb_id: Optional[str] = None) -> str:
    """Prefers existing tt... ID matching imdb_id, else any tt..., else tmdb_..., else earliest detected."""
    if imdb_id:
        for r in rows:
            if r["id"] == imdb_id:
                return r["id"]
        if imdb_id.startswith("tt"):
            return imdb_id
    tt_rows = [r for r in rows if r["id"].startswith("tt")]
    if tt_rows:
        return sorted(tt_rows, key=lambda r: r["first_detected_at"])[0]["id"]
    tmdb_rows = [r for r in rows if r["id"].startswith("tmdb_")]
    if tmdb_rows:
        return sorted(tmdb_rows, key=lambda r: r["first_detected_at"])[0]["id"]
    return sorted(rows, key=lambda r: r["first_detected_at"])[0]["id"]


def pick_best_title(rows: List[Dict[str, Any]], base_row: Dict[str, Any]) -> str:
    if has_cyrillic(base_row["title"]):
        return base_row["title"]
    cyr_rows = [r for r in rows if has_cyrillic(r["title"])]
    if cyr_rows:
        return sorted(cyr_rows, key=lambda r: r["first_detected_at"])[0]["title"]
    return base_row["title"]


def pick_best_original_title(rows: List[Dict[str, Any]], base_row: Dict[str, Any]) -> Optional[str]:
    clean = [
        r["original_title"]
        for r in rows
        if r["original_title"] and "/" not in r["original_title"] and not has_cyrillic(r["original_title"])
    ]
    if clean:
        return clean[0]
    if base_row["original_title"]:
        return base_row["original_title"]
    for r in rows:
        if r["original_title"]:
            return r["original_title"]
    return None


def pick_best_overview(rows: List[Dict[str, Any]], base_row: Dict[str, Any]) -> Optional[str]:
    cyr = [r["overview"] for r in rows if has_cyrillic(r["overview"])]
    if cyr:
        return max(cyr, key=len)
    non_empty = [r["overview"] for r in rows if r["overview"] and r["overview"].strip()]
    if non_empty:
        return max(non_empty, key=len)
    return base_row["overview"]


def merge_group(conn: sqlite3.Connection, rows: List[Dict[str, Any]], imdb_id: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """Merges a group of duplicate movie rows into a single canonical movie record."""
    target_id = choose_canonical_id(rows, imdb_id=imdb_id)
    base_row = next((r for r in rows if r["id"] == target_id), sorted(rows, key=lambda r: r["first_detected_at"])[0])
    old_ids = [r["id"] for r in rows]

    def first_non_empty(field: str, empty_json: bool = False):
        val = base_row.get(field)
        if val not in (None, "") and (not empty_json or val != "[]"):
            return val
        for r in rows:
            v = r.get(field)
            if v not in (None, "") and (not empty_json or v != "[]"):
                return v
        return val

    merged = {
        "id": target_id,
        "title": pick_best_title(rows, base_row),
        "original_title": pick_best_original_title(rows, base_row),
        "year": first_non_empty("year"),
        "overview": pick_best_overview(rows, base_row),
        "poster": first_non_empty("poster"),
        "backdrop": first_non_empty("backdrop"),
        "genres": first_non_empty("genres", empty_json=True) or "[]",
        "countries": first_non_empty("countries", empty_json=True) or "[]",
        "runtime": first_non_empty("runtime"),
        "imdb_id": imdb_id or first_non_empty("imdb_id"),
        "tmdb_id": first_non_empty("tmdb_id"),
        "imdb_rating": first_non_empty("imdb_rating"),
        "imdb_vote_count": first_non_empty("imdb_vote_count"),
        "tmdb_rating": first_non_empty("tmdb_rating"),
        "tmdb_vote_count": first_non_empty("tmdb_vote_count"),
        "popularity": first_non_empty("popularity"),
        "popularity_source": first_non_empty("popularity_source"),
        "theatrical_release_date": first_non_empty("theatrical_release_date"),
        "digital_release_date": first_non_empty("digital_release_date"),
        "first_detected_at": min(r["first_detected_at"] for r in rows if r["first_detected_at"]),
        "last_updated_at": max(r["last_updated_at"] for r in rows if r["last_updated_at"]),
    }

    # Collect all release events across group and deduplicate by logical signature
    placeholders = ",".join("?" for _ in old_ids)
    event_rows = conn.execute(
        f"SELECT * FROM release_events WHERE movie_id IN ({placeholders}) ORDER BY COALESCE(source_release_date, detected_at) ASC",
        old_ids,
    ).fetchall()

    deduped_events: List[ReleaseEvent] = []
    seen_event_ids = set()
    seen_sigs = set()
    for er in event_rows:
        ev_dict = dict(er)
        sig = (
            ev_dict["source_name"],
            ev_dict["event_type"],
            ev_dict["quality"],
            ev_dict["resolution"],
            ev_dict["hdr"] or "",
            ev_dict["audio"] or "",
            ev_dict["language"] or "",
            ev_dict["release_group"] or "",
            ev_dict["source_release_date"] or "",
        )
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)
        # Recompute deterministic event ID for target movie_id if moved
        ev_obj = ReleaseEvent.create(
            movie_id=target_id,
            source_name=ev_dict["source_name"],
            event_type=ev_dict["event_type"],
            quality=ev_dict["quality"],
            resolution=ev_dict["resolution"],
            hdr=ev_dict["hdr"],
            audio=ev_dict["audio"],
            language=ev_dict["language"],
            release_group=ev_dict["release_group"],
            source_release_date=ev_dict["source_release_date"],
            detected_at=ev_dict["detected_at"],
            raw_title=ev_dict["raw_title"],
            details=json.loads(ev_dict["details"]) if ev_dict["details"] else None,
        )
        if ev_obj.id in seen_event_ids:
            continue
        seen_event_ids.add(ev_obj.id)
        deduped_events.append(ev_obj)

    # Recompute aggregates using domain model
    movie_obj = Movie(
        id=merged["id"],
        title=merged["title"],
        original_title=merged["original_title"],
        year=merged["year"],
        overview=merged["overview"],
        poster=merged["poster"],
        backdrop=merged["backdrop"],
        genres=json.loads(merged["genres"]),
        countries=json.loads(merged["countries"]),
        runtime=merged["runtime"],
        imdb_id=merged["imdb_id"],
        tmdb_id=merged["tmdb_id"],
        imdb_rating=merged["imdb_rating"],
        imdb_vote_count=merged["imdb_vote_count"],
        tmdb_rating=merged["tmdb_rating"],
        tmdb_vote_count=merged["tmdb_vote_count"],
        popularity=merged["popularity"],
        popularity_source=merged["popularity_source"],
        theatrical_release_date=merged["theatrical_release_date"],
        digital_release_date=merged["digital_release_date"],
        first_detected_at=merged["first_detected_at"],
        last_updated_at=merged["last_updated_at"],
        events=deduped_events,
    )
    movie_obj.recompute_aggregates()

    # Collect rating history rows and keep best entry per recorded_date
    rh_rows = conn.execute(
        f"SELECT * FROM rating_history WHERE movie_id IN ({placeholders})",
        old_ids,
    ).fetchall()
    best_rh: Dict[str, Dict[str, Any]] = {}
    for hr in rh_rows:
        hd = dict(hr)
        score = sum(
            1
            for k in ("imdb_rating", "imdb_vote_count", "popularity")
            if hd.get(k) is not None
        )
        date_key = hd["recorded_date"]
        if date_key not in best_rh or score > best_rh[date_key]["_score"]:
            hd["_score"] = score
            best_rh[date_key] = hd

    summary = {
        "old_ids": old_ids,
        "target_id": target_id,
        "title": movie_obj.title,
        "imdb_id": movie_obj.imdb_id,
        "events_before": len(event_rows),
        "events_after": len(deduped_events),
        "rating_rows_before": len(rh_rows),
        "rating_rows_after": len(best_rh),
    }

    if dry_run:
        return summary

    # Temporarily remove old rows (with FK off inside outer transaction), insert canonical + re-pointed children
    conn.execute(f"DELETE FROM release_events WHERE movie_id IN ({placeholders})", old_ids)
    conn.execute(f"DELETE FROM rating_history WHERE movie_id IN ({placeholders})", old_ids)
    conn.execute(f"DELETE FROM movies WHERE id IN ({placeholders})", old_ids)

    conn.execute(
        """
        INSERT INTO movies (
            id, title, original_title, year, overview, poster, backdrop,
            genres, countries, runtime, imdb_id, tmdb_id,
            imdb_rating, imdb_vote_count, tmdb_rating, tmdb_vote_count,
            popularity, popularity_source, theatrical_release_date,
            digital_release_date, first_detected_at, last_updated_at,
            status, best_quality, best_resolution, has_4k, has_hdr, has_ru_audio
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            movie_obj.id,
            movie_obj.title,
            movie_obj.original_title,
            movie_obj.year,
            movie_obj.overview,
            movie_obj.poster,
            movie_obj.backdrop,
            json.dumps(movie_obj.genres, ensure_ascii=False),
            json.dumps(movie_obj.countries, ensure_ascii=False),
            movie_obj.runtime,
            movie_obj.imdb_id,
            movie_obj.tmdb_id,
            movie_obj.imdb_rating,
            movie_obj.imdb_vote_count,
            movie_obj.tmdb_rating,
            movie_obj.tmdb_vote_count,
            movie_obj.popularity,
            movie_obj.popularity_source,
            movie_obj.theatrical_release_date,
            movie_obj.digital_release_date,
            movie_obj.first_detected_at,
            movie_obj.last_updated_at,
            movie_obj.status,
            movie_obj.best_quality,
            movie_obj.best_resolution,
            1 if movie_obj.has_4k else 0,
            1 if movie_obj.has_hdr else 0,
            1 if movie_obj.has_ru_audio else 0,
        ),
    )

    for ev in deduped_events:
        conn.execute(
            """
            INSERT OR IGNORE INTO release_events (
                id, movie_id, event_type, source_name, source_release_date,
                detected_at, quality, resolution, hdr, audio, language,
                release_group, raw_title, details
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ev.id,
                ev.movie_id,
                ev.event_type,
                ev.source_name,
                ev.source_release_date,
                ev.detected_at,
                ev.quality,
                ev.resolution,
                ev.hdr,
                ev.audio,
                ev.language,
                ev.release_group,
                ev.raw_title,
                json.dumps(ev.details or {}, ensure_ascii=False),
            ),
        )

    for hd in best_rh.values():
        conn.execute(
            """
            INSERT OR REPLACE INTO rating_history (
                movie_id, recorded_date, imdb_rating, imdb_vote_count,
                popularity, popularity_source
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                target_id,
                hd["recorded_date"],
                hd["imdb_rating"],
                hd["imdb_vote_count"],
                hd["popularity"],
                hd["popularity_source"],
            ),
        )

    return summary


def deduplicate_database(db_path: Path, dry_run: bool = False) -> Dict[str, Any]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    summaries: List[Dict[str, Any]] = []

    try:
        conn.execute("PRAGMA foreign_keys = OFF;")
        if not dry_run:
            conn.execute("BEGIN IMMEDIATE;")

        # 1. Merge duplicate imdb_id groups
        imdb_dups = conn.execute(
            """
            SELECT imdb_id, COUNT(*) c FROM movies
            WHERE imdb_id IS NOT NULL AND imdb_id != ''
            GROUP BY imdb_id HAVING c > 1
            ORDER BY imdb_id
            """
        ).fetchall()
        for g in imdb_dups:
            rows = [
                dict(r)
                for r in conn.execute("SELECT * FROM movies WHERE imdb_id = ?", (g["imdb_id"],)).fetchall()
            ]
            summaries.append(merge_group(conn, rows, imdb_id=g["imdb_id"], dry_run=dry_run))

        # 2. Merge any remaining duplicate tmdb_id groups
        tmdb_dups = conn.execute(
            """
            SELECT tmdb_id, COUNT(*) c FROM movies
            WHERE tmdb_id IS NOT NULL
            GROUP BY tmdb_id HAVING c > 1
            ORDER BY tmdb_id
            """
        ).fetchall()
        for g in tmdb_dups:
            rows = [
                dict(r)
                for r in conn.execute("SELECT * FROM movies WHERE tmdb_id = ?", (g["tmdb_id"],)).fetchall()
            ]
            if len(rows) > 1:
                summaries.append(merge_group(conn, rows, imdb_id=None, dry_run=dry_run))

        # 3. Clean orphan rows
        orphan_events = conn.execute(
            "SELECT COUNT(*) FROM release_events WHERE movie_id NOT IN (SELECT id FROM movies)"
        ).fetchone()[0]
        orphan_ratings = conn.execute(
            "SELECT COUNT(*) FROM rating_history WHERE movie_id NOT IN (SELECT id FROM movies)"
        ).fetchone()[0]

        if not dry_run:
            conn.execute("DELETE FROM release_events WHERE movie_id NOT IN (SELECT id FROM movies)")
            conn.execute("DELETE FROM rating_history WHERE movie_id NOT IN (SELECT id FROM movies)")

            # 4. Replace non-unique indexes with partial unique indexes
            conn.execute("DROP INDEX IF EXISTS idx_movies_imdb_id")
            conn.execute("DROP INDEX IF EXISTS idx_movies_tmdb_id")
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_movies_imdb_id ON movies (imdb_id) WHERE imdb_id IS NOT NULL AND imdb_id != ''"
            )
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_movies_tmdb_id ON movies (tmdb_id) WHERE tmdb_id IS NOT NULL"
            )
            conn.commit()

            # 5. Verify FK integrity, switch journal mode, and vacuum
            conn.execute("PRAGMA foreign_keys = ON;")
            fk_issues = conn.execute("PRAGMA foreign_key_check;").fetchall()
            if fk_issues:
                raise RuntimeError(f"Foreign key check failed after cleanup: {fk_issues}")
            conn.execute("PRAGMA journal_mode = DELETE;")
            conn.execute("VACUUM;")

        return {
            "dry_run": dry_run,
            "merged_groups": len(summaries),
            "orphan_events_removed": orphan_events,
            "orphan_ratings_removed": orphan_ratings,
            "groups": summaries,
        }
    except Exception:
        if not dry_run and conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Deduplicate movies and clean orphan records in releases.db")
    parser.add_argument("--dry-run", action="store_true", help="Report planned changes without modifying the database")
    parser.add_argument("--db", type=Path, default=config.database_path, help="Path to SQLite database")
    args = parser.parse_args()

    result = deduplicate_database(args.db, dry_run=args.dry_run)
    mode = "DRY-RUN" if args.dry_run else "APPLIED"
    print(f"[{mode}] Merged groups: {result['merged_groups']}")
    print(f"[{mode}] Orphan release_events: {result['orphan_events_removed']}")
    print(f"[{mode}] Orphan rating_history: {result['orphan_ratings_removed']}")
    for g in result["groups"]:
        print(
            f"  {g['old_ids']} -> {g['target_id']} ({g['title']!r}, imdb={g['imdb_id']}) "
            f"| events: {g['events_before']}->{g['events_after']} | ratings: {g['rating_rows_before']}->{g['rating_rows_after']}"
        )


if __name__ == "__main__":
    main()
