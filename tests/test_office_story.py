"""Owner-approved office stories (owner, 14 Dec 2026): weekly cinema "Bugün sinemada" frames."""
from datetime import datetime, timedelta
import hashlib
from io import BytesIO
import json
from pathlib import Path

from PIL import Image
import pytest
import requests

from news_engine import office_queue as oq
from news_engine.domain import TZ
from news_engine.instagram import Instagram
from news_engine.security import validate_public, validate_state
from news_engine.store import Store
from news_engine.weather import ACCOUNT
from news_engine.weather_data import SITE

SLOT = datetime(2026, 12, 18, 11, 0, tzinfo=TZ)  # Friday 11:00


def jpeg(size=(1080, 1920), color=(30, 40, 90), mode='RGB', fmt='JPEG'):
    out = BytesIO()
    Image.new(mode, size, color).save(out, fmt)
    return out.getvalue()


def write_story(queue, number, *, frames=2, scheduled='2026-12-18T11:00', size=(1080, 1920), data=None,
                caption=None, **changes):
    folder = Path(queue) / f'ofis-{number}'
    folder.mkdir(parents=True)
    names = [f'{i:02d}.jpg' for i in range(1, frames + 1)]
    pins = {}
    for index, name in enumerate(names):
        raw = data or jpeg(size, (index * 40 % 255, 40, 90))
        (folder / name).write_bytes(raw)
        pins[name] = hashlib.sha256(raw).hexdigest()
    if caption is not None:
        (folder / 'caption.txt').write_text(caption, encoding='utf-8')
    meta = {'version': oq.VERSION, 'office_content_id': number, 'kind': 'story',
            'scheduled_local': scheduled, 'timezone': 'Europe/Istanbul', 'slides': names, 'slide_sha256': pins,
            'credit': 'Kaynak: Cinema Pink İyaşPark haftalık programı', 'sources': ['https://www.instagram.com/cinemapink/'],
            'approval': {'by': 'Sahip', 'words': 'Cuma story evet', 'date': '2026-12-17'},
            'ai_generated': False, 'title': 'Bugün sinemada · 18 Aralık Cuma',
            'alt_text': {name: f'Film {i}: 13:30, 16:00, 19:15' for i, name in enumerate(names, 1)},
            'note': 'Seanslar değişebilir.'}
    for key, value in changes.items():
        if value is None:
            meta.pop(key, None)
        else:
            meta[key] = value
    (folder / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')
    return folder


class Response:
    def __init__(self, data=None, content=b'', content_type='application/json', status=200):
        self.status_code = status
        self.ok = 200 <= status < 300
        self.data, self.content = data, content or (json.dumps(data).encode() if data is not None else b'')
        self.headers = {'Content-Type': content_type}

    def json(self):
        return self.data


class Graph:
    """Pages and the Graph API, mocked at the HTTP session; the real adapter runs."""
    quota_used = 0

    def __init__(self, public, snapshot):
        self.public, self.snapshot = Path(public), snapshot
        self.writes, self.fail_publish_at, self.next_id, self.publishes = [], None, 100, 0

    def get(self, url, **kwargs):
        assert kwargs['allow_redirects'] is False
        if url == SITE + '/data.json':
            return Response({'office_queue': self.snapshot})
        return Response(content=(self.public / url.removeprefix(SITE + '/')).read_bytes(), content_type='image/jpeg')

    def request(self, method, url, headers=None, params=None, data=None, **kwargs):
        path = url.removeprefix('https://graph.instagram.com/v26.0/')
        if method == 'GET':
            if path == 'me':
                return Response({'user_id': ACCOUNT, 'username': 'ispartaofficial', 'account_type': 'BUSINESS'})
            if params.get('fields') == 'status_code':
                return Response({'status_code': 'FINISHED'})
            if path == f'{ACCOUNT}/content_publishing_limit':
                return Response({'data': [{'quota_usage': self.quota_used, 'config': {'quota_total': 50}}]})
            raise AssertionError(path)
        self.writes.append((path, dict(data)))
        if path.endswith('/media_publish'):
            self.publishes += 1
            if self.fail_publish_at == self.publishes:
                raise requests.Timeout()
        self.next_id += 1
        return Response({'id': str(self.next_id)})


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(oq, '_story_profile_enabled', lambda: True)
    monkeypatch.setattr(oq, '_profile_enabled', lambda: True)
    for key, value in {'INSTAGRAM_PUBLISH_ENABLED': 'true', 'META_TESTS_COMPLETED': 'true',
                       'INSTAGRAM_AUTH_MODE': 'instagram_login', 'INSTAGRAM_ACCESS_TOKEN': 'unit-test-only',
                       'INSTAGRAM_USER_ID': ACCOUNT, 'META_GRAPH_VERSION': 'v26.0'}.items():
        monkeypatch.setenv(key, value)
    store = Store(tmp_path / 'state.sqlite')
    yield store, tmp_path / 'queue'
    store.close()


def deploy(store, queue, at, tmp_path):
    public = tmp_path / 'dist'
    snapshot = oq.export(store, public, at, queue)
    graph = Graph(public, snapshot)
    return Instagram(session=graph), graph


def run(store, queue, at, tmp_path):
    api, graph = deploy(store, queue, at, tmp_path)
    return oq.publish_story(store, at, SITE, api, lambda: None, queue=queue), graph


def made(graph):
    return [w for w in graph.writes if w[0] == f'{ACCOUNT}/media']


def test_story_frames_go_out_in_order_through_the_story_adapter(env, tmp_path):
    store, queue = env
    write_story(queue, 31, frames=3)
    result, graph = run(store, queue, SLOT + timedelta(minutes=20), tmp_path)
    assert result == {'status': 'published', 'id': 'ofis-31', 'kind': 'story', 'media_ids': ['102', '104', '106']}
    entry, = oq.load_queue(queue)
    assert [c[1] for c in made(graph)] == [{'image_url': SITE + '/' + p, 'media_type': 'STORIES'} for p in oq.asset_paths(entry)]
    assert all('caption' not in c[1] and 'is_ai_generated' not in c[1] for c in made(graph))
    assert oq.asset_paths(entry)[0].endswith('/story-1.jpg')
    row, = oq.story_rows(store)
    assert row['status'] == 'published' and row['container_ids'] == ['101', '103', '105'] and row['day'] == '2026-12-18'
    assert oq.rows(store) == []  # Office posts are untouched.


def test_story_export_is_byte_for_byte_and_shows_published_ids(env, tmp_path):
    store, queue = env
    folder = write_story(queue, 31, frames=2)
    snapshot = oq.export(store, tmp_path / 'dist', SLOT, queue)
    item, = snapshot['entries']
    assert item['kind'] == 'story' and item['status'] == 'planned' and item['window'] == 'due' and 'caption' not in item
    for path, name in zip(item['assets'], ('01.jpg', '02.jpg')):
        assert (tmp_path / 'dist' / path).read_bytes() == (folder / name).read_bytes()
    validate_public(tmp_path / 'dist')
    run(store, queue, SLOT, tmp_path)
    item, = oq.export(store, tmp_path / 'dist2', SLOT + timedelta(minutes=30), queue)['entries']
    assert item['status'] == 'published' and item['media_ids'] == ['102', '104'] and 'assets' not in item


@pytest.mark.parametrize('change, reason', [
    ({'approval': None}, 'approval_missing'),
    ({'approval': {'by': 'Sahip', 'words': '', 'date': '2026-12-17'}}, 'approval_missing'),
    ({'approval': {'by': 'Genel Müdür', 'words': 'Onaylandı', 'date': '2026-12-17'}}, 'approval_missing'),
    ({'approval': {'by': 'Sahip', 'words': 'Evet', 'date': '2026-12-19'}}, 'approval_missing'),
    ({'credit': None}, 'meta_incomplete'),
    ({'sources': []}, 'meta_incomplete'),
    ({'caption_sha256': '0' * 64}, 'kind_mismatch'),
    ({'alt_text': {'09.jpg': 'yok'}}, 'meta_incomplete'),
    ({'alt_text': ['liste değil']}, 'meta_incomplete'),
    ({'unexpected': 1}, 'meta_incomplete'),
    ({'slide_sha256': {'01.jpg': '0' * 64, '02.jpg': '0' * 64}}, 'file_mismatch'),
    ({'note': 'Bilgi için 0532 123 45 67'}, 'private_phone_number'),
    ({'alt_text': {'01.jpg': 'Erişim: password=unit-test-value'}}, 'credential_like_text'),
    ({'title': 'Konforlu, prestijli ve lüks seçenekler sizi bekliyor'}, 'promotional_copy_requires_review'),
    ({'note': 'satır\r\nsonu'}, 'meta_text_invalid'),
    ({'note': 'a' * 1001}, 'meta_text_invalid'),
])
def test_story_meta_rejections_are_never_published(env, tmp_path, change, reason):
    store, queue = env
    write_story(queue, 31, **change)
    assert oq.load_queue(queue)[0]['reason'] == reason
    result, graph = run(store, queue, SLOT, tmp_path)
    assert result == {'status': 'empty', 'rejected': {'ofis-31': reason}}
    assert graph.writes == [] and oq.story_rows(store) == []
    item, = graph.snapshot['entries']
    assert item['status'] == 'rejected' and item['reason'] == reason and 'assets' not in item


@pytest.mark.parametrize('kwargs, reason', [
    ({'size': (1080, 1350)}, 'slide_size_invalid'),
    ({'size': (1080, 1080)}, 'slide_size_invalid'),
    ({'size': (720, 1280)}, 'slide_size_invalid'),
    ({'data': jpeg(mode='L', color=128)}, 'slide_not_jpeg'),
    ({'data': jpeg(fmt='PNG')}, 'slide_not_jpeg'),
    ({'frames': 7}, 'too_many_slides'),
    ({'caption': 'Story açıklaması'}, 'kind_mismatch'),
])
def test_frame_size_format_and_count_are_enforced(env, tmp_path, kwargs, reason):
    store, queue = env
    write_story(queue, 31, **kwargs)
    result, graph = run(store, queue, SLOT, tmp_path)
    assert result['rejected'] == {'ofis-31': reason} and graph.writes == []


@pytest.mark.parametrize('frames', [1, 6])
def test_frame_count_bounds(env, tmp_path, frames):
    store, queue = env
    write_story(queue, 31, frames=frames)
    result, graph = run(store, queue, SLOT, tmp_path)
    assert result['status'] == 'published' and len(result['media_ids']) == frames


@pytest.mark.parametrize('scheduled', ['2026-12-18T08:59', '2026-12-18T14:00', '2026-12-18T23:15', '2026-12-18T06:00'])
def test_a_story_slot_must_be_between_nine_and_two(env, scheduled):
    _, queue = env
    write_story(queue, 31, scheduled=scheduled)
    assert oq.load_queue(queue)[0]['reason'] == 'schedule_invalid'


def test_never_before_its_planned_time(env, tmp_path):
    store, queue = env
    write_story(queue, 31)
    result, graph = run(store, queue, SLOT - timedelta(minutes=1), tmp_path)
    assert result == {'status': 'not_due'} and graph.writes == [] and oq.story_rows(store) == []
    assert graph.snapshot['entries'][0]['window'] == 'not_due'


def test_a_missed_story_catches_up_until_two_then_expires(env, tmp_path):
    store, queue = env
    write_story(queue, 31)
    result, _ = run(store, queue, SLOT.replace(hour=13, minute=50), tmp_path)
    assert result['status'] == 'published'
    store.db.execute('DELETE FROM office_stories')
    for at in (SLOT.replace(hour=14, minute=0), SLOT.replace(hour=20, minute=20), SLOT.replace(hour=23, minute=30),
               SLOT.replace(day=19, hour=8, minute=0), SLOT.replace(day=19, hour=11, minute=20)):
        result, graph = run(store, queue, at, tmp_path)
        assert result == {'status': 'expired', 'expired': ['ofis-31']} and graph.writes == []
        item, = graph.snapshot['entries']
        assert item['status'] == 'expired' and 'assets' not in item


def test_window_reason_never_allows_the_night():
    slot = SLOT
    assert oq.story_window_reason(slot, slot) is None
    assert oq.story_window_reason(slot, slot - timedelta(hours=3)) == 'not_due'
    assert oq.story_window_reason(slot, slot.replace(hour=23, minute=30)) == 'expired'
    assert oq.story_window_reason(slot, slot.replace(day=19, hour=2)) == 'expired'
    # Defensive: even a slot outside the validated range never runs at night.
    early = slot.replace(hour=7)
    assert oq.story_window_reason(early, early.replace(hour=8, minute=30)) == 'night_pause'


def test_at_most_one_office_story_a_day_independent_of_posts(env, tmp_path):
    store, queue = env
    write_story(queue, 31)
    write_story(queue, 32, scheduled='2026-12-18T12:00')
    assert run(store, queue, SLOT.replace(hour=12, minute=20), tmp_path)[0]['id'] == 'ofis-31'
    result, graph = run(store, queue, SLOT.replace(hour=12, minute=50), tmp_path)
    assert result == {'status': 'daily_limit'} and graph.writes == []
    # An office post already out today does not take the story's place.
    store.db.execute("INSERT INTO office_posts(id,day,status,claimed_at,media_id) VALUES('ofis-40','2026-12-22','published',"
                     "'2026-12-22T11:20:00+03:00','900')")
    store.db.commit()
    write_story(queue, 33, scheduled='2026-12-22T11:00', approval={'by': 'Sahip', 'words': 'Salı evet', 'date': '2026-12-17'})
    result, _ = run(store, queue, datetime(2026, 12, 22, 11, 20, tzinfo=TZ), tmp_path)
    assert result['status'] == 'published' and result['id'] == 'ofis-33'


def test_a_story_does_not_take_the_office_post_slot(env, tmp_path):
    store, queue = env
    write_story(queue, 31)
    run(store, queue, SLOT, tmp_path)
    assert oq.publish(store, SLOT, SITE, deploy(store, queue, SLOT, tmp_path)[0], lambda: None, queue=queue) == {'status': 'empty'}


def test_never_published_twice(env, tmp_path):
    store, queue = env
    write_story(queue, 31)
    assert run(store, queue, SLOT, tmp_path)[0]['status'] == 'published'
    for at in (SLOT + timedelta(minutes=30), SLOT + timedelta(days=4)):
        result, graph = run(store, queue, at, tmp_path)
        assert result['status'] in ('daily_limit', 'empty') and graph.writes == []
    assert len(oq.story_rows(store)) == 1


def test_an_uncertain_frame_is_never_resent_and_stops_the_office_queue(env, tmp_path):
    store, queue = env
    write_story(queue, 31, frames=3)
    api, graph = deploy(store, queue, SLOT, tmp_path)
    graph.fail_publish_at = 2
    assert oq.publish_story(store, SLOT, SITE, api, lambda: None, queue=queue) == {
        'status': 'uncertain', 'id': 'ofis-31', 'confirmed_frames': 1}
    row, = oq.story_rows(store)
    assert row['status'] == 'uncertain' and row['media_ids'] == ['102'] and row['container_ids'] == ['101', '103']
    write_story(queue, 32, scheduled='2026-12-22T11:00')
    result, graph = run(store, queue, datetime(2026, 12, 22, 11, 20, tzinfo=TZ), tmp_path)
    assert result == {'status': 'awaiting_resolution'} and graph.writes == []
    # The office posts wait for the same resolution.
    api, graph = deploy(store, queue, SLOT, tmp_path)
    assert oq.publish(store, SLOT, SITE, api, lambda: None, queue=queue)['status'] == 'awaiting_resolution'


def test_claim_is_checkpointed_before_the_first_meta_write(env, tmp_path):
    store, queue = env
    write_story(queue, 31)
    api, graph = deploy(store, queue, SLOT, tmp_path)
    seen = []
    oq.publish_story(store, SLOT, SITE, api,
                     lambda: seen.append((len(graph.writes), [r['status'] for r in oq.story_rows(store)])), queue=queue)
    assert seen[0] == (0, ['publishing'])


def test_media_not_yet_deployed_makes_no_claim(env, tmp_path):
    store, queue = env
    write_story(queue, 31)
    api, graph = deploy(store, queue, SLOT, tmp_path)
    item = graph.snapshot['entries'][0]
    graph.snapshot = {'entries': [dict(item, sha256={p: '0' * 64 for p in item['assets']})]}
    assert oq.publish_story(store, SLOT, SITE, api, lambda: None, queue=queue)['status'] == 'media_not_deployed'
    graph.snapshot = {'entries': [dict(item, kind='single')]}
    assert oq.publish_story(store, SLOT, SITE, api, lambda: None, queue=queue)['status'] == 'media_not_deployed'
    assert graph.writes == [] and oq.story_rows(store) == []


@pytest.mark.parametrize('table', ['weather_stories', 'pharmacy_stories'])
def test_waits_while_another_story_is_publishing_or_just_went_out(env, tmp_path, table):
    store, queue = env
    write_story(queue, 31)
    at = SLOT.replace(minute=20)
    columns = ('day,forecast,status,checked_at,last_result,published_at' if table == 'weather_stories'
               else 'day,bulletin,status,checked_at,last_result,published_at')
    store.db.execute(f"INSERT INTO {table}({columns}) VALUES('2026-12-18',NULL,'publishing',?,'awaiting_resolution',?)",
                     (at.isoformat(), (at - timedelta(minutes=1)).isoformat()))
    store.db.commit()
    result, graph = run(store, queue, at, tmp_path)
    assert result == {'status': 'story_spacing'} and graph.writes == []
    store.db.execute(f"UPDATE {table} SET status='published'")
    store.db.commit()
    assert run(store, queue, at, tmp_path)[0] == {'status': 'story_spacing'}
    result, _ = run(store, queue, at + oq.STORY_GAP, tmp_path)
    assert result['status'] == 'published'


def test_the_weather_story_of_the_morning_never_meets_an_office_story():
    # Weather publishes only in the 08:00 hour, pharmacy at 17:00; an office
    # story is planned 09:00-13:59 and expires at 14:00.
    assert oq.DAY_START.hour > 8 and oq.STORY_LAST.hour < 17


def test_disabled_without_profile_checkpoint_or_publish_variables(env, tmp_path, monkeypatch):
    store, queue = env
    write_story(queue, 31)
    api, graph = deploy(store, queue, SLOT, tmp_path)
    assert oq.publish_story(store, SLOT, SITE, api, None, queue=queue)['status'] == 'disabled'
    monkeypatch.setenv('INSTAGRAM_PUBLISH_ENABLED', 'false')
    assert oq.publish_story(store, SLOT, SITE, Instagram(session=graph), lambda: None, queue=queue)['status'] == 'disabled'
    monkeypatch.setenv('INSTAGRAM_PUBLISH_ENABLED', 'true')
    monkeypatch.setenv('META_TESTS_COMPLETED', 'false')
    assert oq.publish_story(store, SLOT, SITE, Instagram(session=graph), lambda: None, queue=queue)['status'] == 'disabled'
    monkeypatch.setattr(oq, '_story_profile_enabled', lambda: False)
    assert oq.publish_story(store, SLOT, SITE, api, lambda: None, queue=queue)['status'] == 'disabled'
    assert graph.writes == []


def test_story_profile_needs_both_runtime_switches(monkeypatch, tmp_path):
    settings = json.loads((oq.ROOT / 'config/runtime.json').read_text(encoding='utf-8'))
    assert settings['office_story_enabled'] is True and settings['office_queue_enabled'] is True
    assert oq._story_profile_enabled() is True
    monkeypatch.setattr(oq, 'ROOT', tmp_path)
    (tmp_path / 'config').mkdir()
    for change in ({'office_story_enabled': False}, {'office_queue_enabled': False}, {'office_story_enabled': None}):
        value = dict(settings, **change)
        (tmp_path / 'config/runtime.json').write_text(json.dumps(value), encoding='utf-8')
        assert oq._story_profile_enabled() is False


def test_state_validation_accepts_the_record_and_rejects_a_bad_one(env, tmp_path):
    store, queue = env
    write_story(queue, 31, frames=2)
    run(store, queue, SLOT, tmp_path)
    store.db.commit()
    validate_state(store.path)
    for bad in ("container_ids='[\"x\"]'", "media_ids='[\"1\",\"2\",\"3\"]'", "claimed_at='2026-12-18T11:00'",
                "status='done'"):
        backup = store.rows('SELECT * FROM office_stories')[0]
        with store.db:
            store.db.execute(f'UPDATE office_stories SET {bad}')
        with pytest.raises(ValueError):
            validate_state(store.path)
        with store.db:
            store.db.execute('UPDATE office_stories SET status=?,claimed_at=?,container_ids=?,media_ids=?',
                             (backup['status'], backup['claimed_at'], backup['container_ids'], backup['media_ids']))
        validate_state(store.path)


def test_state_validation_needs_only_the_standard_library():
    import subprocess, sys
    code = ("import sys; sys.modules['requests'] = None; sys.modules['PIL'] = None; sys.modules['bs4'] = None; "
            "import news_engine.security, news_engine.office_queue; "
            "news_engine.office_queue.validate_story_row(('ofis-31','2026-12-18','published','2026-12-18T11:20:00+03:00','[\"1\"]','[\"2\"]'))")
    subprocess.run([sys.executable, '-c', code], check=True, cwd=oq.ROOT)


def test_a_story_waits_until_every_frame_fits_metas_quota(env, tmp_path, monkeypatch):
    store, queue = env
    write_story(queue, 31, frames=3)
    monkeypatch.setattr(Graph, 'quota_used', 46)  # Two of the four left are reserved.
    result, graph = run(store, queue, SLOT + timedelta(minutes=20), tmp_path)
    assert result['status'] == 'quota_full' and graph.writes == [] and oq.story_rows(store) == []
    monkeypatch.setattr(Graph, 'quota_used', 45)
    assert run(store, queue, SLOT + timedelta(minutes=22), tmp_path)[0]['status'] == 'published'
