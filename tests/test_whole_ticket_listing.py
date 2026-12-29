"""29 Dec 2026: the theatre listing held 29 shows and each run opened 14 of them in
turn. A show outside the turn counted as gone, so its waiting card was blocked
every two hours and its poster was dropped."""
from contextlib import closing
from datetime import date, timedelta
import json

import pytest

from isparta.research import LISTED_SESSION_CAP, collect_sources, reviewed_sources
from isparta.runtime import PENDING_EVENT_CAP, ingest, pending_events, pending_news, sources_for_engine
from news_engine.domain import parse_date
from news_engine.schedule import prepare
from news_engine.store import Store
from test_listed_sessions import CONFIG, HALL, page, session

STAGE = next(s for s in reviewed_sources(CONFIG) if s['id'] == 'biletinial-isparta-sahne')
BASE = 'https://biletinial.com/tr-tr/tiyatro/'
WEEKDAYS = ('Pazartesi', 'Salı', 'Çarşamba', 'Perşembe', 'Cuma', 'Cumartesi', 'Pazar')
AT = parse_date('2026-12-29T10:00:00+03:00')


class Site:
    def __init__(self, count):
        self.shows = [f'oyun-{n}' for n in range(count)]
        self.reads = []

    def get(self, url):
        self.reads.append(url)
        if url == STAGE['url']:
            return ''.join(f'<a href="/tr-tr/tiyatro/{slug}">Oyun</a>' for slug in self.shows), url
        number = int(url.rsplit('-', 1)[1])
        title, day, minute = f'Oyun {number}', 10 + number % 9, number % 60
        record = session(start=f'2027-01-{day}T20:{minute:02}:00+03:00', name=title,
                         description=f'{title}, Isparta seyircisiyle buluşan iki perdelik bir tiyatro oyunudur.',
                         location={'@type': 'Place', 'name': HALL, 'address': {'addressRegion': 'Isparta'}})
        shown = f'<p>{day} Ocak {WEEKDAYS[date(2027, 1, day).weekday()]} · 20:{minute:02} {HALL} · Isparta</p>'
        return page(record, title=title, extra=shown), url


@pytest.fixture
def turn(tmp_path):
    config = dict(CONFIG, sources=[{k: v for k, v in STAGE.items() if k != 'member_of'}])
    path = tmp_path/'sources.json'
    path.write_text(json.dumps(config), encoding='utf8')
    sources = sources_for_engine(config)

    def run(store, site, at):
        site.reads.clear()
        report = collect_sources(path, at=at, fetcher=site, pending=pending_events(store, at))
        ingest(store, report, sources, at)
        prepare(store, at)
        return report
    with closing(Store(tmp_path/'state.sqlite')) as store:
        yield lambda site, at: run(store, site, at), store


def test_every_show_of_the_december_listing_stays_current(turn):
    run, store = turn
    site = Site(29)
    for hours in (0, 2, 4):
        report = run(site, AT + timedelta(hours=hours))
        assert report['source_health'][0]['parsed_items'] == 29
        assert len(store.items('event')) == 29
        assert not any(i['verification_holds'] for i in store.items('event'))


def test_a_waiting_card_is_read_in_every_run_of_a_longer_listing(turn):
    run, store = turn
    site = Site(LISTED_SESSION_CAP + 30)
    run(site, AT)
    for hours in (2, 4, 6):
        at = AT + timedelta(hours=hours)
        # Beyond the whole-listing bound the soonest waiting shows come first.
        waiting = pending_events(store, at)[STAGE['id']]
        assert len(waiting) == PENDING_EVENT_CAP
        run(site, at)
        assert set(waiting) <= set(site.reads)
        assert len(site.reads) == len(set(site.reads)) <= 1 + LISTED_SESSION_CAP + PENDING_EVENT_CAP
        held = {i['url'] for i in store.items('event') if i['verification_holds']}
        assert not held & set(waiting)


def test_a_show_that_left_the_listing_is_still_held(turn):
    run, store = turn
    site = Site(5)
    run(site, AT)
    gone = site.shows.pop()
    run(site, AT + timedelta(hours=2))
    assert BASE + gone not in site.reads
    held = [i for i in store.items('event') if i['verification_holds'] == ['not_reobserved_current_run']]
    assert [i['url'] for i in held] == [BASE + gone]


def test_a_waiting_weekly_digest_does_not_stop_the_next_run(turn):
    # 30 Dec 2026, run 52616962864: KeyError 'item_id' while the digest waited.
    run, store = turn
    site = Site(5)
    run(site, AT)
    with store.db:
        store.db.execute(
            'INSERT INTO posts(id,item_id,revision,kind,due_at,status,payload) VALUES(?,?,?,?,?,?,?)',
            ('d' * 24, None, 1, 'weekly', AT.isoformat(), 'prepared', '{"kind":"weekly","title":"Isparta ve Çevresinde Bu Hafta"}'))
    assert len(pending_events(store, AT)[STAGE['id']]) == 5
    assert pending_news(store, AT) == {}
