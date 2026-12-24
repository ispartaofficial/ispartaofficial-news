"""24 Dec 2026: three reviewed Isparta institutions join the research registry.

The owner's words in the office chat (24 Dec 2026): "Sdü ve aç Seferihisar adayı
için, Isparta için il özel idareden izin aldım görsellere kullanabilirsin kaynak
belirterek. İl milli eğitim müdürlüğüne de izin aldım orayı da ekleyebilirsin."

- SDÜ news archive: dated in the listing card only; the page prints its update day.
- Isparta İl Özel İdaresi: robots.txt disallows /kurumlar, where its own news
  photographs live. The owner obtained permission to use them with a credit. That
  one source, image reads only, its own news-photo folder only.
- Isparta İl MEB: RSS listing (news category), dated by the article page.

Fixtures keep the real pages' structure (checked 24 Dec 2026) with short text.
"""
import io
import json
from contextlib import closing
from datetime import datetime
from unittest.mock import Mock

import pytest
import requests
from PIL import Image

from isparta.readers import TZ
from isparta.research import assess
from isparta.runtime import sources_for_engine
from isparta.scope_readers import archive_article, listing_entries
from news_engine.collect import Fetcher, photo_permission, photo_permitted
from news_engine.media_caption import photo_credit_caption
from news_engine.source_photos import SourcePhotos, candidate_urls
from news_engine.store import Store

from pathlib import Path

CONFIG = json.loads((Path(__file__).parents[1] / 'config/research-sources.json').read_text(encoding='utf8'))
SOURCES = {s['id']: s for s in CONFIG['sources']}
ENGINE = {s['id']: s for s in sources_for_engine(CONFIG)}
AT = datetime(2026, 12, 23, 20, 0, tzinfo=TZ)

SDU_URL = 'https://w3.sdu.edu.tr/haber/14353/gecmisin-izinde-mavi-bir-yolculuk-sergisi-sanatseverlerle-bulustu'
SDU_TITLE = '“Geçmişin İzinde Mavi Bir Yolculuk” Sergisi Sanatseverlerle Buluştu'
SDU_LISTING = f'''<div class="row duyuru-listesi__icerik">
<div class="duyuru-listesi__item d-flex"><div class="sira"><span>1</span></div>
 <div class="tarih"><i class="fa fa-calendar"></i> 23.12.2026</div>
 <div class="baslik"><a href="/haber/14353/gecmisin-izinde-mavi-bir-yolculuk-sergisi-sanatseverlerle-bulustu">{SDU_TITLE}</a></div></div>
<div class="duyuru-listesi__item d-flex"><div class="sira"><span>2</span></div>
 <div class="tarih"><i class="fa fa-calendar"></i> 22.12.2026</div>
 <div class="baslik"><a href="/haber/14346/anadolunun-geleneksel-bitki-bilgisi">Anadolu'nun Geleneksel Bitki Bilgisi SDÜ'de Toplandı</a>
 <a href="/haber/14001/baska-haber">Başka haber</a></div></div>
<div class="duyuru-listesi__item d-flex"><div class="tarih">21.12.2026</div>
 <div class="baslik"><a href="https://baska.example/haber/1/x">Dış bağlantı</a></div></div>
</div>
<div class="nav"><a href="haber-arsivi?page=2">Sonraki</a></div>'''
SDU_PHOTOS = ['https://w3.sdu.edu.tr/SDU_Files/Images/3%20(3)(16).png', 'https://w3.sdu.edu.tr/SDU_Files/Images/6(27).png']


def sdu_page(updated='23.12.2026', body=None):
    body = body or ('Süleyman Demirel Üniversitesi Güzel Sanatlar Fakültesi Sergi Salonu’nda 16 eserden oluşan '
                    'kişisel çini sergisi sanatseverlerin ziyaretine açıldı.')
    return f'''<html><head><link rel="canonical" href="{SDU_URL}">
<meta property="og:image" content="https://w3.sdu.edu.tr/assets/images/sdu-logo-sm.png?v=3"></head><body>
<div class="col-md-12"><h2 class="icerik-baslik">{SDU_TITLE}</h2>
<div class="icerik-detay"><p>{body}</p>
<p><img alt="" src="/SDU_Files/Images/3%20(3)(16).png"></p>
<p>Serginin açılışında konuşan dekan, sanat etkinliklerinin kültürel mirasa katkısını anlattı ve sergiyi gezdi.</p>
<p><img alt="" src="/SDU_Files/Images/6(27).png"></p></div>
<div class="icerik-bilgi"><div class="genel">
<div><span>Güncelleme Tarihi:</span><span>{updated}</span></div>
<div><span>Okunma Sayısı:</span><span>206</span></div></div></div></div>
<div class="son-gonderiler-icerik"><a href="/haber/14351/kan-bagisi"><img src="/SDU_Files/HaberManset/e1a4.png"><span>Kan Bağışı</span></a></div>
</body></html>'''


OZEL_URL = 'https://www.ispartaozelidare.gov.tr/karla-mucadele-calismalarimiz-araliksiz-suruyor'
OZEL_TITLE = 'Karla Mücadele Çalışmalarımız Aralıksız Sürüyor'
OZEL_PHOTO = 'https://www.ispartaozelidare.gov.tr/kurumlar/ispartaozelidare.gov.tr/Haber_icerikleri/2026/Karla_Mucadele/karla_mucadele_1.jpg'
OZEL_LISTING = f'''<a class="card news-card-horizontal" href="//www.ispartaozelidare.gov.tr/karla-mucadele-calismalarimiz-araliksiz-suruyor">
<div class="card-img"><img data-src="/kurumlar/ispartaozelidare.gov.tr/Haber_icerikleri/2026/Karla_Mucadele/karla_mucadele_1.jpg"></div>
<div class="card-body"><h6 class="card-subtitle"><span class="cardDate">13.12.2026</span></h6>
<h5 class="card-title">{OZEL_TITLE}</h5><p class="card-text">Kar küreme çalışmaları sürüyor.</p></div></a>'''
OZEL_PAGE = f'''<html><head><title>T.C. Isparta İl Özel İdaresi - {OZEL_TITLE}</title></head><body>
<div class="col-12"><h2 class="page-title"><span>{OZEL_TITLE}</span><div class="share-buttons"><a href="javascript:void(0);"></a></div></h2></div>
<div class="col-12"><div class="dateandtag"><div class="card-date">13.12.2026</div></div>
<div class="icerik"><p>İlimizin farklı bölgelerinde etkili olan kar yağışıyla birlikte Isparta İl Özel İdaresi ekipleri gece boyunca yol açma çalışması yaptı.</p>
<p><img class="img-fluid lazy" data-src="/kurumlar/ispartaozelidare.gov.tr/Haber_icerikleri/2026/Karla_Mucadele/karla_mucadele_1.jpg"
 src="/kurumlar/ispartaozelidare.gov.tr/Haber_icerikleri/2026/Karla_Mucadele/karla_mucadele_1.jpg?mode=resize&amp;width=800"></p></div></div>
</body></html>'''

MEB_URL = 'https://isparta.meb.gov.tr/www/ogretmen-akademilerinde-egirdir-golunun-ekolojik-zenginligi/icerik/2985'
MEB_TITLE = "Öğretmen Akademilerinde Eğirdir Gölü'nün Ekolojik Zenginliği"
MEB_HERO = 'https://isparta.meb.gov.tr/meb_iys_dosyalar/2026_12/490400ac3d6c43e9800e2380e1223466.jpg'
MEB_RSS = f'''<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>
<title>ISPARTA İL MİLLÎ EĞİTİM MÜDÜRLÜĞÜ</title><link>https://isparta.meb.gov.tr/</link>
<item><title>{MEB_TITLE.replace("'", "&apos;")}</title><link>{MEB_URL}</link>
<pubDate>Tue, 22 Dec 2026 08:53:11 +0300</pubDate><category>1</category></item>
<item><title>2026 Aralık Norm Fazlası Atama Taslak Listesi</title>
<link>https://isparta.meb.gov.tr/www/2026-aralik-norm-fazlasi-atama-taslak-listesi/icerik/2967</link><category>2</category></item>
<item><title>Dış kayıt</title><link>https://baska.example/www/x/icerik/1</link><category>1</category></item>
<item><title> Kitapların Dünyasında Geleceğe Açılan Sayfalar</title>
<link>https://isparta.meb.gov.tr/www/kitaplarin-dunyasinda-gelecege-acilan-sayfalar/icerik/2986</link><category>1</category></item>
</channel></rss>'''


def meb_page(published='22.12.2026 08:52', body=None):
    body = body or ('İl Millî Eğitim Müdürlüğümüz koordinasyonunda yürütülen Öğretmen Akademileri kapsamında '
                    'sucul bitkiler programı Su Ürünleri Araştırma Enstitüsünde gerçekleştirildi.')
    return f'''<html><head><meta property="og:image" content="{MEB_HERO}"></head><body><section class="article">
<div class="title"><h2 class="main-title"><span>{MEB_TITLE}</span></h2></div>
<div class="content article-detay"><div class="content-image">
<img class="haberkanali" src="/meb_iys_dosyalar/2026_12/490400ac3d6c43e9800e2380e1223466.jpg">
<div class="date"><div class="info-item"><i class="bi bi-eye"></i><span>18</span></div>
<div class="info-item"><i class="bi bi-clock watch"></i><span>Güncelleme : 22.12.2026 08:53</span></div>
<div class="info-item"><i class="bi bi-calendar2"></i><span>Yayın : {published}</span></div></div></div>
<div class="x14z9mp"><div>{body}</div></div>
<div><a data-fancybox="gallery" href="/meb_iys_dosyalar/2026_12/6fbb.jpg"><img src="/meb_iys_dosyalar/2026_12/6fbb.jpg"></a></div>
</div></section></body></html>'''


def research_item(source_id, listing, url, page):
    source = SOURCES[source_id]
    entry = next(e for e in listing_entries(listing, source, AT, 4) if e['url'] == url)
    return archive_article(page, url, source, entry)


def test_three_sources_fit_in_the_reviewed_registry():
    enabled = [s for s in CONFIG['sources'] if s.get('research_enabled')]
    assert {'sdu-haber', 'ispartaozelidare', 'isparta-meb'} <= {s['id'] for s in enabled}
    assert len(enabled) <= 40 and len({s['id'] for s in enabled}) == len(enabled)


# --- SDÜ -----------------------------------------------------------------------

def test_sdu_listing_dates_each_card_and_skips_ambiguous_or_foreign_cards():
    rows = listing_entries(SDU_LISTING, SOURCES['sdu-haber'], AT, 4)
    assert rows == [{'url': SDU_URL, 'title': SDU_TITLE, 'archive_date': '2026-12-23T00:00:00+03:00',
                     'archive_date_conflict': False}]


def test_sdu_publication_date_comes_from_the_listing_never_from_the_update_stamp():
    item = research_item('sdu-haber', SDU_LISTING, SDU_URL, sdu_page(updated='24.12.2026'))
    assert item['published_at'] == '2026-12-23T00:00:00+03:00'
    assert item['publication_date_origin'] == 'same_anchor_archive'
    assert item['parser_holds'] == []


def test_sdu_news_naming_the_university_is_local_and_other_cities_are_not():
    item = research_item('sdu-haber', SDU_LISTING, SDU_URL, sdu_page())
    assert 'Isparta_locality_unconfirmed' not in assess(dict(item), AT, CONFIG['venues'])['holds']
    away = research_item('sdu-haber', SDU_LISTING, SDU_URL, sdu_page(
        body='Süleyman Demirel Üniversitesi öğrencileri Ankara’da düzenlenen yarışmada derece aldı ve ödüllerini teslim aldı.'))
    assert 'Isparta_locality_unconfirmed' in assess(dict(away), AT, CONFIG['venues'])['holds']
    anonymous = research_item('sdu-haber', SDU_LISTING, SDU_URL, sdu_page(
        body='Fakülte salonunda 16 eserden oluşan kişisel çini sergisi sanatseverlerin ziyaretine açıldı.'))
    assert 'Isparta_locality_unconfirmed' in assess(dict(anonymous), AT, CONFIG['venues'])['holds']


def test_sdu_body_photos_match_only_while_the_page_shows_the_listing_day():
    item = research_item('sdu-haber', SDU_LISTING, SDU_URL, sdu_page())
    source = ENGINE['sdu-haber']
    assert candidate_urls(sdu_page(), SDU_URL, item, source) == SDU_PHOTOS
    with pytest.raises(ValueError, match='identity'):
        candidate_urls(sdu_page(updated='24.12.2026'), SDU_URL, item, source)


# --- Isparta İl Özel İdaresi ---------------------------------------------------

def test_ozel_idare_reads_like_the_other_official_portals():
    item = research_item('ispartaozelidare', OZEL_LISTING, OZEL_URL, OZEL_PAGE)
    assert item['title'] == OZEL_TITLE
    assert item['published_at'] == '2026-12-13T00:00:00+03:00' and item['publication_date_origin'] == 'article'
    assert item['description'].startswith('İlimizin farklı bölgelerinde')
    assert 'Isparta_locality_unconfirmed' not in assess(dict(item), datetime(2026, 12, 13, 20, tzinfo=TZ), CONFIG['venues'])['holds']
    assert candidate_urls(OZEL_PAGE, OZEL_URL, item, ENGINE['ispartaozelidare'])[0] == OZEL_PHOTO


ROBOTS = 'User-agent: *\nDisallow: /kullanicilar\nDisallow: /kurumlar\nDisallow: /Kurumlar\n'


def fetcher(sources, monkeypatch):
    monkeypatch.setattr('news_engine.collect.safe_url', lambda url, hosts: url)
    monkeypatch.setattr('news_engine.collect.time.sleep', lambda seconds: None)
    requested = []

    def get(url, **kwargs):
        requested.append(url)
        robots = url.endswith('/robots.txt')
        response = Mock(is_redirect=False, headers={'Content-Type': 'text/plain' if robots else 'image/jpeg'})
        response.iter_content.return_value = [ROBOTS.encode() if robots else b'\xff\xd8foto']
        return response
    made = Fetcher(sources, Mock(get=Mock(side_effect=get)))
    return made, requested


def test_the_permission_opens_only_this_sources_own_news_photographs(monkeypatch):
    made, requested = fetcher([ENGINE['ispartaozelidare']], monkeypatch)
    assert made.image(OZEL_PHOTO) == (b'\xff\xd8foto', OZEL_PHOTO)
    assert requested[-1] == OZEL_PHOTO


@pytest.mark.parametrize('url', [
    OZEL_PHOTO + '?mode=resize&width=800',                                         # query
    'https://www.ispartaozelidare.gov.tr/kurumlar/ispartaozelidare.gov.tr/Dosyalar/ihale.jpg',  # other folder
    'https://www.ispartaozelidare.gov.tr/kurumlar/ispartaozelidare.gov.tr/Haber_icerikleri/../Dosyalar/a.jpg',
    'https://www.ispartaozelidare.gov.tr/kurumlar/ispartaozelidare.gov.tr/Haber_icerikleri/2026/rapor.pdf',
    'https://www.ispartaozelidare.gov.tr/kullanicilar/foto.jpg',
])
def test_every_other_disallowed_path_stays_closed(monkeypatch, url):
    made, requested = fetcher([ENGINE['ispartaozelidare']], monkeypatch)
    with pytest.raises(ValueError, match='robots'):
        made.image(url)
    assert url not in requested


def test_pages_on_the_permitted_path_still_obey_robots(monkeypatch):
    made, requested = fetcher([ENGINE['ispartaozelidare']], monkeypatch)
    with pytest.raises(ValueError, match='robots'):
        made.get(OZEL_PHOTO)
    assert OZEL_PHOTO not in requested


def test_without_the_recorded_permission_or_on_another_host_robots_wins(monkeypatch):
    unrecorded = {k: v for k, v in ENGINE['ispartaozelidare'].items() if k != 'photo_permission'}
    no_credit = {**ENGINE['ispartaozelidare'], 'photo_permission': {
        k: v for k, v in ENGINE['ispartaozelidare']['photo_permission'].items() if k != 'credit'}}
    renamed = {**ENGINE['ispartaozelidare'], 'id': 'isparta-belediye'}
    for source in (unrecorded, no_credit, renamed):
        assert photo_permission(source) is None
        made, _ = fetcher([source], monkeypatch)
        with pytest.raises(ValueError, match='robots'):
            made.image(OZEL_PHOTO)
    # The municipality uses the same platform and the same disallowed folder.
    city = {**ENGINE['isparta-belediye'], 'photo_permission': ENGINE['ispartaozelidare']['photo_permission']}
    assert photo_permission(city) is None
    made, _ = fetcher([city, ENGINE['ispartaozelidare']], monkeypatch)
    with pytest.raises(ValueError, match='robots'):
        made.image('https://www.isparta.bel.tr/kurumlar/isparta.bel.tr/Haber_icerikleri/2026/a.jpg')
    assert not photo_permitted('https://www.isparta.bel.tr/kurumlar/ispartaozelidare.gov.tr/Haber_icerikleri/a.jpg',
                               {'ispartaozelidare'})


def test_the_permission_record_names_its_grant_date_condition_and_credit():
    record = SOURCES['ispartaozelidare']['photo_permission']
    assert record['recorded_on'] == '2026-12-24'
    assert record['credit'] == 'Isparta İl Özel İdaresi'
    assert 'kaynak belirtilerek' in record['condition'].casefold()
    # 24 Dec 2026: the agency sources record their own permission and credit.
    assert {sid for sid, s in SOURCES.items() if 'photo_permission' in s} == {'ispartaozelidare', 'haberler-isparta', 'dha-isparta'}


def jpeg():
    raw = io.BytesIO()
    Image.new('RGB', (1024, 768), '#556677').save(raw, 'JPEG')
    return raw.getvalue()


@pytest.fixture
def store(tmp_path):
    with closing(Store(tmp_path / 'state.sqlite')) as opened:
        yield opened


def bound_post(store, tmp_path, monkeypatch, source):
    monkeypatch.setenv('SOURCE_PHOTOS_ENABLED', 'true')
    monkeypatch.setattr('news_engine.source_photos.validate_news_photo', lambda *args: None)
    store.upsert({'kind': 'news', 'category': 'news', 'source_id': 'ispartaozelidare', 'source_name': 'Isparta İl Özel İdaresi',
                  'url': OZEL_URL, 'sources': [OZEL_URL], 'title': OZEL_TITLE,
                  'description': 'Isparta İl Özel İdaresi ekipleri gece boyunca köy yollarında kar küreme çalışması yaptı.',
                  'published_at': '2026-12-13T00:00:00+03:00'}, '2026-12-13T12:00:00+03:00')
    item = store.items()[0]
    fake = Mock()
    fake.get.side_effect = lambda url: (OZEL_PAGE, url)
    fake.image.side_effect = lambda url: (jpeg(), url)
    photos = SourcePhotos(store, datetime(2026, 12, 13, 12, tzinfo=TZ), tmp_path / 'photos', [source], fetcher=fake)
    post = {'id': 'c' * 24, 'kind': 'news', 'status': 'prepared', 'item_id': item['id'], 'revision': item['revision']}
    assert photos.for_post(post, {item['id']: item})
    return photos, post


def test_a_permitted_photograph_always_carries_its_credit(store, tmp_path, monkeypatch):
    photos, post = bound_post(store, tmp_path, monkeypatch, ENGINE['ispartaozelidare'])
    assert json.loads(store.rows('SELECT payload FROM source_photos')[0]['payload'])['image_url'] == OZEL_PHOTO
    assert photos.required_credit(post) == photos.credit(post) == 'Isparta İl Özel İdaresi'
    caption = 'Kar küreme sürüyor.\n\nKaynak: Isparta İl Özel İdaresi\n' + OZEL_URL + '\n\n#isparta'
    assert 'Kaynak: Isparta İl Özel İdaresi\n' + OZEL_URL + '\nFotoğraf: Isparta İl Özel İdaresi\n\n#isparta' in \
        photo_credit_caption(caption, photos.credit(post))


def test_ordinary_own_photographs_carry_the_common_credit_line(store, tmp_path, monkeypatch):
    # 24 Dec 2026 ("Tüm kaynaklardan fotoğraf iznimiz var"): without its own
    # robots permission a source's photograph still carries its credit.
    source = {k: v for k, v in ENGINE['ispartaozelidare'].items() if k != 'photo_permission'}
    photos, post = bound_post(store, tmp_path, monkeypatch, source)
    assert photos.required_credit(post) == photos.credit(post) == 'Isparta İl Özel İdaresi'
    unnamed = {k: v for k, v in source.items() if k != 'photo_credit'}
    store.db.execute('DELETE FROM source_photos')
    photos, post = bound_post(store, tmp_path, monkeypatch, unnamed)
    assert photos.required_credit(post) is None


# --- Isparta İl MEB ------------------------------------------------------------

def test_meb_feed_lists_only_news_items_on_its_own_host_without_feed_dates():
    rows = listing_entries(MEB_RSS, SOURCES['isparta-meb'], AT, 4)
    assert [r['url'] for r in rows] == [MEB_URL, 'https://isparta.meb.gov.tr/www/kitaplarin-dunyasinda-gelecege-acilan-sayfalar/icerik/2986']
    assert rows[0]['title'] == MEB_TITLE and rows[1]['title'] == 'Kitapların Dünyasında Geleceğe Açılan Sayfalar'
    assert all(r['archive_date'] is None for r in rows)
    with pytest.raises(ValueError, match='feed'):
        listing_entries('<html><br>Bakım çalışması</html>', SOURCES['isparta-meb'], AT, 4)
    # A well-formed page without items gives no entry (research: entries_missing).
    assert listing_entries('<html><p>Bakım</p></html>', SOURCES['isparta-meb'], AT, 4) == []


def test_meb_article_is_dated_by_its_publication_stamp_and_reads_clean_text():
    item = research_item('isparta-meb', MEB_RSS, MEB_URL, meb_page())
    assert item['published_at'] == '2026-12-22T08:52:00+03:00' and item['published_time_known'] is True
    assert item['description'].startswith('İl Millî Eğitim Müdürlüğümüz koordinasyonunda')
    assert 'Güncelleme' not in item['description'] and 'Yayın' not in item['description']
    assert assess(dict(item), AT, CONFIG['venues'])['holds'] == []
    undated = research_item('isparta-meb', MEB_RSS, MEB_URL, meb_page(published=''))
    assert 'original_publication_date_missing' in assess(dict(undated), AT, CONFIG['venues'])['holds']


def test_meb_locality_needs_the_directorate_itself_and_no_other_city():
    # The sample headline names Eğirdir, a district; these cases use a neutral one.
    neutral = 'Öğretmen Akademileri Yeni Dönemde Sürüyor'
    own = research_item('isparta-meb', MEB_RSS, MEB_URL, meb_page())
    assert 'Isparta_locality_unconfirmed' not in assess({**own, 'title': neutral}, AT, CONFIG['venues'])['holds']
    other = research_item('isparta-meb', MEB_RSS, MEB_URL, meb_page(
        body='Bakanlığımızın yürüttüğü öğretmen akademileri programı ülke genelinde yeni dönemde de sürecek.'))
    assert 'Isparta_locality_unconfirmed' in assess({**other, 'title': neutral}, AT, CONFIG['venues'])['holds']
    away = research_item('isparta-meb', MEB_RSS, MEB_URL, meb_page(
        body='İl Millî Eğitim Müdürlüğümüz öğretmenleri Antalya’daki çalıştaya katılarak deneyimlerini paylaştı.'))
    assert 'Isparta_locality_unconfirmed' in assess({**away, 'title': neutral}, AT, CONFIG['venues'])['holds']


def test_meb_photos_are_its_own_and_need_no_robots_exception():
    item = research_item('isparta-meb', MEB_RSS, MEB_URL, meb_page())
    assert candidate_urls(meb_page(), MEB_URL, item, ENGINE['isparta-meb'])[0] == MEB_HERO
    assert photo_permission(ENGINE['isparta-meb']) is None
    record = SOURCES['isparta-meb']['access_permission']
    assert record['recorded_on'] == '2026-12-24' and 'IspartaOfficial' in record['scope']
