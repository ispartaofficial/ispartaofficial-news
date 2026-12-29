"""25 Dec 2026: the publisher erased the photo credit, so no photo card went out.

Research prints "Fotoğraf: <kaynak>" and seals the caption in the visual review.
`prepare()` runs again right before publishing and rebuilt the caption without
that line: every card with a photograph failed as `visual_review_missing`.
"""
import json
from contextlib import closing

import pytest

from news_engine.domain import parse_date
from news_engine.media_caption import photo_credit_caption
from news_engine.quality import publication_copy_reason
from news_engine.schedule import queue_item
from news_engine.store import Store
from news_engine.visual_gate import review, valid_review

AT = parse_date('2026-12-25T12:00:00+03:00')
URL = 'https://www.example.com/kar-kureme-calismasi'


@pytest.fixture
def card(tmp_path):
    with closing(Store(tmp_path / 'state.sqlite')) as store:
        store.upsert({'kind': 'news', 'category': 'news', 'source_id': 'ornek', 'source_name': 'Örnek Haber', 'url': URL,
                      'identity': URL, 'sources': [URL], 'title': 'Isparta’da kar küreme çalışması sürüyor',
                      'description': 'Ekipler gece boyunca köy yollarında kar küreme çalışması yaptı.',
                      'published_at': '2026-12-25T09:00:00+03:00'}, AT.isoformat())
        item = store.items()[0]
        queue_item(store, item, 'news', AT, AT)
        yield store, item


def seal(store, **changes):
    post = store.posts()[0]
    post.update(changes)
    post['visual_review'] = review(post, {})
    payload = {k: v for k, v in post.items() if k not in ('status', 'container_id', 'media_id')}
    with store.db:
        store.db.execute('UPDATE posts SET payload=? WHERE id=?', (json.dumps(payload, ensure_ascii=False), post['id']))
    return post


def test_the_publishers_refresh_keeps_the_credit_and_the_review(card):
    store, item = card
    caption = photo_credit_caption(store.posts()[0]['caption'], 'Örnek Haber')
    assert '\nFotoğraf: Örnek Haber' in caption
    seal(store, source_photo_keys={'0': 'a' * 24}, caption=caption)
    for _ in range(2):
        queue_item(store, item, 'news', AT, AT)
        fresh = store.posts()[0]
        assert fresh['caption'] == caption and valid_review(fresh)


def test_a_card_without_a_photograph_keeps_no_credit(card):
    store, item = card
    plain = store.posts()[0]['caption']
    seal(store, caption=photo_credit_caption(plain, 'Örnek Haber'))
    queue_item(store, item, 'news', AT, AT)
    assert store.posts()[0]['caption'] == plain


def test_a_changed_text_still_invalidates_the_review(card):
    store, item = card
    caption = photo_credit_caption(store.posts()[0]['caption'], 'Örnek Haber')
    seal(store, source_photo_keys={'0': 'a' * 24}, caption=caption)
    queue_item(store, {**item, 'description': 'Ekipler bugün bütün yolları ulaşıma açtı.'}, 'news', AT, AT)
    fresh = store.posts()[0]
    assert '\nFotoğraf: Örnek Haber' in fresh['caption'] and not valid_review(fresh)


def test_a_concert_or_theatre_card_with_a_credited_poster_can_be_published(tmp_path):
    """29 Dec 2026: "Fotoğraf: Biletinial" read as a changed event, so seven concert
    and theatre cards were held as `event_metadata_stale` and the job failed."""
    url = 'https://biletinial.com/tr-tr/muzik/ornek-konseri'
    with closing(Store(tmp_path / 'state.sqlite')) as store:
        store.upsert({'kind': 'event', 'category': 'concert', 'source_id': 'biletinial-isparta',
                      'source_name': 'Biletinial Isparta konserleri', 'url': url, 'identity': url, 'sources': [url],
                      'title': 'Örnek Konseri', 'description': 'Sanatçı sevilen şarkılarını seslendirecek.',
                      'start': '2027-01-17T21:00:00+03:00', 'end': '2027-01-17T23:00:00+03:00', 'time_known': True,
                      'location': 'Örnek Sahne · Isparta', 'organizer': 'Örnek Organizasyon', 'price': '1000.0',
                      'currency': 'TRY', 'price_basis': 'listed_session_price_subject_to_ticket_conditions',
                      'audience_kind': 'ticketed', 'participation': 'Yaş sınırı 18+.', 'status': 'scheduled'}, AT.isoformat())
        item = store.items()[0]
        queue_item(store, item, 'announcement', AT, AT)
        post, items = store.posts()[0], {item['id']: item}
        assert publication_copy_reason(post, items) is None
        credited = photo_credit_caption(post['caption'], 'Biletinial')
        assert '\nFotoğraf: Biletinial' in credited
        assert publication_copy_reason({**post, 'caption': credited}, items) is None
        # A real change in the event is still caught.
        for changed in ({'caption': credited.replace('1000 TL', '900 TL')},
                        {'caption': credited, 'slides': [{'title': post['title'], 'body': '18.01.2027 · 21:00'}]}):
            assert publication_copy_reason({**post, **changed}, items) == 'event_metadata_stale'
