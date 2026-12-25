"""Owner content rules shared with Seferihisar: theatre only as a story, no surveys, no adverts.

2 Dec 2026, after the Seferihisar rules: "Tiyatro, elektrik kesintisi gibi
aktiviteler sadece Seferihisar için değil, Isparta sayfası için de geçerli."

- Theatre (Seferihisar, 2 Dec): "Tiyatro içerikleri de gönderi olarak
  yayınlanmasın. Sadece story olarak yayınlansın." A stage show gets
  story-only cards (`STORY_ONLY`), like a power cut; it never takes a feed post
  and never appears in a feed digest.
- Surveys (Seferihisar, 1 Dec): "Anketleri ... gönderi olarak paylaşma."
  Surveys are not published.
- Adverts (both pages, 7 Dec): "Reklam içerikleri olmasın." One firm's own
  promotion told as news is not published (`promotion.py`).
- Place: research already admits only Isparta events (a venue in Isparta, a
  ticket listing in the Isparta region) and Isparta news, and AEDAŞ power cuts
  only from their Isparta segments; power cuts already go out as stories only
  (31 Oct). Neither changes here.

Standard library only: the state writer may import this module.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from .domain import normalized

THEATRE_TEXT = re.compile(r'\btiyatro\w*|\bmüzikal\w*|\bçocuk oyunu\b|\bsahne oyunu\b|\bstand ?up\b')
# A place called a theatre is not a play: a concert in a "tiyatro salonu" or
# an amphitheatre stays. Matched on `normalized` text.
THEATRE_VENUE = re.compile(r'\bantik tiyatro\w*|\btiyatro salon\w*|\ba[cç]ik ?hava tiyatro\w*|\bamfi ?tiyatro\w*')
SURVEY_TEXT = re.compile(r'\banket\w*|\bkamuoyu ara[sş]tirma\w*|\bmemnuniyet ara[sş]tirma\w*')

REASONS = ('theatre_story_only', 'survey_excluded', 'firm_promotion')
# The `formats` of a card that goes out as a story and never as a feed post.
STORY_ONLY = ('story',)


def _text(item):
    return normalized((item.get('title') or '') + ' ' + (item.get('description') or ''))


def theatre_like(item: dict) -> bool:
    text = _text(item)
    stage = bool(THEATRE_TEXT.search(THEATRE_VENUE.sub(' ', text)))
    if item.get('category') == 'theatre':
        # The category came from "tiyatro" in a venue name only.
        return stage or not THEATRE_VENUE.search(text)
    if item.get('kind') != 'event':
        return False
    # Biletinial files every stage show (plays, children's plays, stand-up)
    # under its /tiyatro/ section, whatever the factory's category says.
    for key in ('url', 'ticket_url'):
        value = item.get(key)
        if isinstance(value, str) and '/tiyatro/' in urlsplit(value).path.casefold():
            return True
    return stage


def survey_like(item: dict) -> bool:
    return bool(SURVEY_TEXT.search(_text(item)))


def reason(item: dict | None) -> str | None:
    """Why an item is not published at all under the owner's rules, or None."""
    if item and survey_like(item):
        return 'survey_excluded'
    from .promotion import reason as promotion_reason
    return promotion_reason(item)


def feed_reason(item: dict | None) -> str | None:
    """Why an item cannot be part of a feed post (a card or a digest), or None."""
    if found := reason(item):
        return found
    return 'theatre_story_only' if item and theatre_like(item) else None


def post_reason(post: dict, items: dict[str, dict]) -> str | None:
    """A queued card for, or a digest naming, an item outside the owner's rules.

    A theatre card queued as a feed post before 2 Dec 2026 is held until the
    next run rewrites it as a story-only card; a digest naming theatre is held.
    """
    from .schedule import post_references
    story = tuple(post.get('formats') or ()) == STORY_ONLY
    for item in post_references(post, items):
        if found := (reason(item) if story else feed_reason(item)):
            return found
    return None
