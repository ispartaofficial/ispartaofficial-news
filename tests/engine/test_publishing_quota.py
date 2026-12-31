"""26 Dec 2026: Meta's 24-hour publication limit cost three Isparta cards.

The 50th publication in 24 hours was the last one accepted. Its story and the
next two articles were claimed, refused with HTTP 400 and never sent again.
"""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from news_engine import instagram
from news_engine.domain import digest
from news_engine.instagram import Instagram, MetaAPIError, publish_one
from news_engine.operations import failed, safe_result, summary
from news_engine.schedule import prepare
from news_engine.security import validate_state

SITE = 'https://example.org/'


def api(left=50, refuse=None, at='publish'):
    value = Mock()
    value.enabled.return_value = True
    value.account = '1234'
    value.session.head.return_value = SimpleNamespace(status_code=200, headers={'Content-Type': 'image/jpeg'})
    value.container.return_value = '1850'
    value.quota_left.return_value = left
    value.call.return_value = {'id': '77'}
    if refuse:
        (value.call if at == 'publish' else value.container).side_effect = refuse
    return value


@pytest.fixture
def ready(store, event, at):
    store.upsert(event, at.isoformat())
    prepare(store, at)
    return {p['id']: {'feed': [f"media/{p['id']}/feed-1.jpg"], 'story': [f"media/{p['id']}/story-1.jpg"]} for p in store.posts()}


def open_claims(store):
    return [p for p in store.posts() if p['status'] in ('publishing', 'uncertain', 'published')]


@pytest.mark.parametrize('left', [0, 1, 2, 3])
def test_a_full_quota_claims_nothing_and_the_card_waits(store, at, ready, left):
    meta = api(left)
    assert publish_one(store, at, SITE, ready, adapter=meta) == {'status': 'quota_full'}
    meta.container.assert_not_called()
    meta.call.assert_not_called()
    assert open_claims(store) == []
    # The next run with room publishes the same card.
    assert publish_one(store, at, SITE, ready, adapter=api(4))['status'] == 'published'


def test_news_leaves_room_for_the_weather_and_pharmacy_stories(store, at, ready):
    """30 Dec 2026: the 50th publication was news and the 17:00 pharmacy story was lost."""
    room = {'left': 5}
    meta = api()
    meta.quota_left.side_effect = lambda: room['left']

    def publish(*args, **kwargs):
        room['left'] -= 1
        return {'id': str(70 + room['left'])}
    meta.call.side_effect = publish
    feed = publish_one(store, at, SITE, ready, adapter=meta)
    story = publish_one(store, at, SITE, ready, story=True, adapter=meta, paired_story=True,
                        target_id=digest(feed['post_id'] + ':story:0'))
    assert (feed['status'], story['status']) == ('published', 'published') and room['left'] == 3
    # One more story would fit, a pair would not; the last two are never offered.
    assert not instagram.quota_blocks(meta) and instagram.quota_blocks(meta, 2)
    room['left'] = instagram.SERVICE_STORY_RESERVE
    assert instagram.quota_blocks(meta)


@pytest.mark.parametrize('module', ['weather', 'pharmacy'])
def test_the_service_stories_may_use_the_reserved_room(module):
    source = (Path(instagram.__file__).parent / f'{module}.py').read_text(encoding='utf-8')
    assert 'quota_blocks' not in source


@pytest.mark.parametrize('left', [4, None])
def test_room_or_an_unreadable_quota_does_not_stop_publication(store, at, ready, left):
    assert publish_one(store, at, SITE, ready, adapter=api(left))['status'] == 'published'


@pytest.mark.parametrize('stage', ['container', 'publish'])
def test_the_named_daily_limit_returns_the_card_to_the_queue(store, at, ready, stage):
    saves = []
    meta = api(None, MetaAPIError(400, 9, 2207042, False), stage)
    result = publish_one(store, at, SITE, ready, adapter=meta, checkpoint=lambda: saves.append(len(open_claims(store))))
    assert result == {'status': 'quota_full'}
    assert open_claims(store) == [] and saves[-1] == 0
    post = next(p for p in store.posts() if p['status'] == 'prepared')
    assert not post.get('published_at') and not post.get('container_id') and 'delivery_error' not in post
    assert summary(store, at)['unresolved']['instagram'] == 0
    validate_state(store.path)
    assert publish_one(store, at, SITE, ready, adapter=api())['status'] == 'published'


@pytest.mark.parametrize('error', [MetaAPIError(400), MetaAPIError(400, 9, 2207050), MetaAPIError(400, 4, 2207042),
                                   MetaAPIError(500, 1, None, True)])
def test_every_other_refusal_still_closes_the_claim(store, at, ready, error):
    assert publish_one(store, at, SITE, ready, adapter=api(None, error))['status'] == 'uncertain'
    assert [p['status'] for p in open_claims(store)] == ['uncertain']


def test_the_run_stops_at_the_first_article_that_does_not_fit(monkeypatch, store, at):
    asked = []
    monkeypatch.setattr(instagram, 'immediate_parents', lambda s, now, skip=(): [p for p in ({'id': 'a'}, {'id': 'b'}) if p['id'] not in skip])
    monkeypatch.setattr(instagram, 'publish_one', lambda *a, **k: asked.append(k['target_id']) or {'status': 'quota_full'})
    assert instagram.publish_immediate(store, at, SITE, {}, adapter=api()) == {'status': 'quota_full', 'published': 0}
    assert asked == ['a']


def test_the_wait_is_shown_on_the_panel_and_is_no_failure():
    result = safe_result({'status': 'quota_full', 'immediate': 'quota_full'})
    assert result == {'status': 'quota_full', 'immediate': 'quota_full'} and not failed(result)


@pytest.mark.parametrize('body,left', [
    ({'data': [{'quota_usage': 50, 'config': {'quota_total': 50, 'quota_duration': 86400}}]}, 0),
    ({'data': [{'quota_usage': 12, 'config': {'quota_total': 50}}]}, 38),
    ({'data': [{'quota_usage': 51, 'config': {'quota_total': 50}}]}, 0),
    ({'data': [{'quota_usage': 12}]}, None), ({'data': []}, None), ({}, None),
    ({'data': [{'quota_usage': '12', 'config': {'quota_total': 50}}]}, None)])
def test_the_quota_is_one_read_only_request(body, left):
    session = Mock()
    session.request.return_value = SimpleNamespace(ok=True, status_code=200, json=lambda: body)
    client = Instagram(session)
    client.account = '1234'
    assert client.quota_left() == left
    assert [c.args[0] for c in session.request.call_args_list] == ['GET']
    assert session.request.call_args.args[1].endswith('/1234/content_publishing_limit')


def test_a_failed_quota_read_is_unknown():
    session = Mock()
    session.request.return_value = SimpleNamespace(ok=False, status_code=400, json=lambda: json.loads('{}'))
    assert Instagram(session).quota_left() is None
