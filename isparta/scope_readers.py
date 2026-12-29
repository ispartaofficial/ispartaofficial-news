"""Official archives, campus notices and reviewed ticket sessions.

Missing dates/participation facts stay missing. Parsing a poster announcement
does not pretend its picture has been read. Public HTML transport is decoded as
JSON/text only; JavaScript is never executed and no private API is used.
"""
from __future__ import annotations

from datetime import timedelta
import json
import re
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .readers import (base_item, canonical, dotted, norm, public_link, text,
                      timestamp, _audience, _fee)

WEEKDAYS = ('Pazartesi', 'Salı', 'Çarşamba', 'Perşembe', 'Cuma', 'Cumartesi', 'Pazar')
MONTHS = ('Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran', 'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık')


def html_text(value):
    return text(BeautifulSoup(str(value or ''), 'html.parser'))


def rss_entries(body, source, limit):
    """A reviewed RSS 2.0 listing: title and link of each item, nothing more.

    24 Dec 2026 (Isparta İl MEB): the feed's pubDate is the page's update time,
    not its publication time, so it never becomes a date here. The article page
    must print its own publication date.
    """
    try:
        root = ET.fromstring(body.strip())
    except ET.ParseError:
        raise ValueError('reviewed_feed_unreadable') from None
    rows, seen = [], set()
    for node in root.findall('./channel/item'):
        if source.get('listing_rss_category') and (node.findtext('category') or '').strip() != source['listing_rss_category']:
            continue
        url = public_link((node.findtext('link') or '').strip(), source['url'], same_host=True)
        label = text(node.findtext('title') or '')
        if not url or not label or url in seen or not re.fullmatch(source['detail_path'], urlsplit(url).path):
            continue
        seen.add(url)
        rows.append({'url': url, 'title': label, 'archive_date': None, 'archive_date_conflict': False})
    return rows[:limit]


def listing_entries(html, source, at, limit):
    """Dates are bound to the very same anchor as the reviewed title/URL.

    A reviewed `listing_card_selector` widens that binding to the one card
    holding the anchor (24 Dec 2026, SDÜ news archive: the date sits in a
    sibling cell). A card with links to two different articles gives no entry.
    """
    if source.get('listing_format') == 'rss':
        return rss_entries(html, source, limit)
    soup = BeautifulSoup(html, 'html.parser')
    entries = {}
    cards = {id(node) for node in soup.select(source['listing_card_selector'])} if source.get('listing_card_selector') else None
    for a in soup.select(source['link_selector']):
        url = public_link(a.get('href'), source['url'], same_host=True)
        if not url or not re.fullmatch(source['detail_path'], urlsplit(url).path):
            continue
        scope = a
        if cards is not None:
            scope = next((parent for parent in a.parents if id(parent) in cards), None)
            if scope is None or {public_link(link.get('href'), source['url'], same_host=True)
                                 for link in scope.select('a[href]')} != {url}:
                continue
        title_node = scope.select_one(source['listing_title_selector']) if source.get('listing_title_selector') else a
        label = text(title_node)
        if source.get('listing_title_before_break'):
            parts=[]
            for child in a.children:
                if getattr(child,'name',None)=='br':break
                parts.append(str(child))
            label=html_text(''.join(parts))
        dates = []
        if source.get('listing_date_selector'):
            dates = [dotted(text(n)) for n in scope.select(source['listing_date_selector'])]
        date = dates[0] if dates and all(d == dates[0] and d is not None for d in dates) else None
        entry = {'url':url, 'title':label, 'archive_date':date.isoformat() if date else None,
                 'archive_date_conflict':bool(dates and (date is None))}
        if url in entries and (entries[url]['archive_date'], entries[url]['title']) != (entry['archive_date'], entry['title']):
            entries[url]['archive_date_conflict'] = True
        else:
            entries.setdefault(url, entry)
    rows = list(entries.values())
    if source.get('discovery_order') == 'id_descending':
        # Only crawl priority; IDs never become a publication date.
        rows.sort(key=lambda r:int(re.search(r'/TR-(\d+)/', r['url'])[1]), reverse=True)
    if source.get('reader') in ('ticketing', 'listed_sessions') and len(rows) > limit:
        # Retain leading cards and rotate the rest. A permanently static first
        # page must not hide all other concerts. No dates inferred from labels.
        leading = min(4, limit)
        tail = rows[leading:]
        slot = int(at.timestamp() // 7200)
        offset = (slot * (limit-leading)) % len(tail)
        rows = rows[:leading] + (tail[offset:]+tail[:offset])[:limit-leading]
    return rows[:limit]


def ld_published(soup):
    """datePublished of the page's one schema.org NewsArticle (24 Dec 2026:
    DHA prints no date meta). Milliseconds are dropped. Never dateModified."""
    values = []
    for node in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(node.string or '')
        except ValueError:
            continue
        for entry in (data if isinstance(data, list) else data.get('@graph', [data]) if isinstance(data, dict) else []):
            if isinstance(entry, dict) and entry.get('@type') == 'NewsArticle':
                raw = str(entry.get('datePublished') or '')
                values.append(timestamp(re.sub(r'(:\d{2})\.\d{1,6}(?=Z|[+-]\d{2}:\d{2}$)', r'\1', raw)))
    return values[0] if len(values) == 1 else None


def _publication(soup, source):
    if source.get('date_format') == 'ld_published':
        return ld_published(soup)
    nodes = soup.select(source.get('date_selector', 'meta[name=datePublished]'))
    values = []
    for node in nodes:
        mode = source.get('date_format')
        raw = text(node) if mode in ('labelled', 'dotted_date', 'turkish_date') else node.get(source.get('date_attribute', 'content'))
        if mode == 'dotted_date':
            values.append(dotted(raw))
            continue
        if mode == 'turkish_date':
            from .district_readers import turkish_day
            values.append(turkish_day(raw))
            continue
        if mode == 'iso_date':
            values.append(timestamp(raw+'T00:00:00') if raw and re.fullmatch(r'20\d{2}-\d{2}-\d{2}', raw) else None)
            continue
        if source.get('date_format') == 'labelled':
            # "Yayın Tarihi: …" (SDÜ SKS) or "Yayın : …" (İl MEB, 24 Dec 2026).
            match = re.fullmatch(r'Yayın(?: Tarihi)?\s*:\s*(\d{1,2}[./]\d{1,2}[./]20\d{2}(?: \d{1,2}:\d{2})?)', raw)
            if match:
                values.append(dotted(match[1].replace('/','.')))
        else:
            values.append(timestamp(raw))
    return values[0] if values and all(d == values[0] and d is not None for d in values) else None


def archive_article(html, url, source, entry):
    soup = BeautifulSoup(html, 'html.parser')
    heading = soup.select_one(source['title_selector'])
    content = soup.select_one(source['body_selector'])
    if heading is None or content is None:
        raise ValueError('reviewed_official_article_structure_missing')
    explicit = _publication(soup, source)
    if source.get('body_exclude_selector'):
        # Reviewed page furniture inside the body (İl MEB: view count and the
        # update/publication stamps under the hero) is not article text.
        for node in content.select(source['body_exclude_selector']):
            node.decompose()
    paragraphs = [text(p) for p in content.select('p') if len(text(p)) > 25]
    description = ' '.join(paragraphs)
    if not description and source.get('body_text_fallback'):
        description = text(content)
    if len(description)>14000:
        raise ValueError('official_article_exceeds_budget')
    item = base_item(source, heading, description, kind='news', key=canonical(url), url=url)
    if norm(entry['title']) != norm(item['title']):
        item['parser_holds'].append('archive_title_does_not_match_article')
    archive = timestamp(entry.get('archive_date'))
    if entry.get('archive_date_conflict') or (explicit and archive and explicit.date() != archive.date()):
        item['parser_holds'].append('archive_and_article_dates_conflict')
    date = explicit or archive
    item.update(published_at=date.isoformat() if date else None,
                published_time_known=bool(explicit and source.get('date_format') not in ('date_only','dotted_date','iso_date','turkish_date')),
                publication_date_origin='article' if explicit else 'same_anchor_archive' if archive else 'missing',
                publication_date_evidence=url if explicit else source['url'] if archive else None)
    image = content.select_one('img[src]')
    item['image_candidate'] = public_link(image.get('src'), url) if image else None
    if not description:
        item['parser_holds'].append('source_body_missing')
    if source.get('jurisdiction') == 'Isparta':
        item['official_jurisdiction'] = 'Isparta'
        # 24 Dec 2026: a reviewed Isparta institution naming itself (SDÜ,
        # "İl Millî Eğitim Müdürlüğümüz") reports its own local activity even
        # where the city's name is not repeated. research.official_locality
        # still withholds a report that names another city.
        if source.get('locality_pattern') and re.search(source['locality_pattern'], norm(item['title'] + ' ' + description)):
            item['institution_locality'] = True
    return item


def campus_notice(html, url, source, entry):
    soup = BeautifulSoup(html, 'html.parser')
    heading = soup.select_one(source['title_selector'])
    content = soup.select_one(source['body_selector'])
    if heading is None or content is None:
        raise ValueError('reviewed_campus_notice_structure_missing')
    description = ' '.join(text(p) for p in content.select('p') if text(p))
    date = _publication(soup, source)
    item = base_item(source, heading, description, kind='event', key=canonical(url), url=url)
    image = content.select_one('img[src]')
    item.update(published_at=date.isoformat() if date else None,
                image_candidate=public_link(image.get('src'), url) if image else None,
                announcement_date_is_event_date=False, start=None, end=None, time_known=False,
                location=None, organizer=source['name'], audience=_audience(description), fee=_fee(description),
                source_content_type='poster_announcement' if len(description)<30 and image else 'campus_report_or_notice')
    item['parser_holds'].append('campus_session_details_require_corroboration')
    if date is None:
        item['parser_holds'].append('original_announcement_date_missing')
    if norm(entry['title']) != norm(item['title']):
        item['parser_holds'].append('archive_title_does_not_match_article')
    return item


def correlate_campus(items):
    """A matching, dated official calendar can corroborate a poster notice.

    Keep the calendar's restrictions and holds; an upload timestamp or a poster
    never approves or corrects a conflicting calendar. Ambiguous matches remain held.
    """
    for item in items:
        if 'campus_session_details_require_corroboration' not in item.get('parser_holds', []):
            continue
        calendar_id = 'sdu-calendar' if item['source_id']=='sdu-sks' else 'isubu-events'
        candidates = [c for c in items if c['source_id']==calendar_id and norm(c['title'])==norm(item['title']) and c.get('start')]
        if len(candidates) != 1:
            continue
        calendar = candidates[0]
        announced,start=timestamp(item.get('published_at')),timestamp(calendar.get('start'))
        if not announced or not start or not timedelta(0)<=start-announced<=timedelta(days=30):
            # Recurring generic titles must not link an old poster to a new year.
            continue
        item['corroborating_calendar_id'] = calendar['id']
        # The notice is evidence, never a second announcement of the same event.
        item['parser_holds'].append('corroborated_notice_use_calendar_record')
        calendar.setdefault('corroborating_sources', []).append(item['url'])


def culture_year_link(html, source, at):
    soup=BeautifulSoup(html,'html.parser')
    matches=[public_link(a.get('href'),source['url'],same_host=True)
             for a in soup.select('.inner_mid_left .art_loop .search_item a[href]')
             if text(a)==f'{at.year} Yılı']
    matches=[u for u in matches if u and re.fullmatch(r'/TR-\d+/20\d{2}-yili\.html',urlsplit(u).path)]
    if len(set(matches))>1:raise ValueError('ambiguous_current_year_archive')
    return matches[0] if matches else None


def culture_items(html,url,source,entry):
    soup=BeautifulSoup(html,'html.parser')
    heading=soup.select_one('#pageTitle')
    content=soup.select_one('.inner_mid_left .in_sec_1 > .art_loop')
    if not heading or content is None:raise ValueError('culture_article_structure_missing')
    day,venue,segment,items=None,None,[],[]
    for p in content.select('p'):
        value=text(p)
        if not value:continue
        date=dotted(value)
        if date and re.fullmatch(r'\d{1,2}\.\d{1,2}\.20\d{2}',value):
            day,venue,segment=date,None,[]
            continue
        place=re.fullmatch(r'Yer\s*:\s*(.{3,300})',value,re.I)
        clock=re.fullmatch(r'Saat\s*:\s*(\d{1,2})[.:](\d{2})',value,re.I)
        if place:
            venue=place[1]
        elif clock and day and venue:
            try:start=day.replace(hour=int(clock[1]),minute=int(clock[2]))
            except ValueError:continue
            description=' '.join(segment)
            item=base_item(source,heading,description,kind='event',key=url+'|'+start.isoformat()+'|'+norm(venue),url=url)
            item.update(start=start.isoformat(),end=None,time_known=True,location=venue,
                        organizer=source['name'],audience=_audience(description),fee=_fee(description),
                        date_conflict=False,source_content_type='explicit_local_program_session')
            items.append(item)
            venue,segment=None,[]
        else:
            segment.append(value)
    if items:return items
    # Body dates and a folder's creation date never become publication dates.
    return [archive_article(html,url,source,entry)]


def public_transport(soup):
    chunks = []
    for script in soup.select('script'):
        match = re.fullmatch(r'self\.__next_f\.push\((\[.*\])\);?', script.get_text(), re.S)
        if not match:
            continue
        try:
            record = json.loads(match[1])
        except (ValueError, TypeError):
            continue
        if len(record)==2 and record[0]==1 and isinstance(record[1],str):
            chunks.append(record[1])
    data = ''.join(chunks).encode('utf8')
    if len(data)>2_000_000:
        raise ValueError('public_transport_exceeds_budget')
    pos, texts, objects, seen = 0, {}, [], 0
    while pos<len(data) and seen<3000:
        seen += 1
        match = re.match(rb'([0-9a-f]+):', data[pos:])
        if not match:
            newline=data.find(b'\n',pos)
            pos=newline+1 if newline>=0 else len(data)
            continue
        key=match[1].decode();pos+=match.end()
        length=re.match(rb'T([0-9a-f]+),',data[pos:])
        if length:
            size=int(length[1],16);pos+=length.end()
            if size>100000 or pos+size>len(data):
                raise ValueError('invalid_public_text_record')
            value=data[pos:pos+size].decode('utf8');pos+=size
            if key in texts and texts[key]!=value:
                raise ValueError('conflicting_public_text_record')
            texts[key]=value
            continue
        newline=data.find(b'\n',pos)
        stop=newline if newline>=0 else len(data)
        raw=data[pos:stop].decode('utf8')
        if raw.startswith(('[','{')):
            try:objects.append(json.loads(raw))
            except ValueError:pass
        pos=stop+1
    return texts,objects


def _walk(value):
    if isinstance(value,dict):
        yield value
        for child in value.values():yield from _walk(child)
    elif isinstance(value,list):
        for child in value:yield from _walk(child)


def _ticket_category(soup, title, url):
    """A provider genre belongs to this event only with its exact breadcrumb.

    Navigation links, recommendations, venue names and organizer names are not
    genre evidence. Unknown tags (for example Trendler) add no classification.
    """
    genres = {'tiyatro': 'theatre', 'konser': 'concert',
              'festival': 'festival', 'sinema': 'cinema'}
    found = set()
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            value = json.loads(script.get_text())
        except (ValueError, TypeError):
            continue
        for obj in _walk(value):
            if obj.get('@type') != 'BreadcrumbList':
                continue
            elements = obj.get('itemListElement')
            if not isinstance(elements, list) or len(elements) != 3:
                continue
            if any(not isinstance(e, dict) for e in elements):
                continue
            if [e.get('position') for e in elements] != [1, 2, 3]:
                continue
            terminal = elements[-1]
            if (norm(terminal.get('name')) != norm(title)
                    or public_link(terminal.get('item'), url, same_host=True) != canonical(url)):
                continue
            genre = elements[1]
            label = norm(genre.get('name'))
            expected = urlsplit(url).path.split('/etkinlik/')[0] + '/etiket/' + label
            link = public_link(genre.get('item'), url, same_host=True)
            if label in genres and link == urlsplit(url)._replace(path=expected, query='', fragment='').geturl():
                found.add(genres[label])
    return next(iter(found)) if len(found) == 1 else None


def ticket_sessions(html, url, source):
    soup=BeautifulSoup(html,'html.parser')
    heading=soup.select_one('h1')
    title=text(heading)
    if not title:
        raise ValueError('ticket_title_missing')
    event_category = _ticket_category(soup, title, url)
    slug=urlsplit(url).path.rstrip('/').split('/')[-1]
    texts,records=public_transport(soup)
    event_metadata=[o for record in records for o in _walk(record)
                    if o.get('slug')==slug and norm(o.get('eventName'))==norm(title) and 'thingsToKnow' in o]
    rules=[]
    for obj in event_metadata:
        raw=obj['thingsToKnow']
        value=texts.get(raw[1:]) if isinstance(raw,str) and re.fullmatch(r'\$[0-9a-f]+',raw) else raw
        if isinstance(value,str) and not value.startswith('$'):
            rules.append(html_text(value))
    # Every separate rules component must agree with the current event's rules.
    for record in records:
        for obj in _walk(record):
            if set(obj)=={'thingsToKnow'}:
                value=obj['thingsToKnow']
                value=texts.get(value[1:]) if isinstance(value,str) and re.fullmatch(r'\$[0-9a-f]+',value) else value
                if isinstance(value,str) and not value.startswith('$'):rules.append(html_text(value))
    conditions=rules[0] if rules and all(r==rules[0] and len(r)>30 for r in rules) else None
    schemas=[]
    for script in soup.select('script[type="application/ld+json"]'):
        try:value=json.loads(script.get_text())
        except (ValueError,TypeError):continue
        # Do not borrow Site/Organization.address or unrelated recommendation events.
        candidates=value if isinstance(value,list) else [value]
        schemas += [o for o in candidates if isinstance(o,dict) and o.get('@type')=='Event' and norm(o.get('name'))==norm(title)]
    if len(schemas)!=1:
        raise ValueError('unique_ticket_event_schema_required')
    parent=schemas[0]
    sessions=parent.get('subEvent') or [parent]
    if not isinstance(sessions,list) or len(sessions)>40:
        raise ValueError('ticket_session_budget_or_structure')
    organizers=[text(a) for a in soup.select('#organizator-section a[href^="/organizator/"] h4')]
    results=[]
    for session in sessions:
        if not isinstance(session,dict):raise ValueError('ticket_session_structure')
        offer=session.get('offers',{})
        offer=offer if isinstance(offer,dict) else {}
        session_url=public_link(offer.get('url'),url,same_host=True)
        if session_url and not re.fullmatch(re.escape(urlsplit(url).path.rstrip('/'))+r'(?:/seans/\d+)?',urlsplit(session_url).path):
            session_url=None
        item=base_item(source,title,'',kind='event',key=session_url or url+'|'+str(session.get('startDate')),url=session_url or url)
        if event_category:
            item['source_event_category'] = event_category
        loc=session.get('location',{})
        loc=loc if isinstance(loc,dict) else {}
        address=loc.get('address',{})
        address=address if isinstance(address,dict) else {}
        venue=' · '.join(filter(None,[text(loc.get('name')),text(address.get('streetAddress')),text(address.get('addressLocality'))]))
        # Source schema commonly calls the ticket platform the organizer. Only
        # the event's actual organizer section can supply that separate fact.
        description=''
        for obj in event_metadata:
            value=obj.get('summary')
            value=texts.get(value[1:]) if isinstance(value,str) and re.fullmatch(r'\$[0-9a-f]+',value) else value
            if isinstance(value,str):description=html_text(value);break
        item['description']=description or html_text(session.get('description'))
        start,end=timestamp(session.get('startDate')),timestamp(session.get('endDate'))
        price=offer.get('price')
        price_valid=type(price) in (int,float) and 0<=price<=100000 and offer.get('priceCurrency')=='TRY'
        age=re.search(r'\b(\d{1,2})\s+yaş\s+alti\b',norm(conditions)) if conditions else None
        item.update(start=start.isoformat() if start else None,end=end.isoformat() if end else None,
                    time_known=bool(start and 'T' in str(session.get('startDate'))),location=venue or None,
                    organizer='; '.join(dict.fromkeys(organizers)) or None,ticket_platform='Bubilet',
                    audience={'kind':'ticketed' if conditions else 'unknown','evidence':conditions,
                              'minimum_age':int(age[1]) if age else None},
                    fee=f'Kaynak seans fiyatı: {price:g} TL' if price_valid else 'Ücret açıklanmamış',
                    price=price if price_valid else None,currency='TRY' if price_valid else None,
                    price_basis='listed_session_price_subject_to_ticket_conditions',
                    date_conflict=False)
        images=session.get('image') or parent.get('image') or []
        images=[images] if isinstance(images,str) else images
        item['image_candidate']=public_link(images[0],url) if isinstance(images,list) and images else None
        status=str(session.get('eventStatus','')).split('/')[-1]
        if status!='EventScheduled':item['parser_holds'].append('ticket_session_not_scheduled')
        availability=str(offer.get('availability','')).split('/')[-1]
        if availability!='InStock':item['parser_holds'].append('ticket_availability_unconfirmed_or_sold_out')
        if not conditions:item['parser_holds'].append('ticket_participation_conditions_unconfirmed')
        if not organizers:item['parser_holds'].append('actual_organizer_unconfirmed')
        if not session_url:item['parser_holds'].append('ticket_session_url_unconfirmed')
        results.append(item)
    return results


def _listed_category(events, breadcrumbs, source):
    if source.get('event_category'):
        return source['event_category']
    genres = {'konser': 'concert', 'festival': 'festival', 'festivaller': 'festival',
              'sinema': 'cinema', 'sahne sanatlari': 'theatre'}
    for crumbs in breadcrumbs:
        names = [norm(e.get('name')) for e in crumbs.get('itemListElement', []) if isinstance(e, dict)]
        # Ana Sayfa / Isparta / Konser / ... / the event's own title.
        if len(names) >= 4 and names[1] == 'isparta' and names[2] in genres and names[-1] == norm(events[0].get('name')):
            return genres[names[2]]
    return None


def _age_limit(soup):
    for label in soup.select('dt'):
        if norm(label) == 'yaş siniri':
            value = label.find_next_sibling('dd')
            match = re.fullmatch(r'(\d{1,2})\+', text(value)) if value else None
            return int(match[1]) if match else None
    return None


def wall_clock(value):
    """The printed local clock, without the offset a server appended to it."""
    match = re.match(r'20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}', str(value or ''))
    return timestamp(match[0]) if match else None


def shown_session(page, start, venue):
    """The session row buyers see: `04 Kasım Çarşamba · 21:30 Isparta Holly Stone`.

    Biletinial's structured clock can run three hours ahead: on 31 Oct one session
    read 20:30 in one run and 23:30 in the next. The visible row decides; a record
    that matches no row is held rather than guessed.

    27 Dec 2026: the row became `OCA 27 [campaign text] Isparta Çarşamba 2027 ·
    20:30 Venue`. Month, day, weekday, year, clock and venue must all belong to
    one row; the text between them may not contain another session's clock.
    """
    if not venue:
        return None
    for clock in (start, start - timedelta(hours=3)):
        month = MONTHS[clock.month - 1]
        short = month[:3].replace('i', 'İ').replace('ı', 'I').upper()
        shown = rf'· {clock:%H:%M} {re.escape(venue)}(?!\w)'
        if (re.search(rf'\b0?{clock.day} {month} \S+ {shown}', page)
                or re.search(rf'(?<!\S){short} 0?{clock.day} (?:(?!· \d{{2}}:\d{{2}} ).){{1,300}}?'
                             rf'(?<!\S){WEEKDAYS[clock.weekday()]} {clock.year} {shown}', page)):
            return clock
    return None


def listed_sessions(html, url, source):
    """One show's sessions from its page's own per-session Event records.

    A touring show's page lists every city. Only a record whose address names
    Isparta becomes an item; being on the city listing proves nothing by itself.
    """
    soup = BeautifulSoup(html, 'html.parser')
    title = text(soup.select_one('h1'))
    if not title:
        raise ValueError('ticket_title_missing')
    found = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            found += list(_walk(json.loads(script.get_text())))
        except (ValueError, TypeError):
            continue
    events = [o for o in found if o.get('@type') == 'Event' and norm(o.get('name')) == norm(title)]
    # 29 Dec 2026: Kuyucaklı Yusuf's tour reached 41 dates and the whole play was
    # refused. Only Isparta's own sessions leave this reader, so the bound is wide.
    if not events or len(events) > 200:
        raise ValueError('ticket_event_schema_required')
    category = _listed_category(events, [o for o in found if o.get('@type') == 'BreadcrumbList'], source)
    age = _age_limit(soup)
    page = text(soup)
    identifier = re.search(r'/(\d+)/', urlsplit(url).path)
    sold_here = bool(source.get('ticket_link') and identifier
                     and soup.select_one(f'a[href*="{source["ticket_link"]}{identifier[1]}"]'))
    results = []
    for session in events:
        place = session.get('location')
        place = place if isinstance(place, dict) else {}
        address = place.get('address')
        address = address if isinstance(address, dict) else {}
        if norm(address.get('addressRegion')) != 'isparta':
            continue
        offer = session.get('offers')
        offer = offer if isinstance(offer, dict) else {}
        start, end = wall_clock(session.get('startDate')), wall_clock(session.get('endDate'))
        shown = shown_session(page, start, text(place.get('name'))) if source.get('session_text') and start else None
        if shown:
            start, end = shown, end and end - (start - shown)
        item = base_item(source, title, html_text(session.get('description')), kind='event',
                         key=url + '|' + (start.isoformat() if start else str(session.get('startDate'))), url=url)
        if category:
            item['source_event_category'] = category
        if source.get('session_text') and not shown:
            item['parser_holds'].append('session_clock_unconfirmed')
        price = offer.get('price')
        price_valid = type(price) in (int, float) and 0 <= price <= 100000 and offer.get('priceCurrency') == 'TRY'
        organizer = session.get('organizer')
        organizer = text(organizer.get('name')) if isinstance(organizer, dict) else None
        ticketed = bool(offer) or sold_here
        evidence = ('Biletli etkinlik.' + (f' Yaş sınırı {age}+.' if age else '')) if ticketed else None
        item.update(start=start.isoformat() if start else None,
                    end=(end or start).isoformat() if start else None,
                    time_known=bool(start and 'T' in str(session.get('startDate'))),
                    location=' · '.join(filter(None, [text(place.get('name')), text(address.get('streetAddress')),
                                                      text(address.get('addressRegion'))])) or None,
                    organizer=organizer or None, ticket_platform=source.get('ticket_platform'),
                    audience={'kind': 'ticketed' if ticketed else 'unknown', 'evidence': evidence, 'minimum_age': age},
                    fee=f'Kaynak seans fiyatı: {price:g} TL' if price_valid else 'Ücret açıklanmamış',
                    price=price if price_valid else None, currency='TRY' if price_valid else None,
                    price_basis='listed_session_price_subject_to_ticket_conditions', date_conflict=False)
        image = session.get('image')
        item['image_candidate'] = public_link(image, url) if isinstance(image, str) else None
        if str(session.get('eventStatus', '')).split('/')[-1] != 'EventScheduled':
            item['parser_holds'].append('ticket_session_not_scheduled')
        if offer and str(offer.get('availability', '')).split('/')[-1] != 'InStock':
            item['parser_holds'].append('ticket_availability_unconfirmed_or_sold_out')
        results.append(item)
    return results
