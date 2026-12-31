"""Owner-approved office posts through the official Graph API path (owner, 8 Dec 2026)."""
from datetime import datetime, timedelta
import hashlib
from io import BytesIO
import json
from pathlib import Path
from urllib.parse import parse_qs

from PIL import Image
import pytest
import requests

from news_engine import office_queue as oq
from news_engine.domain import TZ
from news_engine.instagram import Instagram
from news_engine.security import validate_state
from news_engine.store import Store
from news_engine.weather import ACCOUNT
from news_engine.weather_data import SITE

SLOT = datetime(2026, 12, 11, 12, 30, tzinfo=TZ)
CAPTION = ('Aksu\'da "Zindan" Mağarası: 765 metre.\n\nİçeride damlataşlar var.\n\n'
           'Hiç gittiniz mi?\n\nKaynak: İl Kültür ve Turizm Müdürlüğü\n\n#isparta #aksu #mağara')


def jpeg(size=(1080, 1350), color=(120, 40, 90)):
    out = BytesIO()
    Image.new('RGB', size, color).save(out, 'JPEG', quality=90)
    return out.getvalue()


def write_entry(queue, number, *, slides=1, caption=CAPTION, scheduled='2026-12-11T12:30', size=(1080, 1350), **changes):
    folder = Path(queue) / f'ofis-{number}'
    folder.mkdir(parents=True)
    names = [f'{i:02d}.jpg' for i in range(1, slides + 1)]
    pins = {}
    for index, name in enumerate(names):
        data = jpeg(size, (index * 20 % 255, 40, 90))
        (folder / name).write_bytes(data)
        pins[name] = hashlib.sha256(data).hexdigest()
    raw = caption.encode('utf-8')
    (folder / 'caption.txt').write_bytes(raw)
    meta = {'version': oq.VERSION, 'office_content_id': number, 'kind': 'single' if slides == 1 else 'carousel',
            'scheduled_local': scheduled, 'timezone': 'Europe/Istanbul', 'slides': names,
            'caption_sha256': hashlib.sha256(raw).hexdigest(), 'slide_sha256': pins,
            'credit': 'Fotoğraf: İl Kültür ve Turizm Müdürlüğü Arşivi', 'sources': ['https://example.gov.tr/a'],
            'approval': {'by': 'Sahip', 'words': 'Hepsini onaylıyorum', 'date': '2026-12-08'},
            'ai_generated': False, 'title': f'Deneme {number}'}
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
        self.writes, self.fail_publish, self.next_id = [], False, 100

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
            if params.get('fields') == 'permalink':
                return Response({'permalink': 'https://www.instagram.com/p/DOfis' + path + '/'})
            if path == f'{ACCOUNT}/content_publishing_limit':
                return Response({'data': [{'quota_usage': self.quota_used, 'config': {'quota_total': 50}}]})
            raise AssertionError(path)
        self.writes.append((path, dict(data)))
        if path.endswith('/media_publish') and self.fail_publish:
            raise requests.Timeout()
        self.next_id += 1
        return Response({'id': str(self.next_id)})


@pytest.fixture
def env(tmp_path, monkeypatch):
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


def run(store, queue, at, tmp_path, **kwargs):
    api, graph = deploy(store, queue, at, tmp_path)
    return oq.publish(store, at, SITE, api, lambda: None, queue=queue, **kwargs), graph


def containers(graph):
    return [w for w in graph.writes if w[0] == f'{ACCOUNT}/media']


def test_single_image_caption_is_sent_byte_for_byte(env, tmp_path):
    store, queue = env
    write_entry(queue, 17)
    result, graph = run(store, queue, SLOT + timedelta(minutes=7), tmp_path)
    assert result['status'] == 'published' and result['kind'] == 'single'
    assert result['permalink'] == 'https://www.instagram.com/p/DOfis102/'
    (path, data), = containers(graph)
    assert data['caption'] == CAPTION and data['image_url'].startswith(SITE + '/media/')
    assert 'is_ai_generated' not in data and 'media_type' not in data
    assert graph.writes[-1] == (f'{ACCOUNT}/media_publish', {'creation_id': '101'})
    row, = oq.rows(store)
    assert row['status'] == 'published' and row['media_id'] == '102' and row['permalink'] == result['permalink']


def test_carousel_sends_children_then_one_parent_with_the_exact_caption(env, tmp_path):
    store, queue = env
    write_entry(queue, 14, slides=7)
    result, graph = run(store, queue, SLOT, tmp_path)
    assert result['status'] == 'published' and result['kind'] == 'carousel'
    made = containers(graph)
    children, parent = made[:7], made[7]
    assert all(c[1]['is_carousel_item'] == 'true' and 'caption' not in c[1] for c in children)
    assert [c[1]['image_url'] for c in children] == [SITE + '/' + p for p in oq.asset_paths(oq.load_queue(queue)[0])]
    assert parent[1]['media_type'] == 'CAROUSEL' and parent[1]['children'] == ','.join(str(i) for i in range(101, 108))
    assert parent[1]['caption'] == CAPTION and len(made) == 8


def test_deployed_slides_are_the_reviewed_bytes(env, tmp_path):
    store, queue = env
    folder = write_entry(queue, 15, slides=3)
    snapshot = oq.export(store, tmp_path / 'dist', SLOT, queue)
    entry, = snapshot['entries']
    assert entry['status'] == 'planned' and entry['caption'] == CAPTION and entry['window'] == 'due'
    for path, name in zip(entry['assets'], ('01.jpg', '02.jpg', '03.jpg')):
        assert (tmp_path / 'dist' / path).read_bytes() == (folder / name).read_bytes()
    from news_engine.security import validate_public
    validate_public(tmp_path / 'dist')


@pytest.mark.parametrize('change, reason', [
    ({'approval': None}, 'approval_missing'),
    ({'approval': {'by': 'Sahip', 'words': '', 'date': '2026-12-08'}}, 'approval_missing'),
    ({'approval': {'by': 'Genel Müdür', 'words': 'Onaylandı', 'date': '2026-12-08'}}, 'approval_missing'),
    ({'approval': {'by': 'Sahip', 'words': 'Evet'}}, 'approval_missing'),
    ({'approval': {'by': 'Sahip', 'words': 'Evet', 'date': '2026-12-12'}}, 'approval_missing'),
    ({'credit': None}, 'meta_incomplete'),
    ({'sources': []}, 'meta_incomplete'),
    ({'scheduled_local': None}, 'meta_incomplete'),
    ({'scheduled_local': '2026-12-11T23:30'}, 'schedule_invalid'),
    ({'kind': 'carousel'}, 'kind_mismatch'),
    ({'caption_sha256': '0' * 64}, 'file_mismatch'),
])
def test_an_entry_without_approval_or_complete_meta_is_never_published(env, tmp_path, change, reason):
    store, queue = env
    write_entry(queue, 20, **change)
    assert oq.load_queue(queue)[0]['reason'] == reason
    result, graph = run(store, queue, SLOT + timedelta(hours=1), tmp_path)
    assert result == {'status': 'empty', 'rejected': {'ofis-20': reason}}
    assert graph.writes == [] and oq.rows(store) == []
    panel, = graph.snapshot['entries']
    assert panel['status'] == 'rejected' and panel['reason'] == reason and 'assets' not in panel


@pytest.mark.parametrize('kwargs, reason', [
    ({'caption': 'a' * 2201}, 'caption_too_long'),
    ({'caption': 'Isparta 🌹 ' + 'a' * 2190}, 'caption_too_long'),
    ({'caption': 'Isparta\n\n' + ' '.join(f'#etiket{i}' for i in range(31))}, 'too_many_hashtags'),
    ({'caption': 'Bilgi için 0532 123 45 67 numarasını arayın.'}, 'private_phone_number'),
    ({'caption': 'Bilgi: +90 (544) 123-4567'}, 'private_phone_number'),
    ({'caption': 'Konforlu, prestijli ve lüks daire seçenekleri sizi bekliyor.'}, 'promotional_copy_requires_review'),
    ({'caption': 'Satır\r\nsonu'}, 'caption_invalid'),
    ({'caption': 'Erişim: password=unit-test-value'}, 'credential_like_text'),
    ({'slides': 11}, 'too_many_slides'),
    ({'size': (1080, 1920)}, 'slide_size_invalid'),
    ({'size': (800, 1000)}, 'slide_size_invalid'),
])
def test_safety_checks_hold_the_entry_and_name_the_reason(env, tmp_path, kwargs, reason):
    store, queue = env
    write_entry(queue, 18, **kwargs)
    result, graph = run(store, queue, SLOT, tmp_path)
    assert result['status'] == 'empty' and result['rejected'] == {'ofis-18': reason}
    assert graph.writes == []
    assert graph.snapshot['entries'][0]['reason'] == reason


def test_safety_checks_allow_reviewed_copy():
    assert oq.caption_reason(CAPTION) is None
    # Institutional landlines, years and counts are not private mobile numbers.
    assert oq.caption_reason('Kaymakamlık: 0246 211 11 11. 1912-1913 kazıları, 1,5 milyon ziyaretçi, 2026.') is None
    assert oq.caption_reason('Konforlu bir yürüyüş yolu yapıldı.') is None


def test_never_before_its_planned_time(env, tmp_path):
    store, queue = env
    write_entry(queue, 20)
    result, graph = run(store, queue, SLOT - timedelta(minutes=1), tmp_path)
    assert result == {'status': 'not_due'} and graph.writes == [] and oq.rows(store) == []
    assert graph.snapshot['entries'][0]['window'] == 'not_due'


def test_a_missed_slot_waits_through_the_night_until_nine(env, tmp_path):
    store, queue = env
    write_entry(queue, 20)
    for at in (SLOT.replace(hour=23, minute=5), SLOT.replace(hour=23, minute=50),
               SLOT.replace(day=12, hour=7, minute=20), SLOT.replace(day=12, hour=8, minute=59)):
        result, graph = run(store, queue, at, tmp_path)
        assert result == {'status': 'night_pause'} and graph.writes == []
    result, graph = run(store, queue, SLOT.replace(day=12, hour=9, minute=5), tmp_path)
    assert result['status'] == 'published' and oq.rows(store)[0]['day'] == '2026-12-12'


def test_late_on_its_own_day_still_goes_before_eleven_pm(env, tmp_path):
    store, queue = env
    write_entry(queue, 20)
    result, _ = run(store, queue, SLOT.replace(hour=22, minute=50), tmp_path)
    assert result['status'] == 'published'


def test_never_published_twice(env, tmp_path):
    store, queue = env
    write_entry(queue, 20)
    assert run(store, queue, SLOT, tmp_path)[0]['status'] == 'published'
    result, graph = run(store, queue, SLOT + timedelta(minutes=30), tmp_path)
    assert result == {'status': 'daily_limit'} and graph.writes == []
    result, graph = run(store, queue, SLOT + timedelta(days=1), tmp_path)
    assert result == {'status': 'empty'} and graph.writes == []
    entry, = graph.snapshot['entries']
    assert entry['status'] == 'published' and entry['permalink'].startswith('https://www.instagram.com/p/')
    assert 'assets' not in entry


def test_at_most_one_office_post_a_day_the_next_waits(env, tmp_path):
    store, queue = env
    write_entry(queue, 20)
    write_entry(queue, 14, scheduled='2026-12-11T13:00')
    assert run(store, queue, SLOT.replace(hour=13, minute=5), tmp_path)[0]['id'] == 'ofis-20'
    assert run(store, queue, SLOT.replace(hour=13, minute=35), tmp_path)[0]['status'] == 'daily_limit'
    result, _ = run(store, queue, SLOT.replace(day=12, hour=9, minute=5), tmp_path)
    assert result['status'] == 'published' and result['id'] == 'ofis-14'


def test_not_in_the_same_run_as_the_city_feature_post(env, tmp_path):
    store, queue = env
    write_entry(queue, 18, scheduled='2026-12-15T19:00')
    tuesday = datetime(2026, 12, 15, 19, 50, tzinfo=TZ)
    for city in ('published', 'uncertain'):
        result, graph = run(store, queue, tuesday, tmp_path, city_status=city)
        assert result == {'status': 'city_feature_this_run'} and graph.writes == []
    assert run(store, queue, tuesday + timedelta(minutes=30), tmp_path, city_status='already_published')[0]['status'] == 'published'


def test_uncertain_delivery_is_never_resent_and_stops_the_queue(env, tmp_path):
    store, queue = env
    write_entry(queue, 20)
    write_entry(queue, 14, scheduled='2026-12-12T12:30')
    api, graph = deploy(store, queue, SLOT, tmp_path)
    graph.fail_publish = True
    assert oq.publish(store, SLOT, SITE, api, lambda: None, queue=queue) == {'status': 'uncertain', 'id': 'ofis-20'}
    result, graph = run(store, queue, SLOT.replace(day=12, hour=13), tmp_path)
    assert result == {'status': 'awaiting_resolution'} and graph.writes == []
    assert oq.rows(store)[0]['status'] == 'uncertain'


def test_claim_is_checkpointed_before_the_first_meta_write(env, tmp_path):
    store, queue = env
    write_entry(queue, 20)
    api, graph = deploy(store, queue, SLOT, tmp_path)
    seen = []
    oq.publish(store, SLOT, SITE, api, lambda: seen.append((len(graph.writes), [r['status'] for r in oq.rows(store)])),
               queue=queue)
    assert seen[0] == (0, ['publishing'])


def test_media_not_yet_deployed_makes_no_claim(env, tmp_path):
    store, queue = env
    write_entry(queue, 20)
    api, graph = deploy(store, queue, SLOT, tmp_path)
    entry = graph.snapshot['entries'][0]
    graph.snapshot = {'entries': [dict(entry, sha256={p: '0' * 64 for p in entry['assets']})]}
    assert oq.publish(store, SLOT, SITE, api, lambda: None, queue=queue)['status'] == 'media_not_deployed'
    graph.snapshot = {'entries': [dict(entry, caption=entry['caption'] + ' ')]}
    assert oq.publish(store, SLOT, SITE, api, lambda: None, queue=queue)['status'] == 'media_not_deployed'
    assert graph.writes == [] and oq.rows(store) == []


def test_disabled_without_profile_checkpoint_or_publish_variables(env, tmp_path, monkeypatch):
    store, queue = env
    write_entry(queue, 20)
    api, graph = deploy(store, queue, SLOT, tmp_path)
    assert oq.publish(store, SLOT, SITE, api, None, queue=queue)['status'] == 'disabled'
    monkeypatch.setenv('INSTAGRAM_PUBLISH_ENABLED', 'false')
    assert oq.publish(store, SLOT, SITE, Instagram(session=graph), lambda: None, queue=queue)['status'] == 'disabled'
    monkeypatch.setattr(oq, '_profile_enabled', lambda: False)
    assert oq.publish(store, SLOT, SITE, api, lambda: None, queue=queue)['status'] == 'disabled'
    assert graph.writes == []


def test_a_missing_permalink_is_filled_in_by_a_later_run(env, tmp_path):
    store, queue = env
    write_entry(queue, 20)
    run(store, queue, SLOT, tmp_path)
    with store.db:
        store.db.execute('UPDATE office_posts SET permalink=NULL')
    result, graph = run(store, queue, SLOT + timedelta(minutes=30), tmp_path)
    assert result['status'] == 'daily_limit' and graph.writes == []
    assert oq.rows(store)[0]['permalink'] == 'https://www.instagram.com/p/DOfis102/'


def test_state_validation_accepts_the_record_and_rejects_a_bad_one(env, tmp_path):
    store, queue = env
    write_entry(queue, 20)
    run(store, queue, SLOT, tmp_path)
    store.db.commit()
    validate_state(store.path)
    with store.db:
        store.db.execute("UPDATE office_posts SET permalink='https://example.com/x'")
    with pytest.raises(ValueError):
        validate_state(store.path)


def test_runtime_profile_enables_the_office_queue():
    settings = json.loads((oq.ROOT / 'config/runtime.json').read_text(encoding='utf-8'))
    assert settings['office_queue_enabled'] is True


def test_state_validation_needs_only_the_standard_library():
    # The persist step validates state; it must not depend on third-party packages.
    import subprocess, sys
    code = ("import sys; sys.modules['requests'] = None; sys.modules['PIL'] = None; sys.modules['bs4'] = None; "
            "import news_engine.security, news_engine.office_queue")
    subprocess.run([sys.executable, '-c', code], check=True, cwd=oq.ROOT)


def test_a_full_meta_quota_leaves_the_office_post_unclaimed(env, tmp_path, monkeypatch):
    store, queue = env
    write_entry(queue, 17)
    monkeypatch.setattr(Graph, 'quota_used', 48)  # The last two are the weather's and the pharmacy's.
    result, graph = run(store, queue, SLOT + timedelta(minutes=7), tmp_path)
    assert result['status'] == 'quota_full' and graph.writes == [] and oq.rows(store) == []
    monkeypatch.setattr(Graph, 'quota_used', 47)
    assert run(store, queue, SLOT + timedelta(minutes=9), tmp_path)[0]['status'] == 'published'
