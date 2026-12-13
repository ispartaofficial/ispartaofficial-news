"""13 Dec 2026: queue hygiene and one safe manifest retry.

519 held cards (`blocked_source`) never expired because `publication_reason`
returns the source hold before it reaches any deadline; on 12 Dec a publish
job read the previous Pages panel a minute after deploy and failed with
`media_missing`.
"""
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
import requests

from isparta import runtime
from news_engine.domain import parse_date
from news_engine.operations import alarming
from news_engine.schedule import prepare, queue_item
from news_engine.timeliness import deadline_reason

AT = parse_date('2026-12-13T12:00:00+03:00')
NEWS = {'kind': 'news', 'category': 'news', 'source_id': 'isparta-belediye', 'source_name': 'Isparta Belediyesi',
        'title': 'Isparta’da yeni otopark hizmete açıldı',
        'description': 'Belediye, şehir merkezinde 173 araçlık yeni otoparkı hizmete açtı ve ücretsiz olacağını söyledi.',
        'url': 'https://www.isparta.bel.tr/otopark', 'sources': ['https://www.isparta.bel.tr/otopark']}


def event(**changes):
    return {'kind': 'event', 'start': (AT - timedelta(hours=5)).isoformat(),
            'end': (AT - timedelta(hours=3)).isoformat(), 'time_known': True, **changes}


@pytest.mark.parametrize('item,reason', [
    ({**NEWS, 'published_at': (AT - timedelta(hours=49)).isoformat(), 'verification_holds': ['not_reobserved_current_run']}, 'expired_news'),
    ({**NEWS, 'published_at': (AT - timedelta(hours=47)).isoformat(), 'verification_holds': ['not_reobserved_current_run']}, None),
    ({**NEWS, 'published_at': (AT - timedelta(hours=2)).isoformat(), 'valid_until': (AT - timedelta(minutes=1)).isoformat()}, 'expired_service_notice'),
    ({**NEWS, 'title': '12 Aralık’ta sirenler çalacak', 'published_at': '2026-12-11T18:00:00+03:00'}, 'expired_dated_news'),
    ({**NEWS, 'published_at': None}, None),
    (event(verification_holds=['not_reobserved_current_run']), 'expired_event'),
    (event(time_known=False, end=(AT - timedelta(days=1)).isoformat(), start=(AT - timedelta(days=1, hours=2)).isoformat()), 'expired_event'),
    (event(time_known=False, end=AT.isoformat(), start=(AT - timedelta(hours=2)).isoformat()), None),
    (event(end=(AT + timedelta(hours=1)).isoformat()), None),
    (event(time_known='yes'), None),
    (event(end=None), None),
])
def test_only_hard_deadlines_expire_a_card(item, reason):
    assert deadline_reason(item, AT) == reason


def test_held_cards_past_their_deadline_expire_and_the_rest_wait(store):
    old = {**NEWS, 'published_at': (AT - timedelta(hours=50)).isoformat()}
    fresh = {**NEWS, 'title': 'Isparta’da kafeler caddesinde sessizlik', 'url': 'https://www.isparta.bel.tr/kafe',
             'sources': ['https://www.isparta.bel.tr/kafe'], 'published_at': (AT - timedelta(hours=3)).isoformat()}
    keys = {}
    for name, value in (('old', old), ('fresh', fresh)):
        made = AT - timedelta(hours=60 if name == 'old' else 3)
        keys[name], _ = store.upsert(value, made.isoformat())
        queue_item(store, {**value, 'id': keys[name], 'revision': 1}, 'news', made, made)
    # Neither story was seen again: both carry the source hold.
    with store.db:
        for key in keys.values():
            payload = json.loads(store.rows('SELECT payload FROM items WHERE id=?', (key,))[0]['payload'])
            payload['verification_holds'] = ['not_reobserved_current_run']
            store.db.execute('UPDATE items SET payload=? WHERE id=?', (json.dumps(payload, ensure_ascii=False), key))
            store.db.execute("UPDATE posts SET status='blocked_source' WHERE item_id=?", (key,))
    published = next(p for p in store.posts() if p['item_id'] == keys['old'])
    prepare(store, AT)
    status = {}
    for post in store.posts():
        status.setdefault(post['item_id'], set()).add(post['status'])
    assert status[keys['old']] == {'expired'}
    assert status[keys['fresh']] == {'blocked_source'}
    # A card that already went out is never touched.
    with store.db:
        store.db.execute("UPDATE posts SET status='published' WHERE id=?", (published['id'],))
    prepare(store, AT + timedelta(days=3))
    assert next(p for p in store.posts() if p['id'] == published['id'])['status'] == 'published'


# --- manifest refetch before any claim ---------------------------------------------

def response(generated, status=200):
    body = json.dumps({'generated_at': generated.isoformat(), 'posts': []}).encode()
    return SimpleNamespace(status_code=status, content=body, json=lambda: json.loads(body))


def research_run(store, at):
    store.db.execute('INSERT INTO runs(started_at,finished_at,errors) VALUES (?,?,?)',
                     (at.isoformat(), (at + timedelta(minutes=10)).isoformat(), '[]'))
    store.db.commit()


def test_a_stale_or_unreachable_panel_is_read_again_before_any_claim(store):
    research_run(store, AT)
    slept, answers = [], [requests.ConnectionError(), response(AT - timedelta(minutes=30)), response(AT)]

    def get(url, **kwargs):
        assert url == runtime.SITE + '/data.json' and kwargs['allow_redirects'] is False
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    manifest = runtime.deployed_manifest(store, get=get, sleep=slept.append)
    assert manifest['generated_at'] == AT.isoformat() and slept == [30, 60] and not answers


def test_a_panel_still_stale_after_the_retries_is_a_wait(store):
    research_run(store, AT)
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        return response(AT - timedelta(minutes=30))
    assert runtime.deployed_manifest(store, get=get, sleep=lambda s: None) is None
    assert len(calls) == 1 + len(runtime.MANIFEST_PAUSES) == 3
    # Recorded as a wait: it alarms only once it has lasted two hours.
    from news_engine.operations import record_check
    first = record_check(store, {'status': 'media_not_deployed'}, AT, 'automatic')
    assert not alarming(store, first, AT)
    later = record_check(store, {'status': 'media_not_deployed'}, AT + timedelta(hours=2), 'automatic')
    assert alarming(store, later, AT + timedelta(hours=2))


def test_a_current_panel_is_used_at_once(store):
    research_run(store, AT - timedelta(hours=1))
    slept = []
    manifest = runtime.deployed_manifest(store, get=lambda url, **kw: response(AT), sleep=slept.append)
    assert manifest and slept == []


def test_the_publish_job_waits_instead_of_claiming_on_a_stale_panel(tmp_path, monkeypatch):
    (tmp_path / 'config').mkdir()
    (tmp_path / 'config/runtime.json').write_text(json.dumps(
        {'publishing_enabled': True, 'meta_connected': True, 'instagram_auth_mode': 'instagram_login'}))
    monkeypatch.setattr(runtime, 'ROOT', tmp_path)
    monkeypatch.setenv('GITHUB_REPOSITORY', runtime.REPOSITORY)
    monkeypatch.setenv('GITHUB_REF', 'refs/heads/main')

    class Api:
        auth_mode = 'instagram_login'
        enabled = staticmethod(lambda: True)
        identity_problem = staticmethod(lambda name: None)

        def __getattr__(self, name):
            raise AssertionError('No Meta request on a stale panel')
    monkeypatch.setattr('news_engine.instagram.Instagram', Api)
    from news_engine.store import Store
    store = Store(tmp_path / 'state.sqlite')
    research_run(store, AT)
    store.close()
    monkeypatch.setattr(runtime, 'deployed_manifest', lambda store: None)
    settle = []
    monkeypatch.setattr('news_engine.instagram.settle_expired', lambda *a: settle.append(a))
    assert runtime.publish(tmp_path / 'state.sqlite', tmp_path / 'public') == {'status': 'media_not_deployed'}
    assert settle == []
