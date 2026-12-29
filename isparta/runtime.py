"""City boundary around the reused production engine; no imported state/secrets."""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import timedelta
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

from news_engine.domain import CATEGORIES, TZ, digest, now, normalized, parse_date
from news_engine.editor import caption, excerpt, locality_proof, news_body, verify
from news_engine.pipeline import export
from news_engine.security import ITEM_FIELDS, assert_no_secrets, validate_state
from news_engine.store import Store
from news_engine.timeliness import with_validity
from .research import collect_sources, public_report

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = 'ispartaofficial/ispartaofficial-news'
SITE = 'https://ispartaofficial.github.io/ispartaofficial-news'
TICKET_SOURCES = ('bubilet-isparta', 'biletinial-isparta', 'biletinial-isparta-sahne', 'etkinlik-isparta')
PENDING_NEWS_AGE = timedelta(hours=48)
PENDING_NEWS_CAP = 6
PENDING_EVENT_CAP = 20


# Local press covers the whole region, so each article must prove its own
# Isparta locality; institutional sources are local by reviewed scope.
# 24 Dec 2026: a news agency and its re-publishers cover the whole country.
PRESS = ('ispartamanset', 'yalvachaber', 'bomba32', 'demokrat32', 'uyan32', 'haber32', 'kanal32', 'ajans32', 'davrazhaber',
         'haberler-isparta', 'sondakika-isparta', 'dha-isparta')


PHOTO_PERMISSION_FIELDS = ('granted_by', 'recorded_on', 'scope', 'condition', 'owner_statement', 'credits')


def photo_credits(config):
    """The owner's common photo permission: a credit for every reviewed source."""
    # A source the record does not name is credited under its registry name:
    # no photograph of any source appears without a credit line.
    from .research import reviewed_sources
    record = config.get('photo_permission_all', {})
    if record and (not isinstance(record, dict) or set(record) != set(PHOTO_PERMISSION_FIELDS)
            or not all(isinstance(record[k], str) and record[k].strip() for k in PHOTO_PERMISSION_FIELDS[:-1])
            or not isinstance(record['credits'], dict)
            or not all(isinstance(v, str) and 2 <= len(v.strip()) <= 80 and '\n' not in v for v in record['credits'].values())):
        raise ValueError('Reviewed photo permission record required')
    named = record.get('credits', {}) if record else {}
    return {s['id']: named.get(s['id']) or s['name'] for s in reviewed_sources(config)}


def sources_for_engine(config):
    """Reviewed registry only; campus feed origins don't grant arbitrary trust."""
    from .research import reviewed_sources
    # 24 Dec 2026, owner: "Tüm kaynaklardan fotoğraf iznimiz var" / "Tüm
    # mevcut kaynaklar bugün ki ler dahil". One recorded permission names the
    # credit line every source's photograph must carry (news_engine.source_photos).
    credits = photo_credits(config)
    result = []
    for source in reviewed_sources(config):
        from .source_images import profile as photo_profile
        result.append({**source, **photo_profile(source), 'photo_credit': credits[source['id']],
                       'enabled': True, 'trusted': True, 'access': 'robots',
                       'kind': 'html', 'article_selector': source.get('body_selector', 'article'),
                       'reviewed_local_scope': source['id'] not in PRESS})
    return result


def category(row):
    # A venue or incidental body detail doesn't identify the main subject.
    # For example, land-sale text can mention sports facilities without being
    # sports news. News uses only explicit headline cues. Ticket event genres
    # come from an exact event-bound provider breadcrumb, never a venue name.
    if row['kind'] == 'event' and row['source_id'] in TICKET_SOURCES:
        supplied = row.get('source_event_category')
        if supplied in ('theatre', 'concert', 'festival', 'cinema'):
            return supplied
    value = normalized(row['title'])
    words = (('outage', r'\bkesinti\w*'), ('theatre', r'\btiyatro\w*'),
             ('concert', r'\bkonser\w*|\bcanli müzik\b'), ('festival', r'\bfestival\w*'),
             ('cinema', r'\bsinema\w*|\bfilm göster\w*'), ('sport', r'\bspor\w*|\bturnuva\w*'),
             ('family', r'\bçocuk oyunu\b'),
             ('culture', r'\bsergi\w*|\batölye\w*|\bsöyleşi\w*'),
             ('transport', r'\bulaşim\w*|\btrafik\w*|\basfalt\w*'))
    if row['kind'] == 'event':
        words += (('education', r'\b(?:eğitim|kurs|seminer|konferans)(?:i|u|lar|lari|ler|leri)?\b'),)
    return next((label for label, pattern in words if re.search(pattern, value)),
                'event' if row['kind'] == 'event' else 'municipality' if 'belediye' in row['source_id'] else 'news')


def participation(row):
    evidence = row.get('audience', {}).get('evidence') or ''
    # Preserve literal relevant sentences, never turn a restricted invite public.
    sentences = re.split(r'(?<=[.!?])\s+|\n+', evidence)
    relevant = [s for s in sentences if re.search(
        r'öğrenci|üye|başvuru|kayıt|kontenjan|halka açık|herkese açık|yaş|kimlik|davetiye', s, re.I)]
    if not relevant:
        relevant = [s for s in sentences if re.search(r'bilet gereklidir|biletli|bilete tabidir', s, re.I)]
    return ' '.join(relevant) or ('Herkese açık' if row.get('audience', {}).get('kind') == 'public' else '')


def adapt(row):
    if 'description' not in row:
        raise ValueError('Full source collection required; public excerpts are not verification evidence')
    fields = {k: deepcopy(v) for k, v in row.items() if k in ITEM_FIELDS}
    fields.update(identity='https://' + urlsplit(row['url']).hostname + '/#isparta-record-' + row['id'],
                  sources=[row['url']], category=category(row),
                  verification_holds=list(row.get('holds', [])))
    if row['kind'] == 'event':
        fields.update(status='scheduled', audience_kind=row.get('audience', {}).get('kind', 'unknown'),
                      participation=participation(row),
                      free=True if row.get('fee') == 'Ücretsiz' else None)
        # An absent end clock is never filled with the publication timestamp.
        fields.setdefault('end', fields.get('start'))
        if len(fields['participation']) > 500:
            fields['verification_holds'].append('participation_conditions_exceed_card_budget')
        if type(row.get('price')) in (int, float):
            fields['price'] = str(row['price'])
    if row.get('publisher_locality') is True:
        # The paper filed it under Isparta (research.publisher_locality); bound to this text.
        fields['local_evidence'] = locality_proof(fields)
    return with_validity(fields)


def ingest(store, collection, sources, at):
    source_map = {s['id']: s for s in sources}
    # A partial read still confirms what it read. An unread story loses its
    # reobservation below, so one bad page cannot hold the rest of its source.
    # A failed reader keeps its listing error code (fixed identifiers, no URL),
    # so a cloud-only block can be told apart from a broken reader.
    errors = [{'source_id': h['id'], 'code': next((f"source_{e['code']}" for e in h['errors']
                                                   if e.get('stage') == 'listing_or_calendar'), 'source_not_current')}
              for h in collection['source_health'] if h['status'] in ('failed', 'empty')]
    with store.db:
        run_id = store.db.execute('INSERT INTO runs(started_at) VALUES(?)', (at.isoformat(),)).lastrowid
    accepted = 0
    accepted_by_source = {}
    stored_keys = set()
    for row in collection['items']:
        item = adapt(row)
        source = source_map.get(item['source_id'], {})
        reason = verify(item, source, at)
        if reason:
            store.withhold(row['id'], reason, at.isoformat())
            # A new source hold must revoke an older pending preparation in
            # this same run, even if it was eligible less than one hour ago.
            key = digest(item['kind'] + ':' + item['identity'])
            with store.db:
                old = store.rows('SELECT payload FROM items WHERE id=?', (key,))
                if old:
                    payload = json.loads(old[0]['payload'])
                    payload['verification_holds'] = [reason]
                    store.db.execute('UPDATE items SET payload=? WHERE id=?', (json.dumps(payload, ensure_ascii=False), key))
                store.db.execute("UPDATE posts SET status='blocked_source' WHERE item_id=? AND status IN ('prepared','blocked_source')", (key,))
            continue
        # The full body was checked above. Persist only a bounded display excerpt;
        # don't expose the full third-party article in a public state branch.
        item['description'] = excerpt(news_body(item) if item['kind'] == 'news' else item['description'], 600)
        # The full text proved locality above; the excerpt may not repeat the
        # place name. Bind that result to the stored text (editor.locality_proof).
        item.pop('local_evidence', None)
        if not source.get('reviewed_local_scope') and verify(item, source, at) == 'not_local':
            item['local_evidence'] = locality_proof(item)
        assert_no_secrets(item)
        stored, _ = store.upsert(item, at.isoformat())
        if stored != digest(item['kind'] + ':' + item['identity']):
            # Another reviewed source re-observed an existing story through the
            # cross-source duplicate path. Its current verification lifts only
            # the reobservation hold; every content/verification hold stays.
            with store.db:
                old = store.rows('SELECT payload FROM items WHERE id=?', (stored,))
                payload = json.loads(old[0]['payload'])
                holds = payload.get('verification_holds') or []
                if 'not_reobserved_current_run' in holds:
                    payload['verification_holds'] = [h for h in holds if h != 'not_reobserved_current_run']
                    store.db.execute('UPDATE items SET payload=? WHERE id=?',
                                     (json.dumps(payload, ensure_ascii=False), stored))
        stored_keys.add(stored)
        accepted += 1
        accepted_by_source[item['source_id']] = accepted_by_source.get(item['source_id'], 0) + 1
    observed = {digest(row['kind'] + ':' + adapt(row)['identity']) for row in collection['items']} | stored_keys
    with store.db:
        for previous in store.items():
            if previous['id'] in observed:
                continue
            payload = {k: v for k, v in previous.items() if k in ITEM_FIELDS}
            payload['verification_holds'] = ['not_reobserved_current_run']
            store.db.execute('UPDATE items SET payload=? WHERE id=?',
                             (json.dumps(payload, ensure_ascii=False), previous['id']))
            store.db.execute("UPDATE posts SET status='blocked_source' WHERE item_id=? AND status IN ('prepared','blocked_source')", (previous['id'],))
    with store.db:
        for h in collection['source_health']:
            n = accepted_by_source.get(h['id'], 0)
            store.db.execute('INSERT OR REPLACE INTO source_health VALUES(?,?,?,?,?,?,?)',
                (h['id'], at.isoformat(), {'parsed': 'ok', 'partial': 'partial', 'empty': 'empty'}.get(h['status'], 'failed'),
                 h['parsed_items'], n, len(h['errors']), h.get('latest_published_at')))
        store.db.execute('UPDATE runs SET finished_at=?,collected=?,errors=? WHERE id=?',
                         (at.isoformat(), len(collection['items']), json.dumps(errors), run_id))
        store.db.execute('DELETE FROM runs WHERE id NOT IN (SELECT id FROM runs ORDER BY id DESC LIMIT 100)')
    return accepted


def pending_news(store, at):
    """Unpublished stories to read again by address, newest first per source."""
    waiting = {p.get('item_id') for p in store.posts() if p['kind'] == 'news' and not p.get('publish_format')
               and p['status'] in ('prepared', 'blocked_source')}
    recent = []
    for item in store.items('news'):
        published = parse_date(item.get('published_at'))
        if item['id'] in waiting and published and at - PENDING_NEWS_AGE <= published <= at:
            recent.append((published, item))
    pending = {}
    for _, item in sorted(recent, key=lambda row: row[0], reverse=True):
        urls = pending.setdefault(item['source_id'], [])
        if len(urls) < PENDING_NEWS_CAP:
            urls.append(item['url'])
    return pending


def pending_events(store, at):
    """Upcoming shows with an unpublished card, soonest first per source."""
    # A digest ("Isparta ve Çevresinde Bu Hafta") names several items and has no
    # item_id of its own: a waiting one stopped every run on 30 Dec 2026.
    waiting = {p.get('item_id') for p in store.posts() if p['status'] in ('prepared', 'blocked_source')}
    upcoming = [(start, item) for item in store.items('event') if item['id'] in waiting
                and (start := parse_date(item.get('start'))) and start > at]
    pending = {}
    for _, item in sorted(upcoming, key=lambda row: row[0]):
        urls = pending.setdefault(item['source_id'], [])
        if item['url'] not in urls and len(urls) < PENDING_EVENT_CAP:
            urls.append(item['url'])
    return pending


# 13 Dec 2026: a source that timed out or dropped the connection in each of its
# last BACKOFF_AFTER attempts sits out PROBE_EVERY - 1 runs and is probed in the
# next one (about every two hours), so a dead host cannot slow every run. HTTP
# refusals, robots and TLS failures never enter this streak: they cost no wait
# and are reported as they are.
BACKOFF_AFTER = 6
PROBE_EVERY = 4
UNANSWERED = frozenset(('source_timeout', 'source_connection_failed'))


def backoff_sources(store):
    runs = [{e.get('source_id'): e.get('code') for e in json.loads(r['errors'] or '[]')}
            for r in store.rows('SELECT errors FROM runs WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 100')]
    result = set()
    for source_id in (runs[0] if runs else {}):
        skipped = failed = 0
        for codes in runs:
            code = codes.get(source_id)
            if code == 'source_backoff' and not failed:
                skipped += 1
            elif code in UNANSWERED:
                failed += 1
            elif code != 'source_backoff':
                break
        if failed >= BACKOFF_AFTER and skipped < PROBE_EVERY - 1:
            result.add(source_id)
    return result


def run(db_path, public_dir, config_path, *, at=None, fetcher=None, collection=None):
    at = at or now()
    if at.tzinfo is None:
        raise ValueError('Timezone-aware timestamp required')
    config = json.loads(Path(config_path).read_text(encoding='utf-8'))
    live_collection = collection is None
    store = Store(db_path)
    try:
        if live_collection:
            pending = pending_news(store, at)
            for source_id, urls in pending_events(store, at).items():
                pending[source_id] = pending.get(source_id, []) + urls
            collection = collect_sources(config_path, at=at, fetcher=fetcher, pending=pending,
                                         backoff=backoff_sources(store))
        if parse_date(collection['checked_at']) != at:
            raise ValueError('Collection must belong to this run')
        sources = sources_for_engine(config)
        accepted = ingest(store, collection, sources, at)
        from news_engine.schedule import prepare
        prepare(store, at)
        if live_collection:
            from news_engine.pharmacy import refresh as refresh_pharmacy
            refresh_pharmacy(store, at)
            settings = json.loads((ROOT / 'config/runtime.json').read_text(encoding='utf-8'))
            if settings.get('weather_enabled') is True:
                from news_engine.weather import refresh_weather
                from news_engine.weather_backup import backup_reader
                refresh_weather(store, at, backup=backup_reader())
        assets = export(store, Path(public_dir), sources, at)
        validate_state(Path(db_path))
        report = public_report(collection)
        report['engine'] = {'version': 'isparta-core-port-v1', 'accepted_items': accepted,
            'prepared_parents': sum(p['status'] == 'prepared' and not p.get('publish_format') for p in store.posts()),
            'rendered_parents': len(assets), 'publishing_enabled': False,
            'publication_configured': json.loads((ROOT/'config/runtime.json').read_text(encoding='utf-8')).get('publishing_enabled') is True}
        return report
    finally:
        store.close()


def initial_launch_allowed(store, target, event):
    if event != 'workflow_dispatch' or not re.fullmatch(r'[a-f0-9]{24}', target):
        return False
    claims = [p for p in store.posts() if p['status'] in ('publishing','published','uncertain')]
    return all(p['id'] == target or p.get('parent_post_id') == target for p in claims)


# 12 Dec 2026 (run 48953656903): the publish job read data.json about a minute
# after Pages deployed and got the previous panel; the card prepared by that
# research had no assets in it, so the check ended `media_missing` and failed.
# The manifest is now read again (30 s, then 60 s) while it is older than the
# restored state's latest research run. This happens before any claim or Meta
# request, so it can never send anything twice.
MANIFEST_PAUSES = (30, 60)


def deployed_manifest(store, *, get=None, sleep=time.sleep):
    import requests
    get = get or requests.get
    latest = store.rows('SELECT started_at FROM runs WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1')
    latest = parse_date(latest[0]['started_at']) if latest else None
    for pause in (0, *MANIFEST_PAUSES):
        if pause:
            sleep(pause)
        try:
            response = get(SITE + '/data.json', timeout=(8, 25), allow_redirects=False)
            if response.status_code != 200 or len(response.content) > 8_000_000:
                continue
            manifest = response.json()
        except (requests.RequestException, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        generated = parse_date(manifest.get('generated_at')) if isinstance(manifest.get('generated_at'), str) else None
        if latest and (not generated or generated < latest):
            continue
        return manifest
    return None


def publish(db_path, public_dir):
    """Production core remains gated until independent account setup is verified."""
    profile = json.loads((ROOT/'config/runtime.json').read_text(encoding='utf-8'))
    if profile.get('publishing_enabled') is not True or profile.get('meta_connected') is not True:
        return {'status': 'disabled'}
    if os.getenv('GITHUB_REPOSITORY') != REPOSITORY or os.getenv('GITHUB_REF') != 'refs/heads/main':
        raise ValueError('Isparta main workflow required')
    from news_engine.instagram import Instagram, publish_automatic
    api = Instagram()
    if api.auth_mode != profile.get('instagram_auth_mode'):
        return {'status': 'authentication_mode_mismatch'}
    if not api.enabled():
        return {'status': 'disabled'}
    if reason := api.identity_problem('ispartaofficial'):
        return {'status': reason}
    # A separate runner reads only the public manifest; raw image bytes are
    # rechecked by the inherited deployed-asset gate immediately before writes.
    from news_engine.state_git import persist
    store = Store(db_path)
    try:
        manifest = deployed_manifest(store)
        if manifest is None:
            # Pages still serves an older panel: a wait, not a failure, and
            # recorded so a lasting one still alarms (operations.WAIT_ALARM).
            from news_engine.operations import record_check
            return record_check(store, {'status': 'media_not_deployed'}, now(), 'automatic')
        if manifest.get('demo') or manifest.get('brand', {}).get('version') != 'isparta-rose-v1':
            raise ValueError('Independent deployed Isparta manifest required')
        assets = {p['id']: p['assets'] for p in manifest['posts']}
        from news_engine.instagram import settle_expired
        settle_expired(store, api, now())
        # Real publication always checkpoints remotely before contacting Meta.
        target = os.getenv('INITIAL_POST_ID', '')
        if target:
            if not initial_launch_allowed(store, target, os.getenv('GITHUB_EVENT_NAME')):
                return {'status': 'already_claimed'}
            from news_engine.instagram import publish_requested
            result = publish_requested(store, now(), SITE, assets, target, adapter=api,
                                       checkpoint=lambda: persist(Path(db_path)), require_visual_review=True)
        else:
            result = publish_automatic(store, now(), SITE, assets, adapter=api,
                                       checkpoint=lambda: persist(Path(db_path)), require_visual_review=True)
            from news_engine.instagram import publish_outage_story
            result['outage_story'] = publish_outage_story(store, now(), SITE, assets, adapter=api,
                                                          checkpoint=lambda: persist(Path(db_path)),
                                                          require_visual_review=True)['status']
        from news_engine.operations import record_check
        return record_check(store, result, now(), 'automatic')
    finally:
        store.close()


def main():
    parser = argparse.ArgumentParser(description='Isparta independent source and production core')
    parser.add_argument('action', choices=('prepare', 'publish'))
    parser.add_argument('--db', type=Path, default=Path('state/platform.sqlite'))
    parser.add_argument('--public', type=Path, default=Path('dist'))
    parser.add_argument('--config', type=Path, default=ROOT/'config/research-sources.json')
    parser.add_argument('--report', type=Path, default=Path('state/research.json'))
    args = parser.parse_args()
    if args.action == 'publish':
        print(json.dumps(publish(args.db, args.public)))
        return
    report = run(args.db, args.public, args.config)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report['engine'], ensure_ascii=False))
    if summary_file := os.getenv('GITHUB_STEP_SUMMARY'):
        rows = ['## Isparta içerik hazırlığı', '',
                'Bu iş yalnız araştırır ve kart hazırlar. Sosyal teslim ayrı yayın işinde doğrulanır.', '',
                f"Araştırılan kayıt: {len(report['items'])}; çekirdeğin kabulü: {report['engine']['accepted_items']}; "
                f"kartı hazırlanan içerik: {report['engine']['rendered_parents']}.", '',
                '| Kaynak | Okuma | Ayrıştırılan |', '|---|---|---:|']
        rows += [f"| {s['name']} | {s['status']} | {s['parsed_items']} |" for s in report['source_health']]
        with open(summary_file, 'a', encoding='utf-8') as stream:
            stream.write('\n'.join(rows) + '\n')


if __name__ == '__main__':
    main()
