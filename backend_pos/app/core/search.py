"""Shared helpers for accent-insensitive search in PostgreSQL and Python."""

import unicodedata

from sqlalchemy import and_, func, or_
from sqlalchemy.sql.elements import ColumnElement


def normalize_search_text(value: str | None) -> str:
    text = unicodedata.normalize("NFD", value or "")
    return "".join(char for char in text if unicodedata.category(char) != "Mn").lower()


def search_terms(value: str | None) -> list[str]:
    return [term.strip(",;:!?.") for term in normalize_search_text(value).split() if term.strip(",;:!?.")]


def contains_all_terms_without_accents(columns: list[ColumnElement], value: str) -> ColumnElement:
    """Require every word, letting each word match any searchable column."""
    terms = search_terms(value)
    if not terms:
        return and_(True)
    return and_(*[
        or_(*(contains_text_without_accents(column, term) for column in columns))
        for term in terms
    ])


def search_relevance(query: str | None, groups: list[list[str | None]]) -> int:
    """Lower scores are better; groups are listed from most to least important."""
    terms = search_terms(query)
    if not terms:
        return 0
    normalized_groups = [[normalize_search_text(field) for field in group if field] for group in groups]
    phrase = " ".join(terms)
    if len(terms) == 1 and phrase in normalized_groups[0]:
        return 0
    if len(terms) == 1:
        exact_group = next((index for index, group in enumerate(normalized_groups) if phrase in group), None)
        if exact_group is not None:
            return 10 + exact_group
    if any(field.startswith(phrase) for field in normalized_groups[0]):
        return 1
    for index, group in enumerate(normalized_groups):
        if any(field.startswith(phrase) for field in group):
            return 10 + index
    for index, group in enumerate(normalized_groups):
        if all(any(term in field for field in group) for term in terms):
            return 20 + index
    return 100


def contains_text_without_accents(column: ColumnElement, value: str) -> ColumnElement:
    """Match a column using case- and accent-insensitive substring search.

    The ``unaccent`` PostgreSQL extension is installed by the Alembic migration
    ``a6b7c8d9e0f1``. Wildcard behavior is kept compatible with existing ILIKE
    filters.
    """
    pattern = f"%{value.strip()}%"
    return func.unaccent(func.lower(column)).like(
        func.unaccent(func.lower(pattern))
    )
