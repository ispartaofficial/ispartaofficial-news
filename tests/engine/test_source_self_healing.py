"""13 Dec 2026: source self-healing.

In the 100 runs to 13 Dec the governorate reader failed 99 times unseen (its
links became slugs), four isparta.edu.tr hosts timed out together in 58 runs
in a row and AEDAŞ in all 100. A timeout now gets a bounded, growing retry; a
host that keeps failing sits out runs and is probed again; a same-host
alternative listing is tried on soft failures; and a two-day failure streak is
reported on the panel and in the watch issue. HTTP refusals, robots and TLS
failures are never retried or bypassed.
"""
import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from isparta import fetch as fetch_module
from isparta.fetch import Fetcher, FetchError, HostUnavailable, error_code
from isparta.research import collect_sources, first_listing, listing_fallbacks
from isparta.runtime import backoff_sources, ingest
from news_engine.domain import parse_date
from news_engine.operations import unreadable_sources
from news_engine.ops_watch import evaluate, notify, unreadable

ROOT = Path(__file__).resolve().parents[2]
CONFIG = json.loads((ROOT / 'config/research-sources.json').read_text(encoding='utf-8'))
SOURCES = {s['id']: s for s in CONFIG['sources']}
HOST = 'www.isparta.gov.tr'


def source(**extra):
    return {'id': 'demo', 'name': 'Demo', 'url': 'https://www.isparta.gov.tr/', 'research_enabled': True, **extra}


@pytest.fixture
def pauses(monkeypatch):
    slept = []
    monkeypatch.setattr('isparta.fetch.time.sleep', slept.append)
    return slept


def scripted(fetcher, monkeypatch, *outcomes):
    calls = []

    def once(url):
        calls.append(url)
        outcome = outcomes[min(len(calls), len(outcomes)) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome, url
    monkeypatch.setattr(fetcher, '_get_once', once)
    return calls


# --- retry with growing pauses -------------------------------------------------

def test_a_timeout_is_retried_once_by_default_after_a_short_pause(monkeypatch, pauses):
    fetcher = Fetcher([source()])
    calls = scripted(fetcher, monkeypatch, requests.Timeout(), 'ok')
    assert fetcher.get('https://www.isparta.gov.tr/') == ('ok', 'https://www.isparta.gov.tr/')
    assert len(calls) == 2 and pauses == [3]


def test_a_reviewed_host_gets_two_retries_with_a_growing_pause(monkeypatch, pauses):
    fetcher = Fetcher([source(timeout_retries=2)])
    calls = scripted(fetcher, monkeypatch, requests.ConnectionError(), requests.Timeout(), 'ok')
    assert fetcher.get('https://www.isparta.gov.tr/')[0] == 'ok'
    assert len(calls) == 3 and pauses == [3, 9]
    # Configuration can never ask for more.
    assert Fetcher([source(timeout_retries=50)]).timeout_retries[HOST] == fetch_module.MAX_RETRIES == 2


@pytest.mark.parametrize('exc', [requests.HTTPError(), requests.exceptions.SSLError(), FetchError('robots_disallowed')])
def test_refusals_robots_and_tls_are_never_retried_nor_mark_the_host_down(monkeypatch, pauses, exc):
    fetcher = Fetcher([source(timeout_retries=2)])
    calls = scripted(fetcher, monkeypatch, exc)
    for _ in range(3):
        with pytest.raises(type(exc)):
            fetcher.get('https://www.isparta.gov.tr/')
    assert len(calls) == 3 and pauses == [] and fetcher.down == set()


def test_a_silent_host_sits_out_the_rest_of_the_run(monkeypatch, pauses):
    fetcher = Fetcher([source()])
    calls = scripted(fetcher, monkeypatch, requests.Timeout())
    with pytest.raises(requests.Timeout):
        fetcher.get('https://www.isparta.gov.tr/a')  # tried twice
    with pytest.raises(requests.Timeout):
        fetcher.get('https://www.isparta.gov.tr/b')  # allowance spent: once
    assert len(calls) == 3 and HOST in fetcher.down
    with pytest.raises(HostUnavailable):
        fetcher.get('https://www.isparta.gov.tr/c')
    assert len(calls) == 3
    assert error_code(HostUnavailable('x')) == 'timeout'


def test_the_run_retry_budget_bounds_a_wide_outage(monkeypatch, pauses):
    hosts = [f'https://h{n}.isparta.gov.tr/' for n in range(10)]
    fetcher = Fetcher([source(id=f's{n}', url=url, timeout_retries=2) for n, url in enumerate(hosts)])
    calls = scripted(fetcher, monkeypatch, requests.Timeout())
    for url in hosts:
        with pytest.raises(requests.Timeout):
            fetcher.get(url)
    assert len(pauses) == fetch_module.RUN_RETRY_BUDGET == 6
    assert len(calls) == len(hosts) + 6


# --- same-host alternative listing --------------------------------------------

HOME = '<a class="home-card" href="/atabey-ilcemiz-ziyaret-edildi"><span class="t">Atabey İlçemiz Ziyaret Edildi</span><span class="d">07.12.2026</span></a>'
LIST = '<a class="list-card" href="/atabey-ilcemiz-ziyaret-edildi"><span class="t">Atabey İlçemiz Ziyaret Edildi</span><span class="d">07.12.2026</span></a>'
ALT = {'url': 'https://www.isparta.gov.tr/haberler', 'link_selector': 'a.list-card[href]',
       'listing_title_selector': '.t', 'listing_date_selector': '.d'}


def portal(**extra):
    return source(**{'reader': 'archive_article', 'link_selector': 'a.home-card[href]', 'detail_path': '/[a-z0-9_-]{8,}',
                     'listing_title_selector': '.t', 'listing_date_selector': '.d', 'fallback_listings': [ALT], **extra})


DAY = parse_date('2026-12-08T12:00:00+03:00')


def test_an_alternative_listing_is_read_when_the_main_one_times_out_or_is_empty(monkeypatch, pauses):
    at = DAY
    fetcher = Fetcher([portal()])
    reads = {'https://www.isparta.gov.tr/': requests.Timeout(), 'https://www.isparta.gov.tr/haberler': LIST}

    def once(url):
        value = reads[url]
        if isinstance(value, Exception):
            raise value
        return value, url
    monkeypatch.setattr(fetcher, '_get_once', once)
    body, final, used = first_listing(fetcher, portal(), at)
    assert final.endswith('/haberler') and used['link_selector'] == 'a.list-card[href]' and used['id'] == 'demo'
    reads['https://www.isparta.gov.tr/'] = '<p>Yeni tasarım</p>'
    fetcher = Fetcher([portal()])
    monkeypatch.setattr(fetcher, '_get_once', once)
    assert first_listing(fetcher, portal(), at)[1].endswith('/haberler')
    reads['https://www.isparta.gov.tr/'] = HOME
    assert first_listing(fetcher, portal(), at)[1] == 'https://www.isparta.gov.tr/'


@pytest.mark.parametrize('exc', [requests.HTTPError(), requests.exceptions.SSLError(), FetchError('robots_disallowed')])
def test_no_alternative_after_a_refusal(monkeypatch, pauses, exc):
    at = DAY
    fetcher = Fetcher([portal()])
    calls = scripted(fetcher, monkeypatch, exc, LIST)
    with pytest.raises(type(exc)):
        first_listing(fetcher, portal(), at)
    assert calls == ['https://www.isparta.gov.tr/']


@pytest.mark.parametrize('bad', [
    [{'url': 'https://other.example/haberler'}],
    [{'url': 'http://www.isparta.gov.tr/haberler'}],
    [{'url': 'https://www.isparta.gov.tr/haberler', 'detail_path': '.*'}],
    [ALT, ALT, ALT]])
def test_alternative_listings_stay_on_the_reviewed_host_and_keys(bad):
    with pytest.raises(ValueError):
        listing_fallbacks(portal(fallback_listings=bad))
    with pytest.raises(ValueError):
        listing_fallbacks(source(reader='ticketing', fallback_listings=[ALT]))


def test_every_configured_alternative_is_valid():
    for row in SOURCES.values():
        listing_fallbacks(row)
    valilik = SOURCES['isparta-valilik']
    assert valilik['reader'] == 'archive_article' and valilik['detail_path'] == '/[a-z0-9_-]{8,}'
    assert [r['url'] for r in valilik['fallback_listings']] == ['https://www.isparta.gov.tr/haberler']


def test_governorate_reader_reads_slug_links_and_div_bodies():
    from isparta.scope_readers import archive_article, listing_entries
    at = DAY
    valilik = SOURCES['isparta-valilik']
    home = ('<a class="news-card-withDate" href="//www.isparta.gov.tr/atabey-ilcemiz-ziyaret-edildi">'
            '<div class="card-title">07.12.2026</div><div class="card-text">Atabey İlçemiz Ziyaret Edildi</div></a>'
            '<a class="news-card-withDate" href="/kurumlar/x.jpg"><div class="card-text">Görsel</div></a>')
    entries = listing_entries(home, valilik, at, 4)
    assert entries == [{'url': 'https://www.isparta.gov.tr/atabey-ilcemiz-ziyaret-edildi',
                        'title': 'Atabey İlçemiz Ziyaret Edildi',
                        'archive_date': '2026-12-07T00:00:00+03:00', 'archive_date_conflict': False}]
    alt = listing_fallbacks(valilik)[0]
    listing = ('<a class="news-card-horizontal" href="/atabey-ilcemiz-ziyaret-edildi">'
               '<span class="cardDate">07.12.2026</span><h5 class="card-title">Atabey İlçemiz Ziyaret Edildi</h5></a>')
    assert listing_entries(listing, alt, at, 4) == entries
    body = ' '.join(['Valimiz, Atabey ilçemize gerçekleştirdiği çalışma ziyareti kapsamında kurum ve esnafı ziyaret etti.'] * 3)
    page = ('<h2 class="page-title"><span>Atabey İlçemiz Ziyaret Edildi</span></h2>'
            '<div class="dateandtag"><span class="card-date">07.12.2026</span></div>'
            f'<div class="icerik"><div>{body}</div></div>')
    item = archive_article(page, entries[0]['url'], valilik, entries[0])
    assert item['title'] == 'Atabey İlçemiz Ziyaret Edildi' and not item['parser_holds']
    assert item['description'].startswith('Valimiz, Atabey')


# --- backoff across runs ----------------------------------------------------------

def runs(store, at, *rows):
    """rows oldest first; each a dict source_id -> code."""
    for n, codes in enumerate(rows):
        started = at - timedelta(minutes=30 * (len(rows) - n))
        store.db.execute('INSERT INTO runs(started_at,finished_at,errors) VALUES (?,?,?)',
                         (started.isoformat(), (started + timedelta(minutes=10)).isoformat(),
                          json.dumps([{'source_id': k, 'code': v} for k, v in codes.items()])))
    store.db.commit()


T, B = {'slow': 'source_timeout'}, {'slow': 'source_backoff'}


def test_a_host_unanswered_six_times_sits_out_three_runs_then_is_probed(store, at):
    runs(store, at, *[T] * 5)
    assert backoff_sources(store) == set()
    runs(store, at, T)
    assert backoff_sources(store) == {'slow'}
    runs(store, at, B, B)
    assert backoff_sources(store) == {'slow'}
    runs(store, at, B)
    assert backoff_sources(store) == set()  # probe
    runs(store, at, T)
    assert backoff_sources(store) == {'slow'}  # failed probe: three more runs out
    runs(store, at, {})
    assert backoff_sources(store) == set()  # answered: back to normal


@pytest.mark.parametrize('code', ['source_http_403', 'source_robots_disallowed', 'source_tls_failed',
                                  'source_reader_failed', 'source_not_current'])
def test_refusals_and_reader_errors_never_back_off(store, at, code):
    runs(store, at, *[{'slow': code}] * 10)
    assert backoff_sources(store) == set()


def test_a_backed_off_source_gets_no_request_and_keeps_its_code(tmp_path, at, monkeypatch, store):
    config = {'version': 1, 'venues': [], 'sources': [
        source(id='slow', url='https://slow.isparta.gov.tr/', reader='article', link_selector='a', detail_path='/x')]}
    path = tmp_path / 'sources.json'
    path.write_text(json.dumps(config), encoding='utf-8')
    fetcher = Mock()
    collection = collect_sources(path, at=at, fetcher=fetcher, backoff={'slow'})
    assert fetcher.get.call_count == 0
    [row] = collection['source_health']
    assert row['status'] == 'failed' and row['errors'] == [{'stage': 'listing_or_calendar', 'code': 'backoff'}]
    ingest(store, collection, config['sources'], at)
    assert json.loads(store.rows('SELECT errors FROM runs')[0]['errors']) == [{'source_id': 'slow', 'code': 'source_backoff'}]


# --- two-day failure streak on the panel and in the watch issue -----------------

def test_unreadable_sources_include_readers_that_never_produced_an_item(store, at):
    sources = [{'id': 'valilik'}, {'id': 'blocked', 'quiet_acknowledged': 'Bulut 403'}, {'id': 'recent'},
               {'id': 'healed'}]
    old = [{'valilik': 'source_reader_failed', 'blocked': 'source_http_403', 'healed': 'source_timeout'}] * 97
    runs(store, at, *old, *[{'valilik': 'source_backoff', 'blocked': 'source_http_403', 'recent': 'source_timeout'}] * 3)
    rows = {r['source_id']: r for r in unreadable_sources(store, sources, at)}
    assert set(rows) == {'valilik', 'blocked'}
    # The newest real reader error, not the backoff placeholder.
    assert rows['valilik']['code'] == 'source_reader_failed' and rows['blocked']['code'] == 'source_http_403'
    assert rows['valilik']['acknowledged'] is False and rows['blocked']['acknowledged'] is True
    assert parse_date(rows['valilik']['failing_since']) == at - timedelta(minutes=30 * 100)


def test_watch_reports_only_unacknowledged_unreadable_sources(at):
    snapshot = {'demo': False, 'runs': [{'finished_at': at.isoformat()}], 'source_health': [{'status': 'ok'}] * 10,
                'unreadable_sources': [
                    {'source_id': 'isparta-valilik', 'failing_since': (at - timedelta(days=3)).isoformat(),
                     'code': 'source_reader_failed', 'acknowledged': False},
                    {'source_id': 'aedas-planli', 'failing_since': (at - timedelta(days=9)).isoformat(),
                     'code': 'source_timeout', 'acknowledged': True},
                    {'source_id': 'x', 'failing_since': 'bad', 'code': 'source_timeout', 'acknowledged': False},
                    {'source_id': 'y', 'failing_since': at.isoformat(), 'code': '<b>', 'acknowledged': False}]}
    assert evaluate(snapshot, at) == ['source_unreadable']
    failing = unreadable(snapshot)
    assert [f[0] for f in failing] == ['isparta-valilik']
    api = Mock()
    api.call.side_effect = lambda method, path, **kw: [] if method == 'GET' else {}
    assert notify(api, ['source_unreadable'], at, (), failing) == 'opened'
    body = api.call.call_args_list[-1].kwargs['json']['body']
    assert '`isparta-valilik`: `source_reader_failed`' in body and 'aedas' not in body
    with pytest.raises(ValueError):
        notify(api, ['source_unreadable'], at, (), [('bad id!', 'source_timeout', '2026-12-10')])
