"""Matching help articles to what someone is writing, so they may find the answer before asking."""

import re

from .models import Article

_STOP = set(
    "the a an and or but to of in on for with is are was were be been it its this that my our we i you your can cant "
    "not no how what when why does do did have has from at as by please help need want get got there their they "
    "after before just still any all some".split()
)


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in _STOP]


def suggest(text: str, limit: int = 3) -> list[Article]:
    """Articles ranked by how many of the words appear in the title, keywords and body."""
    wanted = set(words(text))
    if not wanted:
        return []
    scored = []
    for article in Article.objects.select_related("category"):
        title = set(words(article.title))
        keys = set(words(article.keywords))
        body = set(words(article.body))
        score = 3 * len(wanted & title) + 2 * len(wanted & keys) + len(wanted & body)
        if score >= 2:
            scored.append((score, article.views, article))
    scored.sort(key=lambda s: (-s[0], -s[1]))
    return [a for _, _, a in scored[:limit]]
