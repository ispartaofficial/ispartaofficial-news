"""Source-specific image context; the reviewed reader still proves each item.

No HTML search, filename match or image model can establish article/session
identity. These adapters re-read the same fields used by normal research.
"""
from bs4 import BeautifulSoup

from .district_readers import official_article
from .readers import article, dotted, isubu, sdu, text
from .scope_readers import archive_article, listed_sessions, ticket_sessions

VERSION = 'isparta-source-images-v1'
ARTICLE_SCOPES = {
    # The hero is outside .article-text and uses the publisher's own CDN.
    'bomba32': '.news-section .inner',
    'demokrat32': '.news-section .inner',
    'uyan32': '.news-section .inner',
    'haber32': '.news-section .inner',
    # The lazy hero has srcset only, outside the text-content child article.
    'ajans32': '.article-detail.news-detail',
    # 24 Dec 2026: the hero sits beside the body in the article's own column.
    'kanal32': '.grid.grid-cols-12 > div.col-span-12',
}
# These publishers supply natural originals as direct body paragraphs; their
# OpenGraph hero is often a headline collage (30 Oct: Ethem amca, Yiğit).
INLINE = {sid: '.article-text > p > img[src]' for sid in ('haber32', 'bomba32', 'demokrat32', 'uyan32')}
# 30 Dec 2026: Isparta Manşet letters every cover but shows the clean photographs
# in the story's own gallery and text, which its body selector does not span.
GALLERY = {'ispartamanset': ('article.article', '.article-photo-gallery img[src], .article-body img[src]')}
# Municipal and district portals put their own event photos in the body.
PAGE_READERS = {'archive_article': archive_article, 'official_portal': official_article}


def profile(source):
    reader = source.get('reader')
    if reader not in ('article', 'sdu', 'isubu', 'ticketing', 'listed_sessions', *PAGE_READERS):
        return {}
    inline = INLINE.get(source['id']) or ('img[src]' if reader in PAGE_READERS else None)
    scope, gallery = GALLERY.get(source['id'], (None, None))
    inline = gallery or inline
    return {'photo_identity_reader': VERSION,
            **({'photo_inline_scope': scope} if scope else {}),
            **({'photo_article_selector': ARTICLE_SCOPES[source['id']]}
               if source['id'] in ARTICLE_SCOPES else {}),
            **({'photo_inline_selector': inline} if inline else {})}


def page_rows(html, url, source):
    """Re-read a portal article with its own reviewed reader.

    The listing isn't fetched again: the page heading stands in for the
    listing title, and only a date printed on the page can match the item.
    Isparta Belediyesi prints none, and its robots.txt (like the district
    governorates') disallows /kurumlar, where its photos live, anyway.
    """
    soup = BeautifulSoup(html, 'html.parser')
    heading = soup.select_one(source['title_selector'])
    entry = {'url': url, 'title': text(heading) if heading else '', 'archive_date': None,
             'archive_date_conflict': False, 'feed_kind': 'news'}
    if source.get('photo_identity_date_selector'):
        # 24 Dec 2026, SDÜ news: the page prints only its last update day, the
        # listing its publication day. The update day may stand in for the
        # listing only to match the photograph, never as a publication date:
        # an article edited on a later day no longer matches and keeps no photo.
        days = [dotted(text(node)) for node in soup.select(source['photo_identity_date_selector'])]
        if len(days) == 1 and days[0]:
            entry['archive_date'] = days[0].isoformat()
    return [PAGE_READERS[source['reader']](html, url, source, entry)]


def identity_rows(html, url, source):
    reader = source.get('reader')
    rows = ([article(html, url, source)] if reader == 'article' else
            page_rows(html, url, source) if reader in PAGE_READERS else
            ticket_sessions(html, url, source) if reader == 'ticketing' else
            listed_sessions(html, url, source) if reader == 'listed_sessions' else
            {'sdu': sdu, 'isubu': isubu}[reader](html, source))
    for row in rows:
        if row['kind'] == 'event':
            row['end'] = row.get('end') or row.get('start')
            row['status'] = 'scheduled'
    return rows
