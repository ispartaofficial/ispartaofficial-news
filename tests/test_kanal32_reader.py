"""24 Dec 2026: Kanal32 moved its articles to /<slug>-<id> (owner: "Evet, düzelt").

- Only article addresses count: category, page, author, video and paging links do not.
- Date, locality and 48-hour gates are the usual ones.
- Its screen-capture files ("ekran-alintisi") get no 12 Nov own-picture
  exception: they cover a card only after passing the photograph check.
Fixtures keep the real pages' structure (checked 24 Dec 2026) with short text.
"""
import io
import json
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image

from isparta.readers import TZ, article, news_links
from isparta.research import assess, reviewed_sources
from isparta.runtime import sources_for_engine
from news_engine.source_photos import SourcePhotos, candidate_urls, screenshot_file
from news_engine.store import Store
from news_engine.visual_match import MatchRejected

CONFIG = json.loads((Path(__file__).parents[1] / 'config/research-sources.json').read_text(encoding='utf8'))
SOURCE = {s['id']: s for s in reviewed_sources(CONFIG)}['kanal32']
ENGINE = {s['id']: s for s in sources_for_engine(CONFIG)}['kanal32']
AT = datetime(2026, 12, 24, 16, 0, tzinfo=TZ)
URL = 'https://www.kanal32.com.tr/isparta-yolunda-bayrak-hassasiyeti-8620943'
TITLE = 'Isparta yolunda bayrak hassasiyeti'
SHOT = 'https://cdn.webaksiyon.com/uploads/13754/2026/12/24/ekran-alintisi-111532-1.webp'
PHOTO = 'https://cdn.webaksiyon.com/uploads/13754/2026/12/24/isparta-yolunda-bayrak-111532-1.webp'

LISTING = '''<main><div class="container"><a href="/"><img src="https://cdn.haberyazilimiai.com/uploads/13754/logo/logopng-141454-20240429.png"></a>
<a href="/kategori/gundem">Gündem</a><a href="/kategori/gundem/2">2</a><a href="/kategori/resmi%20ilan">İlan</a>
<a href="/sayfa/kunyemiz">Künye</a><a href="/yazarlar">Yazarlar</a><a href="/yazar/ahmet-yilmaz-12345">Yazar</a>
<a href="/videolar">Video</a><a href="/son-dakika">Son dakika</a><a href="/ara?q=isparta-123456">Ara</a>
<div class="grid"><a href="/ispartada-bugun-kaybettiklerimiz-8620976"><img src="x.webp">Isparta'da Bugün Kaybettiklerimiz</a>
<a href="https://www.kanal32.com.tr/isparta-yolunda-bayrak-hassasiyeti-8620943">Isparta yolunda bayrak hassasiyeti</a>
<a href="/isparta-yolunda-bayrak-hassasiyeti-8620943#yorum">tekrar</a>
<a href="https://www.baska.com.tr/isparta-haberi-8620000">dış</a>
<a href="/haber-eski-adres-123.html">eski</a></div></div></main>'''


def page(image=SHOT, published='2026-12-24T11:13:00+03:00',
         body='Isparta-Antalya karayolunda iple gerilmiş Türk bayrağını gören sürücüler araçlarını durdurdu.'):
    return f'''<html><head><link rel="canonical" href="{URL}">
<meta name="datePublished" content="{published}"><meta property="article:published_time" content="{published}">
<meta property="og:image" content="{image}"></head><body><div class="bg-white rounded-lg p-3 lg:p-6">
<div class="grid grid-cols-12 gap-6"><div class="col-span-12 lg:col-span-8">
<h1 class="text-3xl font-bold">{TITLE}</h1><div class="mb-6"><img src="{image}" alt="{TITLE}"></div>
<div class="icerik-detay-govde text-gray-800"><p>{body}</p>
<p>Sürücüler bayrağı katlayarak yetkililere teslim etti ve yolculuklarına devam etti.</p></div>
<div class="my-6"><a href="/baska-haber-8620900"><img src="https://cdn.webaksiyon.com/uploads/13754/2026/12/23/ekran-alintisi-111135-1.webp"></a></div>
</div><div class="col-span-12 lg:col-span-4"><a href="/diger-8620800"><img src="https://cdn.webaksiyon.com/uploads/13754/2026/12/22/diger-1.webp"></a></div>
</div></div></body></html>'''


def test_the_listing_takes_only_article_addresses_in_page_order():
    assert SOURCE['url'] == 'https://www.kanal32.com.tr/kategori/gundem'
    assert news_links(LISTING, SOURCE, limit=12) == [
        'https://www.kanal32.com.tr/ispartada-bugun-kaybettiklerimiz-8620976', URL]


def test_an_article_reads_with_its_publication_date_and_body():
    item = article(page(), URL, SOURCE)
    assert item['title'] == TITLE and item['published_at'] == '2026-12-24T11:13:00+03:00'
    assert item['description'].startswith('Isparta-Antalya karayolunda') and item['parser_holds'] == []
    assert assess(dict(item), AT, CONFIG['venues'])['holds'] == []


def test_the_usual_gates_still_hold_old_and_non_local_stories():
    old = article(page(published='2026-12-20T11:13:00+03:00'), URL, SOURCE)
    assert 'news_older_than_48h' in assess(dict(old), AT, CONFIG['venues'])['holds']
    away = article(page(body='Ankara’da düzenlenen törende sürücüler trafik kurallarına uyulması çağrısında bulundu.'), URL, SOURCE)
    assert 'Isparta_locality_unconfirmed' in assess({**away, 'title': 'Bayrak hassasiyeti'}, AT, CONFIG['venues'])['holds']
    undated = article(page(published=''), URL, SOURCE)
    assert 'original_publication_date_missing' in assess(dict(undated), AT, CONFIG['venues'])['holds']


def test_the_hero_of_this_article_is_its_photograph_candidate():
    item = article(page(), URL, SOURCE)
    assert candidate_urls(page(), URL, item, ENGINE) == [SHOT]


@pytest.mark.parametrize('url,source_id,shot', [
    (SHOT, 'kanal32', True),
    ('https://cdn.webaksiyon.com/uploads/13754/2026/12/24/ekran-goruntusu-2-1.webp', 'kanal32', True),
    ('https://cdn.webaksiyon.com/uploads/13754/2026/12/24/Screenshot-2026-1.webp', 'kanal32', True),
    (PHOTO, 'kanal32', False),
    (SHOT, 'bomba32', False),     # other sources keep the 12 Nov rule unchanged
])
def test_screen_capture_names(url, source_id, shot):
    assert screenshot_file({'id': source_id}, url) is shot


def jpeg():
    raw = io.BytesIO()
    Image.new('RGB', (1024, 768), '#556677').save(raw, 'JPEG')
    return raw.getvalue()


@pytest.fixture
def store(tmp_path):
    with closing(Store(tmp_path / 'state.sqlite')) as opened:
        yield opened


def bind(store, tmp_path, monkeypatch, image, *, passes):
    monkeypatch.setenv('SOURCE_PHOTOS_ENABLED', 'true')
    def check(*args):
        if not passes:
            raise MatchRejected('Visual subject mismatch')
    monkeypatch.setattr('news_engine.source_photos.validate_news_photo', check)
    monkeypatch.setattr('news_engine.visual_match.validate_headline_photo', Mock(side_effect=MatchRejected('No headline')))
    html = page(image=image)
    item = article(html, URL, SOURCE)
    store.upsert({k: item[k] for k in ('kind', 'title', 'description', 'url', 'source_id', 'source_name', 'published_at')}
                 | {'category': 'news', 'sources': [URL]}, AT.isoformat())
    stored = store.items()[0]
    fake = Mock()
    fake.get.side_effect = lambda url: (html, url)
    fake.image.side_effect = lambda url: (jpeg(), url)
    photos = SourcePhotos(store, AT, tmp_path / 'photos', [ENGINE], fetcher=fake)
    post = {'id': 'c' * 24, 'kind': 'news', 'status': 'prepared', 'item_id': stored['id'], 'revision': stored['revision']}
    return photos.for_post(post, {stored['id']: stored}), photos, post


def test_a_screen_capture_failing_the_photo_check_is_never_the_cover(store, tmp_path, monkeypatch):
    found, _, _ = bind(store, tmp_path, monkeypatch, SHOT, passes=False)
    assert not found and not store.rows('SELECT * FROM source_photos')


def test_a_screen_capture_passing_the_photo_check_may_be_the_cover(store, tmp_path, monkeypatch):
    found, photos, post = bind(store, tmp_path, monkeypatch, SHOT, passes=True)
    assert found and photos.required_credit(post) == 'Kanal32'


def test_kanal32s_own_photograph_keeps_the_12_november_rule(store, tmp_path, monkeypatch):
    found, _, _ = bind(store, tmp_path, monkeypatch, PHOTO, passes=False)
    assert found
    assert json.loads(store.rows('SELECT payload FROM source_photos')[0]['payload'])['image_url'] == PHOTO
