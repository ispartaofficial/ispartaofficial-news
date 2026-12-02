"""Owner rules of 2 Dec 2026, shared with Seferihisar: theatre only as a story, no surveys."""
import json
from datetime import timedelta

import pytest

from news_engine import content_rules
from news_engine.domain import digest, parse_date
from news_engine.instagram import publish_one, publish_outage_story
from news_engine.operations import failed, safe_result
from news_engine.publication_policy import post_reason, story_only
from news_engine.schedule import prepare, queue_item
from tests.test_outage_stories import api, store  # noqa: F401

AT = parse_date('2026-11-22T10:00:00+03:00')
SITE = 'https://example.org/'
HALL = 'Isparta Atatürk Kültür Merkezi · Isparta'


def play(location=HALL, url='https://biletinial.com/tr-tr/tiyatro/ornek-oyun', category='theatre', **extra):
    start = AT + timedelta(days=3)
    return {'kind': 'event', 'title': 'Örnek Oyun', 'description': 'Etkinlik duyurusu. Tek perdelik oyun.',
            'url': url, 'identity': url, 'sources': [url], 'source_id': 'biletinial', 'source_name': 'Biletinial',
            'category': category, 'start': start.isoformat(), 'end': (start + timedelta(hours=2)).isoformat(),
            'time_known': True, 'location': location, 'organizer': None, 'free': None, 'price': None,
            'currency': None, 'ticket_url': url, 'status': 'scheduled', 'previous_start': None, **extra}


def news(title, description='', category='news'):
    return {'kind': 'news', 'category': category, 'title': title, 'description': description,
            'url': 'https://example.org/haber/1', 'published_at': AT.isoformat()}


def test_isparta_theatre_is_never_a_feed():
    item = play()
    assert content_rules.reason(item) is None
    assert content_rules.feed_reason(item) == 'theatre_story_only'


@pytest.mark.parametrize('changes', [
    {'category': 'family', 'title': 'BÖCEK OTELİ', 'description': 'Çocuk Oyunu'},
    {'category': 'event', 'title': 'Bir Adamla İlişkiler', 'description': 'İnteraktif oyun gecesi.'},
    {'category': 'festival', 'url': 'https://example.org/etkinlik/1', 'ticket_url': None,
     'description': 'Gerçek çocuk tiyatrosu.'},
    {'category': 'event', 'url': 'https://example.org/etkinlik/2', 'ticket_url': None,
     'title': 'Çocuklar için müzikal', 'description': 'Aile gösterisi.'},
])
def test_stage_shows_of_other_categories_are_theatre_too(changes):
    assert content_rules.feed_reason(play(**changes)) == 'theatre_story_only'


@pytest.mark.parametrize('changes', [
    {'category': 'concert', 'title': 'Yaz konseri', 'description': 'Kültür merkezi tiyatro salonunda konser.'},
    {'category': 'festival', 'title': 'Gül Festivali', 'description': 'Amfi tiyatroda üç gün sürecek festival.'},
    # The category came from the venue's name alone.
    {'category': 'theatre', 'title': 'Amfi Tiyatro’da rehberli gezi', 'description': 'Ücretsiz tur.'},
])
def test_a_venue_called_a_theatre_is_not_a_play(changes):
    item = play('Isparta', url='https://example.org/etkinlik/3', ticket_url=None, **changes)
    assert content_rules.feed_reason(item) is None


@pytest.mark.parametrize('item', [
    news('Isparta Belediyesi vatandaş memnuniyet anketi başladı', 'Ankete katılmak için bağlantıya tıklayın.',
         'municipality'),
    news('Gençlik merkezi için görüşünüzü bekliyoruz', 'Kısa anketimizi doldurarak katkı sunabilirsiniz.'),
    news('Isparta’da kamuoyu araştırması sonuçları açıklandı'),
])
def test_survey_news_is_not_published(item):
    assert content_rules.reason(item) == 'survey_excluded'


def test_theatre_news_is_a_story_only_and_other_news_is_not_touched():
    item = news('Isparta sahnesinde yeni oyun', 'Belediye tiyatrosu ilk gösterisini yaptı.', 'theatre')
    assert content_rules.reason(item) is None and content_rules.feed_reason(item) == 'theatre_story_only'
    assert content_rules.feed_reason(news('Eğirdir’de sahil yolu yenilendi', 'Çalışmalar bitti.')) is None


def test_power_cuts_stay_stories_only():
    cut = {'category': 'outage', 'kind': 'announcement', 'title': 'Eğirdir’de planlı elektrik kesintisi',
           'formats': ['feed', 'story']}
    assert story_only(cut) and content_rules.feed_reason(cut) is None


def theatre_and_concert(store):
    key, _ = store.upsert(play(title='Oyun 1'), AT.isoformat())
    store.upsert(play(url='https://example.org/konser', category='concert', ticket_url=None,
                      title='Isparta konseri', description='Açık hava konseri.'), AT.isoformat())
    return key


def assets_for(store):
    return {p['id']: {'feed': [f"media/{p['id']}/feed-1.jpg"], 'story': [f"media/{p['id']}/story-1.jpg"]}
            for p in store.posts() if not p.get('publish_format')}


def test_theatre_is_queued_as_a_story_only_and_left_out_of_the_digest(store):
    local = theatre_and_concert(store)
    prepare(store, AT)
    weekly = next(p for p in store.posts() if p['kind'] == 'weekly')
    titles = [s['title'] for s in weekly['slides'][1:]]
    assert not any('Oyun' in t for t in titles)
    assert any('Isparta konseri' in t for t in titles)
    assert post_reason(store, weekly, AT) is None
    cards = [p for p in store.posts() if p.get('item_id') == local]
    assert cards and all(p['formats'] == ['story'] and story_only(p) for p in cards)
    concert = next(p for p in store.posts() if p.get('item_id') and 'Isparta konseri' in p['title'])
    assert not story_only(concert)


def test_the_theatre_card_goes_out_as_a_story_and_never_as_a_feed(store):
    local = theatre_and_concert(store)
    prepare(store, AT)
    due = AT.replace(hour=15)
    with store.db:
        store.db.execute('UPDATE items SET last_seen=?', (due.isoformat(),))
    adapter = api()
    for minutes in (0, 46, 92):  # every feed the queue offers
        publish_one(store, due + timedelta(minutes=minutes), SITE, assets_for(store), adapter=adapter)
    feeds = [p for p in store.posts() if p['status'] == 'published' and not p.get('publish_format')]
    assert all(p.get('item_id') != local for p in feeds)
    due += timedelta(minutes=140)
    with store.db:
        store.db.execute('UPDATE items SET last_seen=?', (due.isoformat(),))
    assert publish_outage_story(store, due, SITE, assets_for(store), adapter)['status'] == 'published'
    story = next(p for p in store.posts() if p['status'] == 'published' and p.get('publish_format') == 'story'
                 and p['item_id'] == local)
    parent = next(p for p in store.posts() if p['id'] == story['parent_post_id'])
    assert parent['status'] == 'prepared'  # no feed post ever goes first
    # The announcement and the 3-day reminder are both due; one story a day.
    later = due + timedelta(minutes=46)
    with store.db:
        store.db.execute('UPDATE items SET last_seen=?', (later.isoformat(),))
    assert publish_outage_story(store, later, SITE, assets_for(store), adapter)['status'] == 'empty'
    assert len([p for p in store.posts() if p['status'] == 'published' and p.get('item_id') == local]) == 1


def test_the_theatre_announcement_story_waits_for_its_slot(store):
    start = AT + timedelta(days=10)
    store.upsert(play(url='https://example.org/oyun', ticket_url=None, start=start.isoformat(),
                      end=(start + timedelta(hours=2)).isoformat()), AT.isoformat())
    prepare(store, AT)  # 10:00; an announcement is due at 15:00
    adapter = api()
    assert publish_outage_story(store, AT, SITE, assets_for(store), adapter)['status'] == 'empty'
    due = AT.replace(hour=15)
    with store.db:
        store.db.execute('UPDATE items SET last_seen=?', (due.isoformat(),))
    assert publish_outage_story(store, due, SITE, assets_for(store), adapter)['status'] == 'published'


def test_a_theatre_feed_card_queued_before_the_rule_becomes_a_story_only(store):
    key, _ = store.upsert(play(), AT.isoformat())
    item = next(i for i in store.items() if i['id'] == key)
    queue_item(store, item, 'announcement', AT, AT)
    old = next(p for p in store.posts() if p['item_id'] == key)
    old['formats'] = ['carousel', 'story']  # as the code before 2 Dec queued it
    with store.db:
        store.db.execute('UPDATE posts SET payload=? WHERE id=?', (json.dumps(old, ensure_ascii=False), old['id']))
    assert content_rules.post_reason(old, {key: item}) == 'theatre_story_only'
    prepare(store, AT)
    prepare(store, AT + timedelta(minutes=1))
    card = next(p for p in store.posts() if p['id'] == old['id'])
    assert card['formats'] == ['story'] and card['status'] == 'prepared'
    assert post_reason(store, card, AT) is None


def test_a_survey_card_queued_before_the_rule_is_held(store):
    survey = {**news('Isparta Belediyesi memnuniyet anketi başladı', 'Ankete katılmak için bağlantıya tıklayın.',
                     'municipality'), 'sources': ['https://example.org/haber/1'], 'source_id': 'example',
              'source_name': 'Yerel kaynak'}
    key, _ = store.upsert(survey, AT.isoformat())
    item = next(i for i in store.items() if i['id'] == key)
    queue_item(store, item, 'news', AT, AT)  # as the old code queued it
    prepare(store, AT)
    held = next(p for p in store.posts() if p['item_id'] == key and not p.get('publish_format'))
    assert held['status'] == 'blocked_source'
    assert post_reason(store, held, AT) == 'survey_excluded'
    reason = store.rows('SELECT reason FROM withheld WHERE id=?', (digest(held['id']),))
    assert reason and reason[0]['reason'] == 'survey_excluded'


def test_hold_codes_are_recorded_as_holds_not_failures():
    for code in content_rules.REASONS:
        value = safe_result({'status': code, 'outage_story': code})
        assert value == {'status': code, 'outage_story': code} and not failed(value)
