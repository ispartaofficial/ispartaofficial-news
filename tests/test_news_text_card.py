"""13 Dec 2026: news without any usable picture waited until it expired.

On 11-12 Dec about ten publication checks a day ended in
`awaiting_content_visual`. After a three-hour picture wait a news story may now
go out as the existing branded text card: never a photograph, never a generated
scene, and a real photograph found later takes its place.
"""
from contextlib import closing
from datetime import timedelta
from unittest.mock import Mock

import pytest

from test_real_photo_first import AT, LOCAL, add, jpeg, page, store  # noqa: F401
from news_engine.pipeline import _export
from news_engine.schedule import queue_item
from news_engine.security import validate_state
from news_engine.store import Store
from news_engine.visual_gate import valid_review
from news_engine.visual_policy import TEXT_CARD, TEXT_CARD_WAIT, image_reason, summary, text_card, text_card_due

TITLE = 'Isparta’da kafeler caddesinde soğuk sessizlik'
OWN = 'https://paper.example/u/kafe.jpg'


def draft(store, row, at=AT):
    queue_item(store, row, 'news', at, at)
    return next(post for post in store.posts() if post.get('item_id') == row['id'])


@pytest.fixture
def research(monkeypatch):
    monkeypatch.setenv('SOURCE_PHOTOS_ENABLED', 'true')
    monkeypatch.setattr('news_engine.source_photos.validate_news_photo', lambda *args: None)
    fetcher = Mock()
    monkeypatch.setattr('news_engine.source_photos.Fetcher', lambda sources: fetcher)
    return fetcher


def current(store):
    return next(p for p in store.posts() if not p.get('publish_format'))


def test_text_card_waits_three_hours_and_covers_news_only():
    item = {'id': 'a' * 24, 'kind': 'news'}
    post = {'kind': 'news', 'item_id': item['id'], 'status': 'prepared', 'formats': ['feed', 'story'],
            'created_at': AT.isoformat()}
    assert TEXT_CARD_WAIT == timedelta(hours=3)
    assert not text_card_due(post, item, AT + timedelta(hours=2, minutes=59))
    assert text_card_due(post, item, AT + TEXT_CARD_WAIT)
    later = AT + timedelta(hours=4)
    for changed in ({'kind': 'announcement'}, {'publish_format': 'story'}, {'status': 'published'},
                    {'formats': ['story']}, {'item_id': 'b' * 24}, {'created_at': None}):
        assert not text_card_due({**post, **changed}, item, later)
    assert not text_card_due(post, {**item, 'kind': 'event'}, later)
    assert not text_card_due(post, None, later)


def test_only_a_marked_reviewed_text_card_skips_the_picture_wait():
    post = {'kind': 'news', 'status': 'prepared', 'visual_review': {'images': {}}}
    assert image_reason(post) == 'awaiting_content_visual'
    marked = {**post, 'visual_fallback': TEXT_CARD}
    assert text_card(marked) and image_reason(marked) is None
    # A generated or reviewed picture never hides behind the marker.
    assert image_reason({**marked, 'visual_review': {'images': {'0': 'b' * 64}}}) == 'awaiting_content_visual'
    assert image_reason({**marked, 'illustration_keys': {'0': 'a' * 24}}) == 'awaiting_content_visual'
    assert image_reason({**marked, 'kind': 'weekly'}) == 'awaiting_content_visual'
    assert image_reason({**marked, 'visual_fallback': 'any-card'}) == 'awaiting_content_visual'
    assert image_reason({**marked, 'visual_review': {}}) == 'awaiting_content_visual'


def test_research_marks_reviews_and_renders_the_text_card_after_the_wait(store, tmp_path, research):
    row = add(store, LOCAL, 'kafeler', TITLE)
    draft(store, row)
    research.get.return_value = (page(row), row['url'])  # The article shows no picture.
    _export(store, tmp_path / 'first', [LOCAL], AT)
    post = current(store)
    assert 'visual_fallback' not in post and image_reason(post) == 'awaiting_content_visual'

    at = AT + TEXT_CARD_WAIT
    assets = _export(store, tmp_path / 'second', [LOCAL], at)
    post = current(store)
    assert post['visual_fallback'] == TEXT_CARD and valid_review(post)
    assert post['visual_review']['images'] == {} and post['visual_review']['assets']
    assert not post.get('illustration_keys') and not post.get('source_photo_keys')
    assert image_reason(post) is None
    feed = assets[post['id']]['feed']
    assert feed and (tmp_path / 'second' / feed[0]).is_file()
    assert set(feed) <= set(post['visual_review']['assets'])
    # No generated-image disclosure: the card shows no picture at all.
    assert 'yapay zek' not in post['caption'].casefold()
    assert summary(store)['pending_covers']['text_card'] == 1

    # A publisher's refresh keeps the reviewed decision.
    queue_item(store, row, 'news', at, at + timedelta(minutes=5))
    post = current(store)
    assert post['visual_fallback'] == TEXT_CARD and valid_review(post) and image_reason(post) is None
    store.db.commit()
    validate_state(store.path)


def test_a_real_photograph_found_later_replaces_the_text_card(store, tmp_path, research):
    row = add(store, LOCAL, 'kafeler', TITLE)
    draft(store, row)
    research.get.return_value = (page(row), row['url'])
    _export(store, tmp_path / 'first', [LOCAL], AT + TEXT_CARD_WAIT)
    assert current(store)['visual_fallback'] == TEXT_CARD
    # After the six-hour "no picture" cooldown the article is read again; the
    # publisher has since added its own photograph.
    research.get.return_value = (page(row, f'<img src="{OWN}" alt="Kafe">'), row['url'])
    research.image.return_value = (jpeg(), OWN)
    _export(store, tmp_path / 'second', [LOCAL], AT + timedelta(hours=10))
    post = current(store)
    assert 'visual_fallback' not in post and post['source_photo_keys'].get('0')
    assert post['visual_review']['images'].get('0') and image_reason(post) is None


def test_a_picture_that_cannot_be_read_still_gets_three_hours_first(store, tmp_path, research):
    row = add(store, LOCAL, 'kafeler', TITLE)
    draft(store, row)
    research.get.return_value = (page(row, f'<img src="{OWN}" alt="Kafe">'), row['url'])
    research.image.side_effect = OSError('image host unreachable')
    _export(store, tmp_path / 'first', [LOCAL], AT + timedelta(hours=2))
    assert image_reason(current(store)) == 'awaiting_content_visual'
    _export(store, tmp_path / 'second', [LOCAL], AT + timedelta(hours=3, minutes=5))
    post = current(store)
    assert post['visual_fallback'] == TEXT_CARD and image_reason(post) is None


def test_text_card_layout_is_centred_and_never_has_a_picture_slot(tmp_path):
    from PIL import Image
    from news_engine.editorial_render import _compose, editorial_card
    body = 'Isparta genelinde etkili olan kar yağışı, birçok ilçede hayatı beyaza bürüdü.'
    plain, spare = _compose(TITLE, body, 'news', caption_note=True)
    card, text_spare = _compose(TITLE, body, 'news', caption_note=True, text_card=True)
    assert spare > 0 and text_spare > 0
    _, rest = _compose(TITLE, body, 'news', caption_note=True, text_card=True, offset=text_spare // 2)
    assert rest == text_spare - text_spare // 2
    target = tmp_path / 'card.jpg'
    editorial_card(TITLE, body, 'news', target, caption_note=True, text_card=True)
    with Image.open(target) as image:
        rgb = image.convert('RGB')
        # Directly under the header band the card is plain paper, not a photograph.
        band = {rgb.getpixel((x, 230)) for x in range(0, 1080, 40)}
        assert len(band) <= 2 and all(min(px) > 235 for px in band)
    # Without the marker, or with a picture, the existing layouts are unchanged.
    editorial_card(TITLE, body, 'news', tmp_path / 'plain.jpg', caption_note=True)
    with Image.open(tmp_path / 'plain.jpg') as image:
        assert image.size == (1080, 1350)


def test_state_check_refuses_an_unknown_fallback_marker(tmp_path):
    path = tmp_path / 'state.sqlite'
    with closing(Store(path)) as store:
        row = add(store, LOCAL, 'kafeler', TITLE)
        post = draft(store, row)
        import json
        with store.db:
            store.db.execute('UPDATE posts SET payload=? WHERE id=?',
                             (json.dumps({**post, 'visual_fallback': 'stock-photo'}), post['id']))
        with pytest.raises(ValueError, match='visual fallback'):
            validate_state(path)
