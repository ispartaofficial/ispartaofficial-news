"""24 Dec 2026: agency reports join the Isparta registry.

The owner's words in the office chat (24 Dec 2026): "İzin aldım dha dan sorun
yok. Isparta ve Seferihisar için takip e al bunları", "Evet izin fotoğrafları da
kullanmayı kapsıyor", "Diğerlerinden de izin aldım", "Tüm kaynaklardan fotoğraf
iznimiz var". Haberler.com and Sondakika.com print the DHA, İHA and AA reports
under the agency's name; DHA itself publishes an Isparta page.

- 40 registry records at most: Haberler.com and Sondakika.com share one record,
  and the two Biletinial lists now share one (each still read as before).
- Only agency-signed re-publications are taken.
- One agency report from several sites goes out once.
- Photographs: only each publisher's own image host and article-photo path,
  always with its credit line.

Fixtures keep the real pages' structure (checked 24 Dec 2026) with short text.
"""
import json
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from isparta.readers import TZ, article
from isparta.research import assess, reviewed_sources
from isparta.runtime import PRESS, sources_for_engine
from isparta.scope_readers import archive_article, listing_entries
from news_engine.collect import photo_permission, photo_permitted
from news_engine.domain import digest, parse_date
from news_engine.media_caption import missing_required_credit, photo_credit_caption
from news_engine.publication_policy import duplicate_reason
from news_engine.same_story import same_report
from news_engine.source_photo_data import approved_image_url, delivery_sources
from news_engine.source_photos import candidate_urls
from news_engine.store import Store

CONFIG = json.loads((Path(__file__).parents[1] / 'config/research-sources.json').read_text(encoding='utf8'))
RECORDS = {s['id']: s for s in CONFIG['sources']}
SOURCES = {s['id']: s for s in reviewed_sources(CONFIG)}
ENGINE = {s['id']: s for s in sources_for_engine(CONFIG)}
AT = datetime(2026, 12, 24, 16, 0, tzinfo=TZ)

HAB_URL = 'https://www.haberler.com/guncel/yalvac-ta-mandalina-yapraklarindan-cikan-akdeniz-20557508-haberi/'
HAB_TITLE = "Yalvaç'ta mandalina poşetinden bukalemun çıktı! Türünü kızı internetten buldu"
HAB_PHOTO = 'https://foto.haberler.com/haber/2026/12/24/yalvac-ta-mandalina-yapraklarindan-cikan-akdeniz-20557508_7320_amp.jpg'
SK_URL = 'https://www.sondakika.com/guncel/haber-isparta-da-mandalina-posetinden-cikan-bukalemun-20557509/'
SK_TITLE = "Isparta'da pazar alışverişinden bukalemun yavrusu çıktı, ekipler koruma altına aldı"
SK_PHOTO = 'https://foto.sondakika.com/crop/740x0/webp/haber/2026/12/24/yalvac-ta-mandalina-yapraklarindan-cikan-akdeniz-20557508_7320_sd.jpg'
DHA_URL = 'https://www.dha.com.tr/yerel-haberler/isparta/pazardan-mandalina-aldi-yapraklarinin-arasinda-3006324'
DHA_TITLE = 'Pazardan mandalina aldı, yapraklarının arasından bukalemun yavrusu çıktı'
DHA_PHOTO = 'https://image.dha.com.tr/i/dha/75/0x410/6b2cf0dadd42c6a78c7c528b.jpg'
AKD_TITLE = 'Mandalina Poşetinden Davetsiz Misafir: Yalvaç’ta Bukalemun Şaşkınlığı'

# One agency text (short, written for this test) as each site prints it.
REPORT = ("Isparta'nın Yalvaç ilçesinde pazardan alınan mandalinaların yaprakları arasından çıkan bukalemun "
          "yavrusu, Doğa Koruma ve Milli Parklar ekibine teslim edildi. Poşetleri boşaltan Özgür Kelemci, "
          "kızının internetteki araştırmasıyla hayvanın nesli tükenmekte olan Akdeniz bukalemunu olduğunu öğrendi. "
          "Şarkikaraağaç ilçe müdürlüğünden gelen ekip, yavruyu koruma altına aldı.")
DHA_REPORT = "Nurettin ARKAN/ISPARTA, (DHA)- " + REPORT.replace('Poşetleri boşaltan', 'Alışveriş poşetlerini boşaltan')
REWRITE = ("Yalvaç'ta manavlık yapan bir aile, Adana'dan getirdiği mandalina kasalarında minik bir bukalemun buldu. "
           "Aile bir hafta boyunca hayvanı teslim edecek kurum aradı; sonunda doğa koruma ekipleri yavruyu teslim aldı.")


def hab_page(author='Demirören Haber Ajansı', title=HAB_TITLE):
    return f'''<html><head><link rel="canonical" href="{HAB_URL}">
<meta name="datePublished" content="2026-12-24T13:15:33+0300">
<meta name="articleAuthor" content="{author}">
<meta property="og:image" content="{HAB_PHOTO}">
<meta property="article:published_time" content="2026-12-24T13:15:33+03:00"></head><body>
<main><div class="new3detail-left"><article class="pslyh"><div class="news-icerik"><div id="news"><h1>{title}</h1>
<figure class="new3video-thumbnail-container"><img src="{HAB_PHOTO}" alt="{title}"></figure>
<div class="detay" id="icerikAlani"><p>{REPORT}</p>
<p><img src="https://foto.haberler.com/haber/2026/12/24/yalvac-ta-mandalina-yapraklarindan-cikan-akde-2-20557508_o.jpg"></p>
<p>Kelemci, yavrunun neredeyse hiçbir şey yemediğini ve yetkilileri aradıklarını anlattı.</p></div>
<div class="editorSade">Kaynak: {author}</div></div></div></article></div>
<div id="detaySag"><a href="https://www.haberler.com/manset/baska-haber-20556256-haberi/">
<img src="https://foto.haberler.com/manset/2026/12/24/atki-bere-eldiven_20556256_53.jpg"></a></div></main></body></html>'''


def sk_page():
    return f'''<html><head><link rel="canonical" href="{SK_URL}">
<meta name="datePublished" content="2026-12-24T13:16:33+0300"><meta name="articleAuthor" content="DHA">
<meta property="og:image" content="https://foto.sondakika.com/crop/1210x0/haber/2026/12/24/yalvac-ta-mandalina-yapraklarindan-cikan-akdeniz-20557508_7320_sd.jpg">
<meta property="article:published_time" content="2026-12-24T13:16:33+03:00"></head><body>
<main><article class="detail-content" id="section"><div class="news-detail-container"><div class="left-block">
<h1 class="haber_baslik">{SK_TITLE}</h1>
<div class="haberResim"><img src="{SK_PHOTO}" alt="{SK_TITLE}"></div>
<div class="wrapper detay-v3_3 haber_metni"><p>{REPORT}</p></div><div class="haberkaynak">Kaynak: DHA</div></div>
<div class="right-block"><div class="news-item"><a href="https://www.sondakika.com/ekonomi/haber-baska-20557237/">
<div class="img-wrapper"><img src="https://foto.sondakika.com/crop/290x141/webp/manset/2026/12/24/baska_20557237_53.jpg"></div></a></div></div>
</div></article></main></body></html>'''


DHA_LISTING = f'''<div class="cat-slider"><a class="cat-slider__link" href="/yerel-haberler/isparta/pazardan-mandalina-aldi-yapraklarinin-arasinda-3006324">{DHA_TITLE}</a>
<a class="cat-slider__link" href="/yerel-haberler/isparta/egirdir/gaziler-bir-araya-geldi-3005189">Gaziler bir araya geldi</a>
<a href="/gundem/baska-bir-haber-3002844">Başka bir il</a><a href="https://www.dha.com.tr/isparta-haber/">Isparta</a></div>'''


def dha_page(published='2026-12-24T13:12:34+03:00', modified='2026-12-24T13:12:34+03:00'):
    ld = json.dumps({'@context': 'http://schema.org', '@type': 'NewsArticle', 'headline': DHA_TITLE,
                     'datePublished': published, 'dateModified': modified}, ensure_ascii=False)
    return f'''<html><head><link rel="canonical" href="file:///yerel-haberler/isparta/pazardan-mandalina-aldi-yapraklarinin-arasinda-3006324">
<meta property="og:image" content="https://image.dha.com.tr/i/dha/75/0x0/6b2cf0dadd42c6a78c7c528b.jpg">
<script type="application/ld+json">{ld}</script></head><body>
<article class="nd-article-container"><div class="container nd-article-content"><div class="row nd-main-row"><div class="nd-column">
<h1 class="nd-article__title">{DHA_TITLE}</h1>
<div class="row nd-article__img-wrapper"><div class="nd-article__spot-img"><img src="{DHA_PHOTO}" alt="{DHA_TITLE}"></div></div>
<div class="nd-article__content"><div class="nd-content-column"><p>{DHA_REPORT}</p><p>FOTOĞRAFLI</p></div></div>
<time datetime="{modified}">Son Güncellenme: 24.12.2026 - 13:12</time></div></div></div>
<div class="row hidden-md-down"><div class="main-card"><a class="main-card__link" href="/gundem/kastamonuda-kaza-3006100">
<figure><img src="https://image.dha.com.tr/i/dha/75/0x350/6b2cef716f036c381e545984.jpg" alt="Kastamonu"></figure></a></div></div>
</article><img src="https://static.dha.com.tr/images/dha/dha-logo.png"></body></html>'''


# --- Registry --------------------------------------------------------------------

def test_the_registry_stays_at_forty_records_and_every_source_is_still_read():
    enabled = [s for s in CONFIG['sources'] if s.get('research_enabled')]
    assert len(enabled) == 40
    assert [m['id'] for m in RECORDS['haberler-isparta']['members']] == ['sondakika-isparta']
    assert [m['id'] for m in RECORDS['biletinial-isparta']['members']] == ['biletinial-isparta-sahne']
    # 30 Dec 2026: three sources joined as members (test_night_review_2026_12_30.py).
    assert len(SOURCES) == 45 and {'haberler-isparta', 'sondakika-isparta', 'dha-isparta',
                                   'biletinial-isparta', 'biletinial-isparta-sahne'} <= set(SOURCES)
    # The merged theatre list is read as before the merge (29 Dec 2026: up to 40 shows).
    stage = SOURCES['biletinial-isparta-sahne']
    assert (stage['url'], stage['reader'], stage['detail_path'], stage['event_category'], stage['max_details']) == (
        'https://biletinial.com/tr-tr/tiyatro/isparta', 'listed_sessions', '/tr-tr/tiyatro/(?!isparta$)[a-z0-9-]+', 'theatre', 40)
    assert 'members' not in SOURCES['biletinial-isparta'] and ENGINE['sondakika-isparta']['url'] == 'https://www.sondakika.com/isparta/'
    assert {'haberler-isparta', 'sondakika-isparta', 'dha-isparta'} <= set(PRESS)


@pytest.mark.parametrize('broken', [
    lambda r: r['members'].append({'id': 'bomba32', 'name': 'x', 'url': 'https://example.org/'}),   # duplicate id
    lambda r: r['members'].append({'id': 'x', 'name': 'x'}),                                          # no url
    lambda r: r['members'].append({'id': 'x', 'name': 'x', 'url': 'http://example.org/'}),            # not https
    lambda r: r['members'].extend({'id': f'm{i}', 'name': 'm', 'url': 'https://example.org/'} for i in range(3)),
])
def test_members_are_reviewed_like_records(broken):
    config = deepcopy(CONFIG)
    broken(next(s for s in config['sources'] if s['id'] == 'haberler-isparta'))
    with pytest.raises(ValueError, match='Reviewed'):
        reviewed_sources(config)


def test_a_forty_first_record_is_still_refused():
    config = deepcopy(CONFIG)
    config['sources'].append(dict(RECORDS['dha-isparta'], id='dha-extra'))
    with pytest.raises(ValueError, match='Reviewed unique source registry'):
        reviewed_sources(config)


def test_dha_permission_is_recorded_in_the_owners_words():
    record = RECORDS['dha-isparta']['access_permission']
    assert record['recorded_on'] == '2026-12-24' and record['granted_by'].startswith('Sahip')
    assert 'İzin aldım dha dan sorun yok' in record['owner_statement']
    assert 'Evet izin fotoğrafları da kullanmayı kapsıyor' in record['owner_statement']
    assert 'IspartaOfficial' in record['scope']


# --- Readers -----------------------------------------------------------------------

def test_haberler_reads_an_agency_signed_report_and_names_the_agency():
    item = article(hab_page(), HAB_URL, SOURCES['haberler-isparta'])
    assert item['title'] == HAB_TITLE and item['published_at'] == '2026-12-24T13:15:33+03:00'
    assert item['source_agency'] == 'demirören haber ajansi' and item['parser_holds'] == []
    assert assess(dict(item), AT, CONFIG['venues'])['holds'] == []


@pytest.mark.parametrize('author,agency', [('DHA', 'dha'), ('İhlas Haber Ajansı', 'ihlas haber ajansi'),
                                           ('Anadolu Ajansı', 'anadolu ajansi'), ('İHA', 'iha')])
def test_each_agency_name_is_recognised(author, agency):
    assert article(hab_page(author), HAB_URL, SOURCES['haberler-isparta'])['source_agency'] == agency


@pytest.mark.parametrize('author', ['Osman DEMİR', '', 'Haberler.com'])
def test_the_publishers_own_staff_pieces_are_not_taken(author):
    item = article(hab_page(author), HAB_URL, SOURCES['haberler-isparta'])
    assert 'agency_byline_missing' in item['parser_holds']
    assert not assess(dict(item), AT, CONFIG['venues'])['eligible_for_drafting']


def test_sondakika_member_reads_with_its_own_fields():
    item = article(sk_page(), SK_URL, SOURCES['sondakika-isparta'])
    assert item['source_id'] == 'sondakika-isparta' and item['title'] == SK_TITLE
    assert item['published_at'] == '2026-12-24T13:16:33+03:00' and item['source_agency'] == 'dha'


def dha_item(page=None):
    source = SOURCES['dha-isparta']
    entry = next(e for e in listing_entries(DHA_LISTING, source, AT, 6) if e['url'] == DHA_URL)
    return archive_article(page or dha_page(), DHA_URL, source, entry)


def test_dha_listing_takes_only_its_isparta_stories():
    rows = listing_entries(DHA_LISTING, SOURCES['dha-isparta'], AT, 6)
    assert [r['url'] for r in rows] == [DHA_URL, 'https://www.dha.com.tr/yerel-haberler/isparta/egirdir/gaziler-bir-araya-geldi-3005189']
    assert not any(r['archive_date_conflict'] for r in rows)


def test_dha_is_dated_by_its_schema_publication_time_never_the_update():
    item = dha_item()
    assert item['published_at'] == '2026-12-24T13:12:34+03:00' and item['published_time_known']
    assert item['parser_holds'] == [] and item['description'].startswith('Nurettin ARKAN/ISPARTA, (DHA)')
    later = dha_item(dha_page(published='2026-12-20T09:00:00.120+03:00', modified='2026-12-24T13:12:34+03:00'))
    assert later['published_at'] == '2026-12-20T09:00:00+03:00'
    assert 'news_older_than_48h' in assess(dict(later), AT, CONFIG['venues'])['holds']
    undated = dha_item(dha_page(published=''))
    assert 'original_publication_date_missing' in assess(dict(undated), AT, CONFIG['venues'])['holds']


def test_a_national_dha_report_without_isparta_is_held():
    page = dha_page().replace(DHA_REPORT, 'Kastamonu’da otomobil ile TIR çarpıştı, sürücü yaralandı ve hastaneye kaldırıldı.')
    item = dha_item(page)
    assert 'Isparta_locality_unconfirmed' in assess({**item, 'title': 'Otomobil ile TIR çarpıştı'}, AT, CONFIG['venues'])['holds']


# --- Photographs -----------------------------------------------------------------

def test_each_publishers_own_photo_path_is_permitted_with_its_credit():
    for sid, photo, credit in (('haberler-isparta', HAB_PHOTO, 'Haberler.com'),
                               ('sondakika-isparta', SK_PHOTO, 'Sondakika.com'),
                               ('dha-isparta', DHA_PHOTO, 'DHA')):
        page = ENGINE[sid]['url']
        assert approved_image_url(sid, page, photo) and photo_permitted(photo, {sid})
        assert photo_permission(ENGINE[sid])['credit'] == credit
    unnumbered = 'https://foto.sondakika.com/crop/740x0/webp/haber/2026/12/20/imren-alacatispor-seferihisar-da-1-0-kazanara-20544713_sd.jpg'
    assert approved_image_url('sondakika-isparta', ENGINE['sondakika-isparta']['url'], unnumbered)
    assert photo_permitted(unnumbered, {'sondakika-isparta'})


@pytest.mark.parametrize('sid,url', [
    ('haberler-isparta', 'https://foto.haberler.com/manset/2026/12/24/atki-bere-eldiven_20556256_53.jpg'),  # other story card
    ('haberler-isparta', 'https://foto.haberler.com/crop/32x32/genel/uyeler/icon-user.jpg'),                 # icon
    ('haberler-isparta', HAB_PHOTO + '?w=1'),
    ('haberler-isparta', SK_PHOTO),                                                                           # sister site's host
    ('sondakika-isparta', 'https://foto.sondakika.com/crop/290x141/webp/manset/2026/12/24/baska_20557237_53.jpg'),
    ('sondakika-isparta', HAB_PHOTO),
    ('sondakika-isparta', 'https://www.sondakika.com/static/video-replay-2.png'),                           # page host icon
    ('haberler-isparta', 'https://www.haberler.com/static/img/logo.png'),
    ('dha-isparta', 'https://static.dha.com.tr/images/dha/dha-logo.png'),
    ('dha-isparta', 'https://image.dha.com.tr/i/milliyet/75/0x0/6b2cf0dadd42c6a78c7c528b.jpg'),             # other tenant
    ('dha-isparta', 'https://image.dha.com.tr/i/dha/75/0x0/../6b2cf0dadd42c6a78c7c528b.jpg'),
    ('dha-isparta', 'https://s.milimaj.com/i/dha/75/0x0/6b2cf0dadd42c6a78c7c528b.jpg'),
    ('bomba32', DHA_PHOTO),                                                                                    # another source
])
def test_other_paths_hosts_and_sources_stay_closed(sid, url):
    assert not approved_image_url(sid, ENGINE[sid]['url'], url) or not photo_permitted(url, {sid})


def test_only_dhas_missing_image_robots_file_is_read_as_no_rules():
    cdns = {urlsplit(row['url']).hostname: row for row in delivery_sources(ENGINE)}
    assert cdns['image.dha.com.tr']['allow_missing_robots'] is True
    assert cdns['foto.haberler.com']['allow_missing_robots'] is False
    assert cdns['foto.sondakika.com']['allow_missing_robots'] is False


def test_the_article_photograph_is_chosen_from_this_story_only():
    hab = article(hab_page(), HAB_URL, SOURCES['haberler-isparta'])
    assert candidate_urls(hab_page(), HAB_URL, hab, ENGINE['haberler-isparta']) == [HAB_PHOTO]
    sk = article(sk_page(), SK_URL, SOURCES['sondakika-isparta'])
    assert candidate_urls(sk_page(), SK_URL, sk, ENGINE['sondakika-isparta'])[0] == SK_PHOTO
    # DHA prints a file:// canonical; the hero is chosen, never the Kastamonu card.
    dha = dha_item()
    assert candidate_urls(dha_page(), DHA_URL, dha, ENGINE['dha-isparta']) == [DHA_PHOTO]
    with pytest.raises(ValueError, match='canonical'):
        candidate_urls(dha_page().replace('file:///yerel-haberler', 'https://www.dha.com.tr/yerel-haberler/baska'),
                       DHA_URL, dha, ENGINE['dha-isparta'])


def test_a_card_without_the_credit_line_waits():
    caption = 'Bukalemun koruma altında.\n\nKaynak: DHA\n' + DHA_URL + '\n\n#isparta'
    credited = photo_credit_caption(caption, 'DHA')
    assert '\nFotoğraf: DHA\n' in credited and not missing_required_credit(credited, 'DHA')
    assert missing_required_credit(caption, 'DHA')
    # No source footer to attach the line to: the caption stays without it, so the card waits.
    bare = 'Bukalemun koruma altında.\n\n#isparta'
    assert missing_required_credit(photo_credit_caption(bare, 'DHA'), 'DHA')
    assert not missing_required_credit(bare, None)


# --- One report, one card ----------------------------------------------------------

FILLER = [
    ('Isparta Belediyesi kış hazırlıklarını tamamladı', 'Belediye ekipleri tuzlama araçlarını ve iş makinelerini kar mesaisine hazırladı.'),
    ('Eğirdir Gölü kıyısında temizlik yapıldı', 'Gönüllüler göl kıyısında plastik atıkları topladı ve geri dönüşüme gönderdi.'),
    ('Davraz’da sezon hazırlığı sürüyor', 'Kayak merkezinde pistler yapay karla hazırlanıyor, teleferik bakımı tamamlandı.'),
    ('SDÜ’de kariyer günleri başladı', 'Üniversite öğrencileri firmalarla buluştu ve staj olanaklarını öğrendi.'),
    ('Senirkent’te kilit parke çalışması', 'Belediye mahalle aralarındaki sokaklarda kilit parke taşı döşüyor.'),
    ('Isparta’da kitap fuarı açıldı', 'Fuarda yayınevleri ve yazarlar okurlarla buluştu, imza günleri düzenlendi.'),
    ('Gelendost’ta çiftçilere fide dağıtıldı', 'İlçe tarım müdürlüğü üreticilere sertifikalı fide ve gübre desteği verdi.'),
    ('Isparta 32 Spor sahasında berabere kaldı', 'Yeşil pembeli ekip ligin on altıncı haftasında rakibiyle golsüz berabere kaldı.'),
]


def news_item(source_id, title, description, minutes=0, url=None):
    url = url or f'https://example.org/{source_id}/{digest(title)[:8]}'
    return {'kind': 'news', 'category': 'news', 'source_id': source_id, 'source_name': source_id, 'url': url,
            'sources': [url], 'title': title, 'description': description,
            'published_at': (AT - timedelta(hours=3) + timedelta(minutes=minutes)).isoformat()}


def with_ids(rows):
    return [dict(row, id=digest(row['url'])[:24]) for row in rows]


def corpus(*extra):
    return with_ids([news_item('bomba32', t, d, i) for i, (t, d) in enumerate(FILLER)] + list(extra))


def test_the_same_agency_report_from_three_sites_is_one_story():
    hab, sk, dha = (news_item('haberler-isparta', HAB_TITLE, REPORT, 0, HAB_URL),
                    news_item('sondakika-isparta', SK_TITLE, REPORT, 1, SK_URL),
                    news_item('dha-isparta', DHA_TITLE, DHA_REPORT, -3, DHA_URL))
    items = corpus(hab, sk, dha)
    hab, sk, dha = items[-3:]
    assert same_report(hab, sk, items) and same_report(sk, hab, items)
    assert same_report(dha, sk, items) and same_report(dha, hab, items)


def test_a_local_papers_own_rewrite_and_other_events_stay_separate():
    hab = news_item('haberler-isparta', HAB_TITLE, REPORT, 0, HAB_URL)
    akd = news_item('bomba32', AKD_TITLE, REWRITE, 30)
    items = corpus(hab, akd)
    hab, akd = items[-2:]
    # Measured on 24 Dec live pages: a rewrite shares under half the words.
    assert not same_report(hab, akd, items)
    for a, b in zip(items[:-2], items[1:-2]):
        assert not same_report(a, b, items)
    # Two Regaip Kandili messages from different people are two stories.
    vali = news_item('davrazhaber', 'Vali Arslan’dan Regaip Kandili mesajı',
                     'Isparta Valisi Nurtaç Arslan Regaip Kandili dolayısıyla yayımladığı mesajda birlik ve beraberlik vurgusu yaptı.')
    baskan = news_item('isparta-belediye', 'Başkan Başdeğirmen’den Regaip Kandili mesajı',
                       'Belediye Başkanı Şükrü Başdeğirmen Regaip Kandili mesajında hemşehrilerinin kandilini kutladı.')
    items = corpus(vali, baskan)
    assert not same_report(items[-2], items[-1], items)


def test_one_sources_own_two_articles_are_not_merged_here():
    a = news_item('haberler-isparta', HAB_TITLE, REPORT, 0, HAB_URL)
    b = news_item('haberler-isparta', SK_TITLE, REPORT, 5, SK_URL)
    items = corpus(a, b)
    assert not same_report(items[-2], items[-1], items)


@pytest.fixture
def store(tmp_path):
    with closing(Store(tmp_path / 'state.sqlite')) as opened:
        yield opened


def queue(store, row, status='prepared'):
    key, _ = store.upsert(row, AT.isoformat())
    post = {'id': digest('post' + key)[:24], 'item_id': key, 'revision': 1, 'kind': 'news',
            'due_at': AT.isoformat(), 'title': row['title'], 'published_at': AT.isoformat(),
            'slides': [{'title': row['title'], 'body': row['description'][:120]}], 'category': 'news'}
    store.queue(post)
    if status != 'prepared':
        with store.db:
            store.db.execute('UPDATE posts SET status=? WHERE id=?', (status, post['id']))
    return post


def test_once_one_copy_is_out_the_others_wait_as_duplicates(store):
    for i, (title, text) in enumerate(FILLER):
        store.upsert(news_item('bomba32', title, text, i), AT.isoformat())
    queue(store, news_item('haberler-isparta', HAB_TITLE, REPORT, 0, HAB_URL), 'published')
    sk = queue(store, news_item('sondakika-isparta', SK_TITLE, REPORT, 1, SK_URL))
    dha = queue(store, news_item('dha-isparta', DHA_TITLE, DHA_REPORT, -3, DHA_URL))
    other = queue(store, news_item('bomba32', 'Isparta’da kar küreme çalışması sürüyor',
                                   'İl Özel İdaresi ekipleri köy yollarını açmak için gece boyunca çalıştı.'))
    assert duplicate_reason(store, sk) == 'duplicate_story'
    assert duplicate_reason(store, dha) == 'duplicate_story'
    assert duplicate_reason(store, other) is None


def test_nothing_is_held_before_a_copy_has_gone_out(store):
    for i, (title, text) in enumerate(FILLER):
        store.upsert(news_item('bomba32', title, text, i), AT.isoformat())
    hab = queue(store, news_item('haberler-isparta', HAB_TITLE, REPORT, 0, HAB_URL))
    sk = queue(store, news_item('sondakika-isparta', SK_TITLE, REPORT, 1, SK_URL))
    assert duplicate_reason(store, hab) is None and duplicate_reason(store, sk) is None
