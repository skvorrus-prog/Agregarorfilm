"""Normalizers package."""
from src.normalizers.release_parser import ReleaseParser, ParsedRelease
from src.normalizers.title_normalizer import normalize_title, title_similarity, extract_year
from src.normalizers.genre_normalizer import normalize_genre, normalize_genres

__all__ = [
    "ReleaseParser",
    "ParsedRelease",
    "normalize_title",
    "title_similarity",
    "extract_year",
    "normalize_genre",
    "normalize_genres",
]
