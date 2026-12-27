import json
from datetime import datetime
from pathlib import Path

import pytest

from isparta.readers import TZ
from isparta.research import assess, same_story
from isparta.runtime import category
from isparta.scope_readers import listed_sessions, listing_entries

CONFIG = json.loads((Path(__file__).parents[1]/'config/research-sources.json').read_text(encoding='utf8'))
SOURCES = {s['id']: s for s in CONFIG['sources']}
AT = datetime(2026, 11, 1, 10, tzinfo=TZ)
TICKETS = 'https://biletinial.com/tr-tr/muzik/ozbi-konseri'
CALENDAR = 'https://etkinlik.io/etkinlik/306424/jefe'


def session(region='Isparta', start='2026-11-04T21:30:00+03:00', **values):
    return {'@context': 'https://schema.org', '@type': 'Event', 'name': 'Ozbi Konseri', 'startDate': start,
            'description': 'Ozbi, şarkılarını hayranlarıyla birlikte hep bir ağızdan seslendirecek.',
            'image': 'https://cdn.example.org/ozbi.jpg', 'eventStatus': 'https://schema.org/EventScheduled',
            'location': {'@type': 'Place', 'name': 'Isparta Holly Stone',
                         'address': {'streetAddress': 'Süleyman Demirel Cd. No:81', 'addressRegion': region}},
            'offers': {'price': 900.0, 'priceCurrency': 'TRY', 'availability': 'https://schema.org/InStock'},
            'organizer': {'@type': 'Organization', 'name': 'İyi Yapım'}, **values}


SHOWN = '<p>04 Kasım Çarşamba · 21:30 Isparta Holly Stone · Isparta</p>'


def page(*records, title='Ozbi Konseri', extra=SHOWN):
    return ('<html><body><h1>' + title + '</h1><dl><dt>Yaş Sınırı</dt><dd>18+</dd></dl>'
            '<script type="application/ld+json">' + json.dumps(list(records), ensure_ascii=False) + '</script>'
            + extra + '</body></html>')


def calendar_page(region='Isparta', genre='Konser', ticket=True):
    event = {'@type': 'Event', 'name': 'Jefe', 'startDate': '2026-11-18T22:00:00+03:00',
             'description': 'Jefe, 18 Kasım akşamı Holly Stone Isparta sahnesinde sizlerle.',
             'eventStatus': 'https://schema.org/EventScheduled',
             'location': {'name': 'Holly Stone Isparta', 'address': {'addressRegion': region}}}
    crumbs = {'@type': 'BreadcrumbList', 'itemListElement': [
        {'name': name} for name in ('Ana Sayfa', 'Isparta', genre, 'Parti ve Canlı Müzik', 'Jefe')]}
    link = '<a href="https://etkinlik.io/redirect-ticket-url/306424?token=x">Bilet Al</a>' if ticket else ''
    return ('<h1>Jefe</h1><script type="application/ld+json">' + json.dumps([crumbs, event], ensure_ascii=False)
            + '</script>' + link + '<a href="https://etkinlik.io/redirect-ticket-url/999">Bilet Al</a>')


def test_touring_show_keeps_only_its_isparta_session():
    rows = listed_sessions(page(session('İzmir', '2026-10-31T22:00:00+03:00'), session(),
                                session('Denizli', '2026-11-05T22:00:00+03:00')), TICKETS, SOURCES['biletinial-isparta'])
    assert [r['start'] for r in rows] == ['2026-11-04T21:30:00+03:00']
    row = rows[0]
    assert row['location'] == 'Isparta Holly Stone · Süleyman Demirel Cd. No:81 · Isparta'
    assert row['organizer'] == 'İyi Yapım' and row['price'] == 900.0 and row['currency'] == 'TRY'
    assert row['ticket_platform'] == 'Biletinial' and row['source_event_category'] == 'concert'
    assert row['audience'] == {'kind': 'ticketed', 'evidence': 'Biletli etkinlik. Yaş sınırı 18+.', 'minimum_age': 18}
    assert row['end'] == row['start'] and row['time_known'] is True and row['parser_holds'] == []


def test_show_without_an_isparta_session_yields_nothing():
    assert listed_sessions(page(session('İzmir')), TICKETS, SOURCES['biletinial-isparta']) == []


@pytest.mark.parametrize('values,hold', [
    ({'eventStatus': 'https://schema.org/EventCancelled'}, 'ticket_session_not_scheduled'),
    ({'offers': {'price': 900, 'priceCurrency': 'TRY', 'availability': 'https://schema.org/SoldOut'}},
     'ticket_availability_unconfirmed_or_sold_out'),
])
def test_unsold_or_cancelled_session_is_held(values, hold):
    assert hold in listed_sessions(page(session(**values)), TICKETS, SOURCES['biletinial-isparta'])[0]['parser_holds']


@pytest.mark.parametrize('offset', ['+03:00', '+00:00'])
def test_the_printed_clock_survives_the_offset_a_server_appends(offset):
    row = listed_sessions(page(session(start='2026-11-04T21:30:00' + offset)), TICKETS, SOURCES['biletinial-isparta'])[0]
    assert row['start'] == '2026-11-04T21:30:00+03:00' and row['parser_holds'] == []


def test_a_record_three_hours_ahead_takes_the_visible_row():
    row = listed_sessions(page(session(start='2026-11-05T00:30:00+03:00', endDate='2026-11-05T02:00:00+03:00')), TICKETS,
                          SOURCES['biletinial-isparta'])[0]
    assert row['start'] == '2026-11-04T21:30:00+03:00' and row['end'] == '2026-11-04T23:00:00+03:00'
    assert row['parser_holds'] == []


def test_two_sessions_at_one_venue_keep_their_own_rows():
    rows = '<p>14 Kasım Cumartesi · 13:00 Isparta Holly Stone</p><p>14 Kasım Cumartesi · 15:00 Isparta Holly Stone</p>'
    found = listed_sessions(page(session(start='2026-11-14T16:00:00+03:00'), session(start='2026-11-14T15:00:00+03:00'), extra=rows),
                            TICKETS, SOURCES['biletinial-isparta'])
    assert sorted(r['start'][11:16] for r in found) == ['13:00', '15:00']


def test_both_server_answers_are_one_stored_session():
    first, second = (listed_sessions(page(session(start='2026-11-04T21:30:00' + offset)), TICKETS,
                                     SOURCES['biletinial-isparta'])[0] for offset in ('+03:00', '+00:00'))
    shifted = listed_sessions(page(session(start='2026-11-05T00:30:00+03:00')), TICKETS, SOURCES['biletinial-isparta'])[0]
    assert first['id'] == second['id'] == shifted['id']


@pytest.mark.parametrize('extra', ['', '<p>04 Kasım Çarşamba · 20:30 Isparta Holly Stone · Isparta</p>'])
def test_a_clock_the_visible_page_does_not_show_is_held(extra):
    row = listed_sessions(page(session(), extra=extra), TICKETS, SOURCES['biletinial-isparta'])[0]
    assert row['parser_holds'] == ['session_clock_unconfirmed']


# Rows of https://biletinial.com/tr-tr/tiyatro/olunce-ara as read on 28 Dec 2026.
CAMPAIGN = 'Aralıksız Aralık Kampanyası - %30 İndirim! 31.12.26 23:59 tarihine kadar geçerlidir.'
HALL = 'Isparta Belediyesi Kültür Merkezi Gül Salonu'


def new_row(day='OCA 27', campaign=CAMPAIGN, place='Isparta Çarşamba 2027', clock='20:30', venue=HALL):
    return f'<div>{day} {campaign} {place} · {clock} {venue} Organizasyon: CELEBIRITY Başlangıç Fiyatı 1.200 ₺ VIP 1.650 ₺</div>'


def new_session(start='2027-01-27T20:30:00+03:00'):
    return session(start=start, location={'@type': 'Place', 'name': HALL, 'address': {'addressRegion': 'Isparta'}})


OTHER = new_row('OCA 26', place='Antalya Salı 2027', venue='Antalya Türkan Şoray Kültür Merkezi')


@pytest.mark.parametrize('campaign', ['', CAMPAIGN])
@pytest.mark.parametrize('start', ['2027-01-27T20:30:00+03:00', '2027-01-27T23:30:00+03:00'])
def test_the_december_2026_row_confirms_the_session(campaign, start):
    row = listed_sessions(page(new_session(start), extra=OTHER + new_row(campaign=campaign)), TICKETS, SOURCES['biletinial-isparta'])[0]
    assert row['start'] == '2027-01-27T20:30:00+03:00' and row['parser_holds'] == []


@pytest.mark.parametrize('month,start,weekday', [
    ('ŞUB', '2027-02-11', 'Perşembe'), ('NİS', '2027-04-14', 'Çarşamba'), ('AĞU', '2027-08-13', 'Cuma'),
    ('EKİ', '2027-10-05', 'Salı'), ('KAS', '2027-11-07', 'Pazar'), ('ARA', '2027-12-04', 'Cumartesi')])
def test_short_month_names_follow_turkish_capitals(month, start, weekday):
    extra = new_row(f'{month} {int(start[-2:])}', place=f'Isparta {weekday} 2027')
    row = listed_sessions(page(new_session(start + 'T20:30:00+03:00'), extra=extra), TICKETS, SOURCES['biletinial-isparta'])[0]
    assert row['parser_holds'] == []


@pytest.mark.parametrize('extra', [
    new_row(clock='19:00'), new_row(venue='Başka Salon'), new_row(place='Isparta Çarşamba 2028'),
    new_row(place='Isparta Perşembe 2027'), new_row('OCA 28'), new_row('ŞUB 27'),
    # The day of one row and the clock of the next are not one session.
    new_row(clock='19:00', venue='Başka Salon') + new_row('OCA 28')])
def test_a_december_2026_row_of_another_session_confirms_nothing(extra):
    row = listed_sessions(page(new_session(), extra=extra), TICKETS, SOURCES['biletinial-isparta'])[0]
    assert row['parser_holds'] == ['session_clock_unconfirmed']


def test_records_of_another_show_are_not_borrowed():
    with pytest.raises(ValueError, match='ticket_event_schema_required'):
        listed_sessions(page(session(), title='Başka Konser'), TICKETS, SOURCES['biletinial-isparta'])


def test_calendar_event_is_ticketed_only_by_its_own_ticket_link():
    source = SOURCES['etkinlik-isparta']
    row = listed_sessions(calendar_page(), CALENDAR, source)[0]
    assert row['audience']['kind'] == 'ticketed' and row['fee'] == 'Ücret açıklanmamış'
    assert row['source_event_category'] == 'concert' and row['end'] == row['start']
    assert listed_sessions(calendar_page(ticket=False), CALENDAR, source)[0]['audience']['kind'] == 'unknown'


@pytest.mark.parametrize('genre,expected', [('Konser', 'concert'), ('Festival', 'festival'),
                                            ('Sahne Sanatları', 'theatre'), ('Spor', None)])
def test_calendar_genre_comes_from_the_events_own_breadcrumb(genre, expected):
    row = listed_sessions(calendar_page(genre=genre), CALENDAR, SOURCES['etkinlik-isparta'])[0]
    assert row.get('source_event_category') == expected


def test_supplied_genre_reaches_the_engine_category():
    row = listed_sessions(calendar_page(), CALENDAR, SOURCES['etkinlik-isparta'])[0]
    assert category(row) == 'concert'


def test_listing_page_is_not_read_as_a_show():
    html = ('<a href="/tr-tr/muzik/isparta">Isparta</a><a href="/tr-tr/muzik/ozbi-konseri">Ozbi</a>'
            '<a href="/tr-tr/tiyatro/oyun">Oyun</a>')
    rows = listing_entries(html, SOURCES['biletinial-isparta'], AT, 14)
    assert [r['url'] for r in rows] == [TICKETS]


def test_whole_short_calendar_is_read_without_rotation():
    html = ''.join(f'<a href="/etkinlik/{n}/etkinlik-{n}">x</a>' for n in range(1, 14))
    assert len(listing_entries(html, SOURCES['etkinlik-isparta'], AT, 14)) == 13


def test_concert_passes_research_gates():
    row = listed_sessions(page(session()), TICKETS, SOURCES['biletinial-isparta'])[0]
    assert assess(row, AT, CONFIG['venues'])['eligible_for_drafting'] is True


def test_same_session_on_two_listings_is_one_story():
    ticket = {'kind': 'event', 'source_id': 'biletinial-isparta', 'title': 'Ozbi Konseri', 'description': 'Birinci kaynak',
              'start': '2026-11-04T21:30:00+03:00', 'location': 'Isparta Holly Stone'}
    listing = {**ticket, 'source_id': 'etkinlik-isparta', 'title': 'Ozbi', 'description': 'İkinci kaynak',
               'location': 'Holly Stone Isparta'}
    assert same_story(ticket, listing)
    assert not same_story(ticket, {**listing, 'start': '2026-11-05T21:30:00+03:00'})
    assert not same_story(ticket, {**listing, 'title': 'Jefe'})
