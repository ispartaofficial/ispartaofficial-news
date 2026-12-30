"""24 Dec 2026: the owner's photo permission covers every reviewed source.

The owner's words in the office chat (24 Dec 2026): "Diğerlerinden de izin
aldım", "Tüm kaynaklardan fotoğraf iznimiz var", "Tüm mevcut kaynaklar bugün ki
ler dahil".

- One recorded permission names the credit line of every source.
- A card with any source's photograph prints "Fotoğraf: <kaynak>" or waits.
- Photographs still come only from that source's own page and its reviewed
  image host; robots.txt is obeyed as before (only İl Özel İdaresi's own
  permission covers a folder its robots file disallows).
"""
import io
import json
from contextlib import closing
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image

from isparta.readers import TZ
from isparta.research import reviewed_sources
from isparta.runtime import photo_credits, sources_for_engine
from news_engine.collect import ROBOTS_OVERRIDE, ROBOTS_PHOTO_PERMISSIONS, photo_permitted
from news_engine.media_caption import missing_required_credit, photo_credit_caption
from news_engine.source_photo_data import IMAGE_ORIGINS, approved_image_url
from news_engine.source_photos import SourcePhotos
from news_engine.store import Store

CONFIG = json.loads((Path(__file__).parents[1] / 'config/research-sources.json').read_text(encoding='utf8'))
ENGINE = {s['id']: s for s in sources_for_engine(CONFIG)}
RECORD = CONFIG['photo_permission_all']


def test_one_record_in_the_owners_words_names_a_credit_for_every_source():
    assert RECORD['recorded_on'] == '2026-12-24' and RECORD['granted_by'].startswith('Sahip')
    for words in ('Diğerlerinden de izin aldım', 'Tüm kaynaklardan fotoğraf iznimiz var',
                  'Tüm mevcut kaynaklar bugün ki ler dahil'):
        assert words in RECORD['owner_statement']
    # 30 Dec 2026, owner: "İznim var" for the three sources added that day.
    assert RECORD['owner_statement'].endswith('Sahip: "İznim var"')
    # A source added after that waits for its publisher's own yes.
    assert set(RECORD['credits']) == {s['id'] for s in reviewed_sources(CONFIG) if not s.get('photos_pending_permission')}
    assert all(ENGINE[sid]['photo_credit'] == credit for sid, credit in RECORD['credits'].items())
    assert RECORD['credits']['bomba32'] == 'Bomba32' and RECORD['credits']['biletinial-isparta-sahne'] == 'Biletinial'
    # Sources with their own recorded permission keep that credit.
    for sid in ('ispartaozelidare', 'dha-isparta', 'haberler-isparta', 'sondakika-isparta'):
        assert RECORD['credits'][sid] == ENGINE[sid]['photo_permission']['credit']


@pytest.mark.parametrize('broken', [
    lambda r: r.pop('owner_statement'),
    lambda r: r.update(recorded_on=''),
    lambda r: r['credits'].update(bomba32='Bomba32\nFotoğraf: başka'),
    lambda r: r.update(credits=['Bomba32']),
])
def test_a_damaged_record_stops_the_run(broken):
    config = deepcopy(CONFIG)
    broken(config['photo_permission_all'])
    with pytest.raises(ValueError, match='photo permission'):
        photo_credits(config)


def test_a_source_the_record_misses_is_still_credited_under_its_name():
    config = deepcopy(CONFIG)
    del config['photo_permission_all']['credits']['kanal32']
    assert photo_credits(config)['kanal32'] == 'Kanal32'


def test_the_permission_never_overrides_robots():
    assert ROBOTS_OVERRIDE == frozenset({'ispartaozelidare'})
    # Ordinary sources have no robots exception at all.
    assert not photo_permitted('https://bomba32com.teimg.com/bomba32-com/uploads/2026/12/a.jpg', set(ENGINE))
    assert set(ROBOTS_PHOTO_PERMISSIONS) == {'ispartaozelidare', 'dha-isparta', 'haberler-isparta', 'sondakika-isparta'}


KANAL = 'https://www.kanal32.com.tr/ispartada-yol-calismasi-8620960'


@pytest.mark.parametrize('url,ok', [
    ('https://cdn.webaksiyon.com/uploads/13754/2026/12/24/sduden-buyuk-istihdam-basarisi-112326-1.webp', True),
    ('https://cdn.haberyazilimiai.com/uploads/13754/logo/logopng-141454-20240429.png', False),   # logo
    ('https://cdn.webaksiyon.com/uploads/1054/2026/12/24/baska-site-112326-1.webp', False),       # other tenant
    ('https://cdn.webaksiyon.com/uploads/13754/2026/12/24/a.webp?w=1', False),
    ('https://cdn.webaksiyon.com/uploads/13754/../1054/2026/12/24/a.webp', False),
    ('https://example.org/uploads/13754/2026/12/24/a.webp', False),
])
def test_kanal32_photos_come_only_from_its_own_tenant_folder(url, ok):
    assert IMAGE_ORIGINS['kanal32'][:2] == ('www.kanal32.com.tr', 'cdn.webaksiyon.com')
    assert bool(approved_image_url('kanal32', KANAL, url)) is ok


def test_no_other_publishers_host_is_opened_by_the_permission():
    # Every reviewed image host belongs to its own source (no shared wildcard).
    for sid, (page, host, _) in IMAGE_ORIGINS.items():
        assert page in ENGINE.get(sid, {}).get('url', 'https://' + page + '/')
    assert not approved_image_url('bomba32', 'https://www.bomba32.com/x', 'https://demokrat32com.teimg.com/demokrat32-com/uploads/2026/12/a.jpg')


def jpeg():
    raw = io.BytesIO()
    Image.new('RGB', (1024, 768), '#556677').save(raw, 'JPEG')
    return raw.getvalue()


@pytest.fixture
def store(tmp_path):
    with closing(Store(tmp_path / 'state.sqlite')) as opened:
        yield opened


URL = 'https://www.bomba32.com/isparta-da-kar-kureme-calismasi-suruyor-yogun-mesai'
TITLE = 'Isparta’da kar küreme çalışması sürüyor'
PHOTO = 'https://bomba32com.teimg.com/bomba32-com/uploads/2026/12/kar-kureme.jpg'
PAGE = f'''<html><head><link rel="canonical" href="{URL}"><meta name="datePublished" content="2026-12-24T09:00:00+03:00">
<meta property="og:image" content="{PHOTO}"></head><body><div class="news-section"><div class="inner">
<h1 itemprop="headline">{TITLE}</h1><img src="{PHOTO}" alt="kar">
<div class="article-text"><p>Isparta İl Özel İdaresi ekipleri gece boyunca köy yollarında kar küreme çalışması yaptı.</p></div>
</div></div></body></html>'''


def test_an_ordinary_sources_photo_is_bound_with_its_credit_and_waits_without_it(store, tmp_path, monkeypatch):
    monkeypatch.setenv('SOURCE_PHOTOS_ENABLED', 'true')
    monkeypatch.setattr('news_engine.source_photos.validate_news_photo', lambda *args: None)
    store.upsert({'kind': 'news', 'category': 'news', 'source_id': 'bomba32', 'source_name': 'Bomba32', 'url': URL,
                  'sources': [URL], 'title': TITLE,
                  'description': 'Isparta İl Özel İdaresi ekipleri gece boyunca köy yollarında kar küreme çalışması yaptı.',
                  'published_at': '2026-12-24T09:00:00+03:00'}, '2026-12-24T10:00:00+03:00')
    item = store.items()[0]
    fake = Mock()
    fake.get.side_effect = lambda url: (PAGE, url)
    fake.image.side_effect = lambda url: (jpeg(), url)
    photos = SourcePhotos(store, datetime(2026, 12, 24, 10, tzinfo=TZ), tmp_path / 'photos', [ENGINE['bomba32']], fetcher=fake)
    post = {'id': 'c' * 24, 'kind': 'news', 'status': 'prepared', 'item_id': item['id'], 'revision': item['revision']}
    assert photos.for_post(post, {item['id']: item})
    assert json.loads(store.rows('SELECT payload FROM source_photos')[0]['payload'])['image_url'] == PHOTO
    assert photos.required_credit(post) == photos.credit(post) == 'Bomba32'
    caption = 'Kar küreme sürüyor.\n\nKaynak: Bomba32\n' + URL + '\n\n#isparta'
    credited = photo_credit_caption(caption, photos.credit(post))
    assert 'Kaynak: Bomba32\n' + URL + '\nFotoğraf: Bomba32\n\n#isparta' in credited
    assert not missing_required_credit(credited, 'Bomba32')
    assert missing_required_credit('Kar küreme sürüyor.\n\n#isparta', 'Bomba32')
