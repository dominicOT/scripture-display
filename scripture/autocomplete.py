"""Offline reference autocomplete for the manual search box.

Understands shorthand such as "jn 3 16", "1 cor 13:4-7", "ps 23", "first john 4".
Works purely from the local Bible database, so it keeps working when
speech detection is struggling or unavailable.
"""
import re
from dataclasses import dataclass
from typing import Optional

from scripture.book_mappings import BOOK_NAMES


@dataclass
class Suggestion:
    label: str          # what the list shows
    completion: str     # text put into the search box when chosen
    # Set when the suggestion is a full reference that can be displayed
    book: Optional[str] = None
    chapter: Optional[int] = None
    verses: Optional[str] = None   # "16" or "16-18"


_REFERENCE = re.compile(
    r'^\s*(?P<book>(?:[1-3]\s*)?[a-z][a-z .]*?)\s*'
    r'(?:(?P<chapter>\d+)'
    r'(?:\s*(?P<sep>[:.\s])\s*(?P<start>\d*)'
    r'(?:\s*-\s*(?P<end>\d*))?)?)?\s*$'
)


def _normalize(text):
    text = text.lower().replace('.', ' ')
    text = re.sub(r'^\s*(first|1st)\s+', '1 ', text)
    text = re.sub(r'^\s*(second|2nd)\s+', '2 ', text)
    text = re.sub(r'^\s*(third|3rd)\s+', '3 ', text)
    text = re.sub(r'^\s*iii\s+', '3 ', text)
    text = re.sub(r'^\s*ii\s+', '2 ', text)
    text = re.sub(r'^\s*i\s+(?=[a-z])', '1 ', text)
    return re.sub(r'\s+', ' ', text).strip()


def _squash(text):
    return text.replace(' ', '')


class ReferenceAutocomplete:
    MAX_SUGGESTIONS = 10
    PREVIEW_CHARS = 70

    def __init__(self, lookup):
        self.lookup = lookup
        self.books = [(b['name'], b['chapter_count']) for b in lookup.get_all_books()]
        self.chapter_counts = dict(self.books)
        self.verse_counts = lookup.get_verse_counts()
        self._chapter_cache = {}

        # (book order, canonical name, normalised alias) for every alias
        self._aliases = []
        for order, (name, _) in enumerate(self.books):
            aliases = {name} | set(BOOK_NAMES.get(name, []))
            for alias in aliases:
                self._aliases.append((order, name, _normalize(alias)))

    # --- Books -------------------------------------------------------------

    def match_books(self, text):
        """Books matching what has been typed, best first."""
        query = _normalize(text)
        if not query:
            return []
        squashed = _squash(query)
        scores = {}
        for order, name, alias in self._aliases:
            canonical = _normalize(name)
            if alias == query or _squash(alias) == squashed:
                score = 0
            elif canonical.startswith(query) or _squash(canonical).startswith(squashed):
                score = 1
            elif alias.startswith(query) or _squash(alias).startswith(squashed):
                score = 2
            elif any(word.startswith(query) for word in canonical.split()):
                score = 3   # e.g. "john" also offers 1 John, 2 John
            else:
                continue
            if score < scores.get(name, (99,))[0]:
                scores[name] = (score, order)
        return [name for name, _ in sorted(scores.items(), key=lambda kv: kv[1])]

    def suggest_books(self, text):
        return [Suggestion(f"{name}   ({self.chapter_counts[name]} ch)", name)
                for name in self.match_books(text)[:self.MAX_SUGGESTIONS]]

    # --- Full references ---------------------------------------------------

    def suggest(self, text, translation="KJV"):
        query = _normalize(text)
        if not query:
            return []
        # Just a number so far ("1", "2 "): offer the numbered books
        if re.fullmatch(r'[1-3]', query):
            return [Suggestion(f"{name}   ({self.chapter_counts[name]} ch)", name + " ")
                    for name, _ in self.books if name.startswith(query + " ")][:self.MAX_SUGGESTIONS]

        match = _REFERENCE.match(query)
        if not match:
            return []
        books = self.match_books(match['book'])
        if not books:
            return []

        chapter = match['chapter']
        if chapter is None:
            return [Suggestion(f"{name}   ({self.chapter_counts[name]} ch)", name + " ")
                    for name in books[:self.MAX_SUGGESTIONS]]

        # A separator after the chapter ("3:", "3 ", "3.") means we are on to verses
        on_verses = match['sep'] is not None or re.search(r'\d[\s:.]+$', text)
        if not on_verses:
            return self._suggest_chapters(books, chapter)
        return self._suggest_verses(books, int(chapter), match['start'], match['end'], translation)

    def _suggest_chapters(self, books, typed):
        results = []
        for name in books:
            count = self.chapter_counts[name]
            exact = int(typed)
            candidates = ([exact] if 1 <= exact <= count else []) + \
                [c for c in range(1, count + 1) if str(c).startswith(typed) and c != exact]
            for ch in candidates:
                verses = self.verse_counts.get((name, ch), 0)
                results.append(Suggestion(f"{name} {ch}   ({verses} verses)", f"{name} {ch}:"))
                if len(results) >= self.MAX_SUGGESTIONS:
                    return results
        return results

    def _suggest_verses(self, books, chapter, start, end, translation):
        # Verses are suggested for the best book that has this chapter
        name = next((b for b in books if chapter <= self.chapter_counts[b]), None)
        if name is None:
            return []
        texts = self.chapter_text(name, chapter, translation)
        last = self.verse_counts.get((name, chapter), max(texts, default=0))
        ref = f"{name} {chapter}"

        if end is not None and start:
            # Range: suggest end verses after the start verse
            first = int(start)
            candidates = self._numbers(end, first + 1, last)
            return [Suggestion(f"{ref}:{first}-{v}   {self._preview(texts.get(v, ''))}",
                               f"{ref}:{first}-{v}", name, chapter, f"{first}-{v}")
                    for v in candidates[:self.MAX_SUGGESTIONS]]

        candidates = self._numbers(start, 1, last)
        return [Suggestion(f"{ref}:{v}   {self._preview(texts.get(v, ''))}",
                           f"{ref}:{v}", name, chapter, str(v))
                for v in candidates[:self.MAX_SUGGESTIONS]]

    @staticmethod
    def _numbers(typed, low, high):
        if not typed:
            return list(range(low, high + 1))
        exact = int(typed)
        rest = [n for n in range(low, high + 1) if str(n).startswith(typed) and n != exact]
        return ([exact] if low <= exact <= high else []) + rest

    def _preview(self, text):
        text = text.strip()
        if len(text) > self.PREVIEW_CHARS:
            text = text[:self.PREVIEW_CHARS].rsplit(' ', 1)[0] + "…"
        return text

    def chapter_text(self, book, chapter, translation):
        key = (book, chapter, translation)
        if key not in self._chapter_cache:
            self._chapter_cache[key] = self.lookup.get_chapter(book, chapter, translation)
        return self._chapter_cache[key]
