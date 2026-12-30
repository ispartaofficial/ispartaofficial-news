"""29 Dec 2026: a party's membership stand went out as ordinary Isparta news."""
import json
from contextlib import closing
from datetime import timedelta

import pytest

from news_engine import political
from news_engine.domain import parse_date
from news_engine.operations import summary
from news_engine.quality import news_editorial_reason
from news_engine.schedule import prepare
from news_engine.store import Store
from news_engine.timeliness import publication_reason

AT = parse_date('2026-12-29T17:55:00+03:00')
STAND = 'https://www.bomba32.com/yeni-parti-ispartada-uye-calismasi-yapti'


def news(title='Isparta’da yeni park açıldı', url='https://www.bomba32.com/park',
         text='Isparta Belediyesi yeni parkı kent sakinlerinin kullanımına açtı ve bakım çalışmalarını tamamladı.'):
    return {'kind': 'news', 'title': title, 'description': text, 'url': url, 'identity': url, 'sources': [url],
            'source_id': 'bomba32', 'source_name': 'Bomba32', 'category': 'news',
            'published_at': (AT - timedelta(minutes=50)).isoformat()}


PARTY = news("Yeni Parti Isparta'da Üye Çalışması Yaptı", STAND,
             'YENİ Parti Isparta teşkilatı, kent merkezinde üye çalışmalarını sürdürdü. Bu kapsamda Kaymakkapı '
             'Meydanı ve Cumhuriyet Caddesi\'nde stantlar kuruldu.')


@pytest.mark.parametrize('text', [
    'Yeni Parti Isparta teşkilatında yeni atamalar yapıldı.', 'İYİ Parti İl Başkanlığı açıklama yaptı.',
    'HÜDA PAR heyeti esnafı gezdi.', 'AKP gençleri umutsuzluğa mahkum etti dedi.', 'CHP’li üyeler toplandı.',
    'Milletvekili Gökgöz hastaneyi gezdi.', 'Çevre Bakanı Murat Kurum kente geldi.',
    'Cumhurbaşkanı Erdoğan açılışta konuştu.', 'Genel Başkan Yardımcısı üreticileri dinledi.',
    # A neutral mention does not cover a political one next to it.
    'Milletvekili Zabun, 9. Cumhurbaşkanı Süleyman Demirel’in kabrini ziyaret etti.'])
def test_a_political_story_waits_for_the_owner(text):
    item = news(text=text + ' Isparta ziyaretinde kent sakinleriyle görüşüldü.')
    assert political.reason(item) == news_editorial_reason(item) == publication_reason(item, AT) == political.REASON


@pytest.mark.parametrize('text', [
    'Vali Arslan, 9. Cumhurbaşkanı merhum Süleyman Demirel’in anıt mezarını ziyaret etti.',
    'Türkiye’nin 9. Cumhurbaşkanı Süleyman Demirel’in müzesi yenilendi.',
    'Cumhurbaşkanı Recep Tayyip Erdoğan’ın imzasıyla Isparta Valiliğine Nurtaç Arslan atandı.',
    'Cumhurbaşkanı Recep Tayyip Erdoğan’ın imzasını taşıyan karara göre üç ilçenin kaymakamı değişti.',
    'Cumhurbaşkanlığı Kupası yarışları Eğirdir’de yapıldı.', 'Millî Eğitim Bakanlığı takvimi açıkladı.',
    'Isparta Belediye Başkanı Şükrü Başdeğirmen parkı inceledi.', 'Gole bakan yürüyüş yolu yenilendi.'])
def test_ordinary_local_news_is_not_political(text):
    assert political.reason(news(text=text)) is None


def test_a_held_story_is_kept_and_named_on_the_panel_without_a_card(tmp_path):
    with closing(Store(tmp_path / 'state.sqlite')) as store:
        store.upsert(PARTY, AT.isoformat())
        store.upsert(news(), AT.isoformat())
        prepare(store, AT)
        assert {p['title'] for p in store.posts()} == {'Yerel Haberler: ' + news()['title']}
        result = summary(store, AT)
        assert result['editorial_holds']['political_review_required'] == 1
        assert [row['url'] for row in result['political_review']] == [STAND]
        assert summary(store, AT + timedelta(hours=49))['political_review'] == []


MEETING = news('BAŞKAN BAŞDEĞİRMEN’DEN ISPARTA’NIN GELECEĞİ İÇİN ANKARA’DA ÖNEMLİ TEMAS!',
               'https://www.bomba32.com/baskan-basdegirmenden-ankarada-temas',
               'Isparta Belediye Başkanı Şükrü Başdeğirmen, Ankara’da Çevre, Şehircilik ve İklim Değişikliği Bakanı Murat '
               'Kurum’u makamında ziyaret etti. Görüşmede Isparta’da devam eden yatırımlar, hayata geçirilmesi planlanan '
               'projeler ve şehrin geleceğine yönelik çalışmalar ele alındı.')
COPY = {**news('Başdeğirmen’den Isparta’nın Geleceği İçin Ankara’da Önemli Temas',
               'https://www.demokrat32.com/basdegirmenden-ankarada-temas', MEETING['description']),
        'source_id': 'demokrat32', 'source_name': 'Demokrat32'}


@pytest.mark.parametrize('status,asked', [('published', [STAND]), ('uncertain', [STAND]),
                                          ('blocked_source', [STAND, MEETING['url'], COPY['url']])])
def test_the_owner_is_not_asked_about_a_report_that_already_went_out(tmp_path, status, asked):
    """30 Dec 2026: "yayınlansın mı?" was asked of a report published two days before."""
    with closing(Store(tmp_path / 'state.sqlite')) as store:
        for item in (MEETING, COPY, PARTY):
            store.upsert(item, AT.isoformat())
        key = next(i['id'] for i in store.items() if i['url'] == MEETING['url'])
        post = {'id': '1' * 24, 'item_id': key, 'revision': 1, 'kind': 'news', 'due_at': AT.isoformat(),
                'title': MEETING['title'], 'slides': [{'title': MEETING['title'], 'body': MEETING['description']}]}
        with store.db:
            store.db.execute('INSERT INTO posts(id,item_id,revision,kind,due_at,status,payload) VALUES (?,?,?,?,?,?,?)',
                             (post['id'], key, 1, 'news', AT.isoformat(), status, json.dumps(post)))
        result = summary(store, AT)
        assert {row['url'] for row in result['political_review']} == set(asked)
        # The hold itself is unchanged: all three are still kept from publication.
        assert result['editorial_holds'][political.REASON] == 3


def test_only_the_owners_recorded_words_release_exactly_that_story(tmp_path):
    path = tmp_path / 'approvals.json'
    path.write_text(json.dumps([{'url': STAND, 'owner_statement': 'Evet, paylaş', 'recorded_on': '2026-12-29'}]),
                    encoding='utf-8')
    other = {**PARTY, 'url': STAND + '-2'}
    assert political.reason(PARTY, path) is None and political.reason(other, path) == political.REASON


@pytest.mark.parametrize('content', ['', '{}', 'null', '[{"url": "%s"}]' % STAND,
                                     json.dumps([{'url': STAND, 'owner_statement': ' ', 'recorded_on': '2026-12-29'}])])
def test_a_damaged_or_wordless_approval_releases_nothing(tmp_path, content):
    path = tmp_path / 'approvals.json'
    path.write_text(content, encoding='utf-8')
    assert political.reason(PARTY, path) == political.REASON
    assert political.reason(PARTY, tmp_path / 'yok.json') == political.REASON


def test_the_recorded_approvals_are_well_formed():
    for row in json.loads(political.APPROVALS.read_text(encoding='utf-8')):
        assert set(row) == {'url', 'owner_statement', 'recorded_on'} and row['owner_statement'].strip()
