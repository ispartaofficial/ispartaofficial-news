"""23 Dec 2026: the pictureless text-card fallback (PR #81) is withdrawn.

The owner does not want news without a picture to go out. A news card without
a usable picture waits again and expires unseen, as before 13 Dec. Posts stored
while the fallback was live may still carry its marker; the state check keeps
accepting that exact marker, but nothing reads it any more.
"""
import json
from contextlib import closing
from datetime import timedelta
from unittest.mock import Mock

import pytest

from test_real_photo_first import AT, LOCAL, add, page, store  # noqa: F401
from news_engine.pipeline import _export
from news_engine.schedule import queue_item
from news_engine.security import validate_state
from news_engine.store import Store
from news_engine.visual_policy import image_reason, summary

TITLE = 'Isparta’da kafeler caddesinde soğuk sessizlik'
LEGACY = 'news-text-card-v1'


def draft(store, row, at=AT):
    queue_item(store, row, 'news', at, at)
    return next(post for post in store.posts() if post.get('item_id') == row['id'])


def current(store):
    return next(p for p in store.posts() if not p.get('publish_format'))


@pytest.fixture
def research(monkeypatch):
    monkeypatch.setenv('SOURCE_PHOTOS_ENABLED', 'true')
    monkeypatch.setattr('news_engine.source_photos.validate_news_photo', lambda *args: None)
    fetcher = Mock()
    monkeypatch.setattr('news_engine.source_photos.Fetcher', lambda sources: fetcher)
    return fetcher


def test_a_legacy_marker_no_longer_skips_the_picture_wait():
    post = {'kind': 'news', 'status': 'prepared', 'visual_review': {'images': {}}, 'visual_fallback': LEGACY}
    assert image_reason(post) == 'awaiting_content_visual'


def test_pictureless_news_keeps_waiting_after_three_hours(store, tmp_path, research):
    row = add(store, LOCAL, 'kafeler', TITLE)
    draft(store, row)
    research.get.return_value = (page(row), row['url'])  # The article shows no picture.
    for hours in (0, 3, 6):
        _export(store, tmp_path / f'run{hours}', [LOCAL], AT + timedelta(hours=hours))
        post = current(store)
        assert 'visual_fallback' not in post
        assert image_reason(post) == 'awaiting_content_visual'
    policy = summary(store)
    assert policy['content_image_required'] is True
    assert 'text_card' not in policy['pending_covers']


def test_a_refresh_drops_a_legacy_marker(store):
    row = add(store, LOCAL, 'kafeler', TITLE)
    post = draft(store, row)
    with store.db:
        store.db.execute('UPDATE posts SET payload=? WHERE id=?',
                         (json.dumps({**post, 'visual_fallback': LEGACY}, ensure_ascii=False), post['id']))
    queue_item(store, row, 'news', AT, AT + timedelta(minutes=5))
    post = current(store)
    assert 'visual_fallback' not in post and image_reason(post) == 'awaiting_content_visual'


@pytest.mark.parametrize('marker,valid', [(LEGACY, True), ('stock-photo', False)])
def test_state_check_accepts_only_the_legacy_marker(tmp_path, marker, valid):
    path = tmp_path / 'state.sqlite'
    with closing(Store(path)) as store:
        row = add(store, LOCAL, 'kafeler', TITLE)
        post = draft(store, row)
        with store.db:
            store.db.execute('UPDATE posts SET payload=? WHERE id=?',
                             (json.dumps({**post, 'visual_fallback': marker}, ensure_ascii=False), post['id']))
    if valid:
        validate_state(path)
    else:
        with pytest.raises(ValueError, match='visual fallback'):
            validate_state(path)
