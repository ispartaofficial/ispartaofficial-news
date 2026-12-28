"""25 Dec 2026: another paper's own wording of a published story, and a firm's own promotion told as news."""
import ast
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from news_engine import content_rules, promotion, same_story
from news_engine.domain import digest, parse_date
from news_engine.operations import FAILURES, STATUSES, failed, safe_result
from news_engine.publication_policy import duplicate_reason, post_reason
from news_engine.same_story import retold, same_report, word_weights
from news_engine.schedule import prepare, queue_item
from news_engine.store import Store

AT = parse_date('2026-12-25T21:00:00+03:00')


@pytest.fixture
def store(tmp_path):
    db = Store(tmp_path / 'state.sqlite')
    yield db
    db.close()


def row(source_id, title, description, hours=1.0):
    url = f'https://example.org/{source_id}/{digest(title + description)[:10]}'
    return {'kind': 'news', 'category': 'news', 'source_id': source_id, 'source_name': source_id, 'url': url,
            'sources': [url], 'title': title, 'description': description,
            'published_at': (AT - timedelta(hours=hours)).isoformat()}


# The factory's everyday vocabulary, so that common words weigh little.
PLACES = ('Eğirdir', 'Yalvaç', 'Senirkent', 'Uluborlu', 'Gelendost', 'Atabey', 'Keçiborlu', 'Sütçüler')
THEMES = (
    ('{0} yolunda asfalt çalışması tamamlandı', 'Isparta Valisi Nurtaç Arslan ve ekipler {0} yolunda incelemelerde bulundu, proje kapsamında yapılan çalışmalar sürüyor.'),
    ('{0} Kaymakamı esnafı ziyaret etti', 'Isparta’nın {0} ilçesinde düzenlenen programda esnafın talepleri dinlendi, toplam on iş yeri gezildi.'),
    ('{0} öğrencileri fidan dikti', 'Tarım ve Orman Bakanlığı destekleriyle yürütülen proje kapsamında {0} ilçesinde fidanlar toprakla buluştu.'),
    ('{0} belediyesinden kış hazırlığı', 'Belediye Başkanı, {0} ilçesinde kış öncesi hazırlıkların tamamlandığını ve ekiplerin göreve hazır olduğunu bildirdi.'),
    ('{0} takımı sahasında kazandı', 'Yerel ligde oynanan karşılaşmada {0} takımı ikinci yarıda bulduğu gollerle üç puanı aldı.'),
)
EVERYDAY = [row('kanal32', title.format(place), text.format(place), 2 + n * .5 + m)
            for m, place in enumerate(PLACES) for n, (title, text) in enumerate(THEMES)]

# One handover, two papers, 25 Dec 2026 (shortened).
TOLD = row('demokrat32', 'Yetiştiricilere Destek: 70 İşletmeye Ekipman Dağıtıldı',
           'Isparta Valisi Dr. Nurtaç Arslan’ın katılımıyla düzenlenen törende, Küçükbaş Hayvancılık İşletmelerinde Makine '
           'Ekipman Alımı Projesi kapsamında üreticilere 70 galvanizli suluk ile 70 otomatik yemlik teslim edildi. Toplam '
           '1 milyon 801 bin 500 lira bütçeyle yürütülen proje ile yetiştiricilerin iş yükünün azaltılması hedefleniyor.', 5)
REWRITE = row('bomba32', 'Isparta’da 70 Yetiştiriciye Hayvancılık Desteği',
              'Isparta Valisi Dr. Nurtaç Arslan, küçükbaş hayvancılığın geliştirilmesine yönelik projeler kapsamında düzenlenen '
              'ekipman teslim programına katıldı. Küçükbaş Hayvancılık İşletmelerinde Makine-Ekipman Alımı Projesi kapsamında 70 '
              'yetiştiriciye 70 galvanizli suluk ve 70 otomatik yemlik verildi. Toplam 1 milyon 801 bin 500 TL bütçeli '
              'projeyle işletmelerde verimliliğin artırılması amaçlanıyor.', 12)


def pair(a, b):
    rows = [dict(r, id=digest(r['url'])) for r in EVERYDAY + [a, b]]
    weight = word_weights(rows)
    one, two = rows[-2:]
    assert retold(one, two, weight) == retold(two, one, weight)
    return retold(one, two, weight), same_report(one, two, rows)


def add(store, value, status='prepared'):
    key, _ = store.upsert(value, AT.isoformat())
    item = next(i for i in store.items() if i['id'] == key)
    queue_item(store, item, 'news', AT - timedelta(minutes=30), AT)
    post = next(p for p in store.posts() if p.get('item_id') == key)
    if status != 'prepared':
        with store.db:
            store.db.execute("UPDATE posts SET status=?, payload=json_set(payload,'$.published_at',?) WHERE id=?",
                             (status, AT.isoformat(), post['id']))
    return next(p for p in store.posts() if p['id'] == post['id'])


def test_another_papers_own_wording_is_the_same_story():
    assert pair(TOLD, REWRITE) == (True, False)  # the word-for-word rule cannot see it


def test_the_rewrite_waits_once_the_story_is_out_and_the_next_card_goes(store):
    for value in EVERYDAY:
        store.upsert(value, AT.isoformat())
    add(store, TOLD, 'published')
    rewrite = add(store, REWRITE)
    other = add(store, row('bomba32', 'Isparta’da hububat ekimi hızlandı',
                           'Yağışların ardından Isparta’da buğday ve arpa ekimi hız kazandı, çiftçiler tarlalara indi.'))
    assert duplicate_reason(store, rewrite) == 'duplicate_story'
    prepare(store, AT, refresh_digests=False)
    status = {p['id']: p['status'] for p in store.posts()}
    assert status[rewrite['id']] == 'blocked_source' and status[other['id']] == 'prepared'


def test_neither_wording_waits_before_one_is_out(store):
    for value in EVERYDAY:
        store.upsert(value, AT.isoformat())
    told, rewrite = add(store, TOLD), add(store, REWRITE)
    assert duplicate_reason(store, told) is None and duplicate_reason(store, rewrite) is None


KANDIL = ('{0}, Regaip Kandili ve Üç Aylar dolayısıyla bir mesaj yayımladı. {0} mesajında, rahmet ve bereket ayı olan Üç '
          'Aylar’ın birlik, beraberlik ve kardeşlik duygularını güçlendirmesini diledi, tüm hemşehrilerinin Regaip Kandili’ni kutladı.')
RAID = ('Isparta İl Emniyet Müdürlüğü ekipleri {0} günü saat 21.00 ile 22.30 arasında abartı egzozlu araçlar ve modifiyeli '
        'motosikletlere yönelik denetim yaptı. Gürültü kirliliğine neden olan araçlara ceza yazıldı, denetimler sürecek.')
QUAKE = ('AFAD verilerine göre Isparta’nın Eğirdir ilçesinde saat {0} sıralarında {1} büyüklüğünde deprem meydana geldi. '
         'Sarsıntı yerin 7 kilometre derinliğinde kaydedildi, olumsuz bir durum bildirilmedi.')


@pytest.mark.parametrize('one,two', [
    # Two people greet one holy night in nearly the same words.
    (row('davrazhaber', 'Başkan Şükrü Başdeğirmen’den Regaip Kandili mesajı', KANDIL.format('Belediye Başkanı Şükrü Başdeğirmen')),
     row('bomba32', 'Milletvekili Sönmez’den Regaip Kandili Mesajı', KANDIL.format('Milletvekili Sönmez'))),
    # The same patrol on two nights.
    (row('ajans32', 'Abartı egzoza gece denetimi', RAID.format('25 Kasım'), 30),
     row('bomba32', 'Abartı egzozlu araçlara gece denetimi', RAID.format('26 Kasım'), 6)),
    # A quake and its aftershock.
    (row('ajans32', 'Eğirdir’de 4,1 büyüklüğünde deprem', QUAKE.format('05.44', '4,1')),
     row('bomba32', 'Eğirdir’de 3,6 büyüklüğünde deprem', QUAKE.format('07.12', '3,6'))),
    # A fair is announced; three days later it opens.
    (row('ajans32', '9. Isparta Kitap Fuarı Kapılarını Açıyor',
         '9. Kitap Fuarı 18-27 Aralık tarihleri arasında Gökkubbe Fuar Merkezi’nde yaklaşık 125 yayınevinin katılımıyla yapılacak.', 60),
     row('bomba32', 'Isparta kitap fuarı kapılarını açtı',
         'Gökkubbe Fuar Merkezi’nde düzenlenen fuarda yaklaşık 125 yayınevi yer alıyor, yazarlar okurlarıyla buluşuyor.', 4)),
    # One paper's own two articles are never merged.
    (TOLD, {**REWRITE, 'source_id': 'demokrat32'}),
])
def test_two_events_stay_two_stories(one, two):
    assert pair(one, two)[0] is False


# --- "Reklam içerikleri olmasın" (Sahip, 7 Dec 2026) --------------------------------

PROMOTIONS = [
    ('ESRA AKAT’TAN EV YAPIMI LEZZETLER! KAŞIK UCU SİPARİŞLERİYLE DİKKAT ÇEKİYOR',
     'Isparta’da ev yapımı lezzetleri müşterileriyle buluşturan Esra Akat, “Kaşık Ucu” markasıyla mantı ve erişte hazırlıyor. '
     'Sosyal medyada 24 bin 300 takipçiye ulaşan Kaşık Ucu, günlük teslimat imkânıyla da dikkat çekiyor.'),
    ('PARLAYAN CAM PEN’DEN GÖZ DOLDURAN ÜRETİM! BABA-OĞUL VELİ VE MELİH DİLMEN’DEN ÖRNEK ÇALIŞMA',
     'Isparta’da PVC kapı ve pencere sistemleri alanında faaliyet gösteren Parlayan Cam Pen, modern üretim tesisi ve deneyimli '
     'çalışanlarıyla dikkat çekiyor. İşletme sahibi Veli Dilmen, tüm aşamaların titizlikle yürütüldüğünü anlattı.'),
    ('SÜHAN İNŞAAT’TAN ISPARTA’YA MODERN YAŞAMIN YENİ ADRESİ',
     'Sühan İnşaat, Sühan 1453 projesiyle güvenli, konforlu ve ayrıcalıklı yaşam alanları sunuyor. Firma, estetik tasarımları '
     've yaşam kalitesini ön planda tutan projeleriyle dikkat çekiyor.'),
    ('Okyanus Balık’tan öğretmenlere özel jest!',
     'Isparta’da deniz ürünlerinin sevilen adreslerinden Okyanus Balık bir kampanyaya imza attı. İşletme sahibi Yücel Kaya, '
     'öğretmenlerin balık ekmek lezzetinden sadece 100 TL karşılığında yararlanacağını açıkladı.'),
    ('Altıniş Kuyumcu’dan 100’üncü Yıla Özel Fırsat Şöleni',
     'Mehmet Altıniş, altın ve takı koleksiyonlarında özel fiyatların yanı sıra sürpriz hediyelerin de yer aldığı kampanya '
     'kapsamında müşterileri mağazalarına davet etti.'),
]
NEWS = [
    ('Isparta’da Turşu Suyuna Talep Arttı',
     '35 yılı aşkın üretim tecrübesiyle hizmet veren Turşu Market, 32 çeşit turşusuyla müşterilerini ağırlıyor. Turşu suyuna '
     'olan ilgi de dikkat çekiyor, geleneksel lezzetler kış aylarında öne çıkıyor.'),
    ('Belediye İş Hanı’nda Esnaf Yıkıma Karşı Çıktı',
     'Yıkılması planlanan Belediye İş Hanı’ndaki kiracılar imza kampanyası başlattı. Burada faaliyet gösteren esnaf, '
     'müşterilerini kaybedeceğini belirterek taleplerini Belediye Başkanına iletecek.'),
    ('Milletvekili Sönmez’den Regaip Kandili Mesajı', KANDIL.format('Milletvekili Sönmez')),
    ('Ruhsat başvurularında yeni dönem', 'İl Özel İdaresi, işletme sahiplerinin ruhsat başvurularını internetten yapabileceğini duyurdu.'),
    ('İndirimli Mağaza Açılışında Dua Bitmeden İzdiham',
     'Isparta’da bir mağazanın indirim kampanyası sırasında izdiham yaşandı. Müşteriler kapıda birbirini ezdi, polis çağrıldı.'),
    ('Eğirdir’de Zincir Marketlere Sıkı Denetim',
     'Zabıta ekipleri ilçede faaliyet gösteren marketlerde ürünlerin satış fiyatlarını ve indirim etiketlerini denetledi.'),
    ('Kuyumcu soyguncuları yakalandı', 'Kuyumcu işletme sahibi Ali Y.’nin mağazasına giren iki kişi polis tarafından gözaltına alındı.'),
    ('Isparta’dan depremzedeler için yardım kampanyası', 'Gönüllüler, Isparta’dan gönderilecek hediye paketleri için yardım kampanyası başlattı.'),
    ('Kış lastiği fiyatları arttı', 'Lastik sektöründe faaliyet gösteren firma sahibi, kaliteli lastiklerin fiyatlarının arttığını, indirim olmadığını söyledi.'),
    ('Isparta’da hububat ekimi hızlandı', 'Yağışların ardından buğday ve arpa ekimi hız kazandı.'),
]


@pytest.mark.parametrize('title,description', PROMOTIONS)
def test_one_firms_promotion_is_held(title, description):
    assert content_rules.reason(row('bomba32', title, description)) == 'firm_promotion'


@pytest.mark.parametrize('title,description', NEWS)
def test_news_that_names_a_trade_or_a_campaign_is_not_held(title, description):
    assert content_rules.reason(row('bomba32', title, description)) is None


@pytest.mark.parametrize('word', ['kampanya', 'indirim', 'müşteri', 'sipariş', 'marka', 'işletme sahibi', 'lezzet'])
def test_no_single_word_is_enough(word):
    assert promotion.reason(row('bomba32', f'Isparta’da {word} konuşuldu', f'Toplantıda {word} başlığı ele alındı.')) is None


def test_a_promotion_already_queued_is_held_and_the_next_card_stays_ready(store):
    held = add(store, row('bomba32', *PROMOTIONS[0]))
    free = add(store, row('bomba32', *NEWS[-1], hours=2))
    prepare(store, AT, refresh_digests=False)
    status = {p['id']: p['status'] for p in store.posts()}
    assert status[held['id']] == 'blocked_source' and status[free['id']] == 'prepared'
    assert post_reason(store, held, AT) == 'firm_promotion'
    assert {'reason': 'firm_promotion'} in store.rows('SELECT reason FROM withheld')
    assert len(store.items()) == 2  # the source record is kept


def test_a_new_promotion_never_reaches_the_queue(store):
    store.upsert(row('bomba32', *PROMOTIONS[1]), AT.isoformat())
    prepare(store, AT, refresh_digests=False)
    assert not store.posts()


def test_the_hold_is_a_known_status_and_not_a_failure():
    assert 'firm_promotion' in STATUSES and 'firm_promotion' not in FAILURES
    assert safe_result({'status': 'firm_promotion'}) == {'status': 'firm_promotion'}
    assert not failed({'status': 'firm_promotion'})


@pytest.mark.parametrize('module', [promotion, same_story])
def test_the_new_rules_use_the_standard_library_only(module):
    # The job that saves the state imports these without installing packages.
    tree = ast.parse(Path(module.__file__).read_text(encoding='utf-8'))
    names = {alias.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    names |= {node.module.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and not node.level}
    assert names <= sys.stdlib_module_names


def test_a_shops_new_season_range_is_its_own_promotion():
    """28 Dec 2026: published on @ispartaofficial because no campaign, address or praise was needed to sell."""
    florist = ('Isparta’da hizmet veren Süsler Çiçekçilik de yılbaşı öncesinde artan talebe yetişmek için hazırlıklarını sürdürüyor. '
               'İşletme sahibi Yasin Altın, özellikle kokina çiçeklerine yoğun ilgi olduğunu belirterek, bu yıl ürün çeşitliliğini '
               'artırdıklarını ifade etti. Farklı bir tasarımla müşterilerinin karşısına çıktıklarını kaydeden Altın, kürklü kokina '
               'konseptini de ürün yelpazesine eklediklerini söyledi.')
    assert promotion.reason(row('bomba32', 'Yılbaşının Gözdesi Kokina Çiçeği', florist)) == 'firm_promotion'


@pytest.mark.parametrize('title,description', [
    ('Kokina Çiçekleri Tezgâhlardaki Yerini Aldı', 'Kokinalar çiçekçilerin sezonluk ürünleri arasında yer alıyor. Marketlerin de satması '
     'yerel çiçekçi esnafının rekabet konusunu yeniden gündeme getiriyor.'),
    ('Gül üreticisi ürün çeşitliliğini artırıyor', 'Gülbirlik, üreticiye yeni fide desteği verdiğini, ürün yelpazesinin genişlediğini açıkladı.'),
    ('Sergi yoğun ilgi gördü', 'Halk eğitim kursiyerlerinin yeni tasarımları sergilendi, koleksiyon ziyaretçilerden yoğun ilgi gördü.')])
def test_trade_and_exhibition_news_with_the_same_words_is_not_held(title, description):
    assert promotion.reason(row('bomba32', title, description)) is None
