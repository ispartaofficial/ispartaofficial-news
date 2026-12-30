"""30 Dec 2026, owner: "tüm kodları baştan sona ... analiz et, eksik ve hataları düzelt".

Found by reading every source live and comparing what was held with why.
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from isparta.readers import TZ, article
from isparta.research import assess, reviewed_sources, undated_notice
from isparta.runtime import adapt, sources_for_engine
from isparta.scope_readers import listed_sessions
from news_engine.city_features import remaining
from news_engine.domain import local, sensitive
from news_engine.editor import verify
from news_engine.editorial_voice import neutral_body, neutral_terms, neutral_title, source_voice, without_subheadings
from news_engine.political import reason as political_reason
from news_engine.source_photos import CHROME, SourcePhotos, picture_url
from news_engine.store import Store

CONFIG = json.loads(Path('config/research-sources.json').read_text(encoding='utf-8'))
SOURCES = {s['id']: s for s in reviewed_sources(CONFIG)}
ENGINE = {s['id']: s for s in sources_for_engine(CONFIG)}
AT = datetime(2026, 12, 29, 22, tzinfo=TZ)


@pytest.mark.parametrize('text,held', [
    ('Üniversitenin Bilgisayar Mühendisliği Bölümü öğrencileri ödül aldı.', False),
    ('Yeni yol, mahalleyi ikiye böldü.', False), ('Herkes bu imkândan istifade edebilecek.', False),
    ('İddialı ekip sahaya çıktı.', False), ('Araştırma hücre ölümünü inceliyor.', False),
    ('Kuruyemiş seçiminde tazeliğe dikkat edilmeli.', False),
    ('Kazada bir kişi öldü.', True), ('Ölüm haberi ilçeyi üzdü.', True), ('Müdür istifa etti.', True),
    ('İddiaları reddetti.', True), ('Yerel seçim takvimi açıklandı.', True)])
def test_a_harmless_word_that_contains_a_sensitive_one_is_not_held(text, held):
    assert sensitive({'title': 'Yerel haber', 'description': text}) is held


def test_a_ceremonys_guest_list_is_not_politics_but_party_news_is():
    ceremony = {'kind': 'news', 'title': '29 Ekim coşkuyla kutlandı', 'url': 'https://example.org/a',
                'description': 'Törene Kaymakam, siyasi parti ilçe başkanları ve muhtarlar katıldı.'}
    assert not sensitive(ceremony) and political_reason(ceremony) is None
    talks = {**ceremony, 'title': 'Görüşme yapıldı', 'description': 'Siyasi parti temsilcileri ortak listeyi görüştü.'}
    assert sensitive(talks) and political_reason(talks) == 'political_review_required'
    headline = {**ceremony, 'title': 'Siyasi parti temsilcileri buluştu'}
    assert sensitive(headline) and political_reason(headline) == 'political_review_required'


@pytest.mark.parametrize('text,neutral', [
    ('Hasta yakınlarımıza ve sağlık çalışanlarımıza bilgi verildi.', 'Hasta yakınlarına ve sağlık çalışanlarına bilgi verildi.'),
    ('Öğrencilerimizin başarısı', 'Öğrencilerin başarısı'), ('ÖĞRENCİLERİMİZİN BAŞARISI', 'ÖĞRENCİLERİN BAŞARISI'),
    ('Tüm vatandaşlarımıza duyurulur', 'Tüm vatandaşlara duyurulur'),
    ('İlçemizde kar yağışı', 'İlçede kar yağışı')])
def test_institutional_possessives_become_neutral_turkish(text, neutral):
    assert neutral_terms(text) == neutral and not source_voice(neutral_terms(text))


@pytest.mark.parametrize('text', ['Hepimiz biriz.', 'Öğrencilerle buluştuk.', 'Kermeste emeğimiz var.'])
def test_a_first_person_claim_is_still_the_sources_voice(text):
    assert source_voice(neutral_terms(text))


def test_a_quotation_cut_by_the_excerpt_is_still_a_quotation():
    cut = 'Başkan projeyi anlattı. Başkan, “Bu projeyi hep birlikte tamamlayacağız, şehrimize…'
    assert not source_voice(cut) and 'Kaynak açıklamasında' not in neutral_body(cut)
    # An opening mark that is never closed in a complete text hides nothing.
    assert source_voice('Başkan “projeyi anlattı. Biz de katıldık.')


def test_a_ticketed_plays_plot_is_fiction():
    play = {'kind': 'event', 'category': 'theatre', 'title': 'Suç ve Ceza', 'description': 'Bir cinayetin ardından mahkeme.',
            'url': 'https://biletinial.com/tr-tr/tiyatro/suc-ve-ceza'}
    assert not sensitive(play)
    assert sensitive({**play, 'url': 'https://example.org/oyun'}) and sensitive({**play, 'kind': 'news'})


def test_the_panel_counts_the_city_series_entries_left(tmp_path):
    store = Store(tmp_path / 's.sqlite')
    try:
        bank = {'entries': [{'id': 'a-1', 'format': 'feed'}, {'id': 'b-1', 'format': 'story'}, {'id': 'b-2', 'format': 'story'}]}
        assert remaining(store, bank) == {'feed': 1, 'story': 2}
        store.db.execute("INSERT INTO city_features VALUES('b-1','story','2026-12-14','published','2026-12-14T20:30:00+03:00','1','2')")
        assert remaining(store, bank) == {'feed': 1, 'story': 1}
    finally:
        store.close()


def davraz(title, body, section='Isparta'):
    html = f'''<html><head><meta property="article:published_time" content="2026-12-29T10:54:00+03:00">
<script type="application/ld+json">{{"@type":"NewsArticle","articleSection":"{section}"}}</script></head>
<body><h1>{title}</h1><div class="detay"><p>{body}</p></div></body></html>'''
    return assess(article(html, 'https://www.davrazhaber.com.tr/haber-yaya-gecidi-1.html', SOURCES['davrazhaber']), AT, [])


STREET = 'Cumhuriyet Caddesi’ne kurulan ışıklı yaya geçidi sistemi yayaların güvenliğini artırmak için hizmete alındı.'


def test_a_local_papers_own_section_proves_a_street_story_end_to_end():
    item = davraz('Işıklı yaya geçidi kuruldu', STREET)
    assert item['holds'] == [] and item['publisher_locality'] is True
    assert verify(adapt(item), ENGINE['davrazhaber'], AT) is None


@pytest.mark.parametrize('body,section', [
    (STREET, 'Gündem'), (STREET + ' Benzeri Konya’da da var.', 'Isparta'),
    (STREET + ' Türkiye genelinde yaygınlaşıyor.', 'Isparta'), (STREET + ' Bakanlık duyurdu.', 'Isparta')])
def test_the_section_label_alone_never_covers_another_place_or_a_national_story(body, section):
    assert 'Isparta_locality_unconfirmed' in davraz('Işıklı yaya geçidi kuruldu', body, section)['holds']


def test_the_citys_own_institutions_are_local_unless_the_story_is_elsewhere():
    assert local('YÖK’ün 2026 Raporunda SDÜ’den Türkiye Birinciliği') and local('Davraz’da kar kalınlığı')
    assert davraz('SDÜ 8 alanda ilk 20’de', 'SDÜ sekiz alanda Türkiye’nin ilk yirmi üniversitesi arasına girdi.', 'Gündem')['holds'] == []
    assert 'Isparta_locality_unconfirmed' in davraz('SDÜ ödül aldı', 'SDÜ öğrencileri Ankara’da düzenlenen yarışmada derece aldı.', 'Gündem')['holds']


@pytest.mark.parametrize('title,body,held', [
    ('SDÜ ile iş birliği protokolü', 'Protokol imzalandı; geçen yıl atölyeler düzenlenmişti.', False),
    ('Öğrenciler etkinlikte buluştu', 'Program sona erdi.', True),
    ('SDÜ ile iş birliği protokolü', 'Atölyeler ocak ayında düzenlenecek.', True),
    ('Yeni hizmet', 'Başvurular ay sonuna kadar alınıyor.', True)])
def test_a_past_report_that_mentions_an_event_is_not_an_undated_notice(title, body, held):
    assert undated_notice(title, body) is held


def test_a_long_tour_keeps_only_its_isparta_session():
    def event(n, city):
        return {'@type': 'Event', 'name': 'Kuyucaklı Yusuf', 'startDate': f'2027-01-{n % 28 + 1:02d}T19:00:00+03:00',
                'eventStatus': 'EventScheduled', 'location': {'name': 'Salon', 'address': {'addressRegion': city}}}
    events = [event(n, 'İzmir') for n in range(45)] + [event(16, 'Isparta')]
    html = '<h1>Kuyucaklı Yusuf</h1><script type="application/ld+json">' + json.dumps(events) + '</script>'
    found = listed_sessions(html, 'https://biletinial.com/tr-tr/tiyatro/kuyucakli-yusuf-sirius', SOURCES['biletinial-isparta-sahne'])
    assert [i['start'][:10] for i in found] == ['2027-01-17']


NEW = ('ispartamanset', 'yalvachaber', 'yenisarbademli-belediye')


def test_new_sources_lend_their_photographs_once_permission_is_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv('SOURCE_PHOTOS_ENABLED', 'true')
    assert not any('photos_pending_permission' in SOURCES[sid] for sid in NEW)
    assert [ENGINE[sid]['photo_credit'] for sid in NEW] == ['Isparta Manşet', 'Yalvaç Haber', 'Yenişarbademli Belediyesi']
    assert not ENGINE['ispartamanset']['reviewed_local_scope'] and not ENGINE['yalvachaber']['reviewed_local_scope']
    store = Store(tmp_path / 's.sqlite')
    try:
        photos = SourcePhotos(store, AT, tmp_path, list(ENGINE.values()))
        assert set(NEW) <= set(photos.sources)
        # The rule for the next new source.
        waiting = [{**s, 'photos_pending_permission': True} if s['id'] in NEW else s for s in ENGINE.values()]
        photos = SourcePhotos(store, AT, tmp_path, waiting)
        assert not set(NEW) & set(photos.sources) and 'kanal32' in photos.sources
    finally:
        store.close()


MANSET = 'https://www.ispartamanset.com/egirdir-de-bozulan-yollar-yenileniyor'


def manset_page(gallery=''):
    return f'''<html><head><meta property="article:published_time" content="2026-12-29T14:00:00+03:00">
<meta property="og:image" content="http://ispartamanset.com/uploads/kapak.webp"></head><body>
<article class="article"><h1>Eğirdir’de bozulan yollar yenileniyor</h1><img src="/uploads/kapak.webp">
<section class="isparta-article"><div class="article-body" id="article-text"><p>Eğirdir Belediyesi ekipleri mahalle
yollarında greyder çalışması yaptı ve bozulan yolları yeniledi.</p></div></section>{gallery}
<a class="next-story-bar" href="/baska"><img src="/uploads/baska.webp"></a></article></body></html>'''


GALLERY = ('<div class="article-photo-gallery"><button><img src="/uploads/bir.webp"></button>'
           '<button><img src="/uploads/iki.webp"></button><button><img src="/uploads/uc.webp"></button></div>')


def test_isparta_mansets_own_gallery_comes_before_its_lettered_cover():
    from isparta.readers import article
    from news_engine.source_photos import candidate_urls
    source = ENGINE['ispartamanset']
    item = article(manset_page(), MANSET, SOURCES['ispartamanset'])
    names = lambda html: [url.rsplit('/', 1)[-1] for url in candidate_urls(html, MANSET, item, source)]
    assert names(manset_page(GALLERY)) == ['bir.webp', 'iki.webp'] and names(manset_page()) == ['kapak.webp']


@pytest.mark.parametrize('lettered', [True, False])
def test_a_lettered_cover_waits_and_is_not_read_again_in_the_next_run(tmp_path, monkeypatch, lettered):
    import io
    from unittest.mock import Mock
    from PIL import Image
    from isparta.readers import article
    from news_engine.visual_match import MatchRejected
    monkeypatch.setenv('SOURCE_PHOTOS_ENABLED', 'true')
    check = Mock(side_effect=MatchRejected('Headline graphic') if lettered else None)
    monkeypatch.setattr('news_engine.source_photos.validate_news_photo', check)
    raw = io.BytesIO(); Image.effect_noise((900, 506), 60).convert('RGB').save(raw, format='JPEG')
    fetcher = Mock(); fetcher.get.return_value = (manset_page(), MANSET)
    fetcher.image.side_effect = lambda url: (raw.getvalue(), url)
    store = Store(tmp_path / 's.sqlite')
    try:
        row = {**article(manset_page(), MANSET, SOURCES['ispartamanset']), 'source_name': 'Isparta Manşet', 'category': 'news'}
        store.upsert(row, AT.isoformat())
        item, = store.items()
        read = lambda at: SourcePhotos(store, at, tmp_path / 'p', list(ENGINE.values()), fetcher=fetcher).article_image(item)
        assert bool(read(AT)) is not lettered
        assert [call.args[1] for call in check.call_args_list] == ['article_photo']
        if lettered:
            read(AT + timedelta(minutes=30))
            assert fetcher.image.call_count == 1
    finally:
        store.close()


def test_generated_pictures_are_skipped_and_own_http_addresses_read_over_https():
    assert CHROME.search('/uploads/Gemini_Generated_Image_x.png') and not CHROME.search('/uploads/yaya-gecidi.jpg')
    page = 'https://www.ispartamanset.com/haber'
    assert picture_url(page, 'http://ispartamanset.com/uploads/a.webp') == 'https://www.ispartamanset.com/uploads/a.webp'
    assert picture_url(page, 'http://example.org/a.webp') == 'http://example.org/a.webp'


def test_the_municipalitys_page_without_paragraph_tags_still_has_its_text():
    assert SOURCES['isparta-belediye']['body_text_fallback'] is True


def test_a_camera_original_is_reduced_instead_of_refused():
    import io
    from PIL import Image
    from news_engine.collect import MAX_BYTES, MAX_PICTURE_BYTES
    from news_engine.source_photos import cleaned_photo
    assert MAX_BYTES == 2_000_000 < 8_093_500 < MAX_PICTURE_BYTES
    raw = io.BytesIO()
    Image.effect_noise((4800, 3200), 60).convert('RGB').save(raw, format='JPEG', quality=80)
    assert len(raw.getvalue()) > MAX_BYTES
    with Image.open(io.BytesIO(cleaned_photo(raw.getvalue()))) as image:
        assert image.size == (768, 512) and image.format == 'JPEG' and not image.getexif()


# 30 Dec 2026: real stored stories of both cities.
@pytest.mark.parametrize('text,expected', [
    ('SDÜ dikkat çekti. DEZAVANTAJLI GRUPLARA YÖNELİK FAALİYETLERDE TÜRKİYE BİRİNCİSİ SDÜ, dezavantajlı gruplara ulaştı.',
     'SDÜ dikkat çekti. SDÜ, dezavantajlı gruplara ulaştı.'),
    ('Dikkatli olunması istendi. SÜRÜCÜLERİN TEDBİRLİ OLMASI İSTENDİ Özellikle Antalya yönünde hız düşürülmeli.',
     'Dikkatli olunması istendi. Özellikle Antalya yönünde hız düşürülmeli.'),
    ('Şampiyon oldular. FİNALLERDE RAKİPLERİNE ŞANS TANIMADILAR 65 kilo finalinde Cansu Aksoy kazandı.',
     'Şampiyon oldular. 65 kilo finalinde Cansu Aksoy kazandı.'),
    ('Fuar gezildi. ÇİFTÇİLERLE TEK TEK İLGİLENDİ IYAŞ Tarım Genel Müdürü konuştu.',
     'Fuar gezildi. IYAŞ Tarım Genel Müdürü konuştu.')])
def test_page_subheading_leaves_the_prose(text, expected):
    assert neutral_body(text) == expected


@pytest.mark.parametrize('text', [
    'Ziyaret yapıldı. KARŞILIKLI SAYGI VE DİYALOG VURGUSU HİZMET-İŞ Sendikası Başkanı konuştu.',
    'Şenlik sona erdi. ÇİFTÇİLERLE TEK TEK İLGİLENDİ XYZ Tarım bölümü sorumlusu konuştu.',
    'Fuar duyuruldu. FUAR İÇİN GERİ SAYIM BAŞLADI 23, 24 ve 25 Ekim 2026 günlerinde açık.',
    'Sergi açıldı. ANADOLU KÜLTÜR VE SANAT EVİ kapılarını açtı.',
    'Konuk belli oldu. PROF. DR. AYŞE YILMAZ Isparta’da konuşacak.',
    'Pankartta “Yeter. ARTIK BU YOL HEMEN YAPILSIN Diyoruz” yazdı.',
    'Aranıyor. GÖREN, BULAN OLURSA ACİLEN **Numaraya ulaşsın.'])
def test_uncertain_capitals_are_left_as_written(text):
    assert without_subheadings(text) == text


def test_a_demand_in_a_headline_is_shown_as_the_source_s_words():
    title = 'CUMHURİYET CADDESİ’NİN YENİLENEN YÜZÜ BİNA CEPHELERİYLE TAMAMLANMALIDIR'
    assert neutral_title(title) == 'Kaynak başlığı: “' + title + '”'
    for plain in ('Başkan: Erişim engellenmeli', '“Perakende Yasası Artık Çıkarılmalı”', 'Yeni okulun temeli',
                  'Isparta’nın yeni ilçe adayı Elmalı', 'Cumhuriyet Caddesi yenilendi'):
        assert neutral_title(plain) == plain
