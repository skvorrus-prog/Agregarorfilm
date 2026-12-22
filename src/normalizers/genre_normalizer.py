"""Normalizes movie genre labels across English and Russian sources to canonical Russian names."""
from typing import Iterable, List, Optional

GENRE_MAP = {
    # Drama
    "drama": "Драма",
    "драма": "Драма",
    # Action
    "action": "Боевик",
    "боевик": "Боевик",
    # Thriller
    "thriller": "Триллер",
    "триллер": "Триллер",
    # Comedy
    "comedy": "Комедия",
    "комедия": "Комедия",
    # Horror
    "horror": "Ужасы",
    "ужасы": "Ужасы",
    # Adventure
    "adventure": "Приключения",
    "приключения": "Приключения",
    # Crime
    "crime": "Криминал",
    "криминал": "Криминал",
    # Documentary
    "documentary": "Документальный",
    "документальный": "Документальный",
    # Romance
    "romance": "Мелодрама",
    "мелодрама": "Мелодрама",
    # Mystery
    "mystery": "Детектив",
    "детектив": "Детектив",
    # Sci-Fi
    "sci-fi": "Фантастика",
    "scifi": "Фантастика",
    "science fiction": "Фантастика",
    "фантастика": "Фантастика",
    # Fantasy
    "fantasy": "Фэнтези",
    "фэнтези": "Фэнтези",
    # Family
    "family": "Семейный",
    "семейный": "Семейный",
    # Biography
    "biography": "Биография",
    "биография": "Биография",
    # History
    "history": "История",
    "история": "История",
    # Animation
    "animation": "Мультфильм",
    "мультфильм": "Мультфильм",
    # Music / Musical
    "music": "Музыка",
    "музыка": "Музыка",
    "musical": "Мюзикл",
    "мюзикл": "Мюзикл",
    # War
    "war": "Военный",
    "военный": "Военный",
    # TV Movie
    "tv movie": "ТВ-фильм",
    "телевизионный фильм": "ТВ-фильм",
    "тв-фильм": "ТВ-фильм",
    # Sport
    "sport": "Спорт",
    "спорт": "Спорт",
    # Western
    "western": "Вестерн",
    "вестерн": "Вестерн",
    # Common extras
    "short": "Короткометражка",
    "короткометражка": "Короткометражка",
    "film-noir": "Нуар",
    "нуар": "Нуар",
    "news": "Новости",
    "reality-tv": "Реалити-шоу",
    "talk-show": "Ток-шоу",
    "game-show": "Игровое шоу",
}


def normalize_genre(genre: Optional[str]) -> Optional[str]:
    """Maps a single genre name to its canonical Russian label."""
    if not genre:
        return None
    cleaned = genre.strip()
    if not cleaned:
        return None
    key = " ".join(cleaned.lower().split())
    return GENRE_MAP.get(key, cleaned[0].upper() + cleaned[1:])


def normalize_genres(genres: Optional[Iterable[str]]) -> List[str]:
    """Normalizes and deduplicates a sequence of genres while preserving order."""
    if not genres:
        return []
    result: List[str] = []
    seen = set()
    for g in genres:
        canonical = normalize_genre(g)
        if canonical and canonical not in seen:
            seen.add(canonical)
            result.append(canonical)
    return result
