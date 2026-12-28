"""MGM Isparta morning forecast and one independent daily Instagram story."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import re
import time

import requests

from .brand import VERSION as BRAND_VERSION
from .domain import TZ, now
from .weather_copy import VERSION as DISPLAY_VERSION, WeatherTextError, display_condition
from .weather_data import BACKUP_SOURCE, SOURCE, SITE, asset_id, fresh, validate_forecast

ACCOUNT = '17841403171726739'
REPOSITORY = 'ispartaofficial/ispartaofficial-news'


class ForecastError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def parse_forecast(html, at):
    from bs4 import BeautifulSoup
    at = at.astimezone(TZ)
    soup = BeautifulSoup(html, 'html.parser')
    periods = {}
    for label, key in (('Başlangıç', 'period_start'), ('Bitiş', 'period_end')):
        stamps = []
        for match in soup.find_all(string=lambda t: t and t.strip() == label):
            row = match.find_parent('tr')
            cells = row.find_all(['td', 'th'], recursive=False) if row else []
            if len(cells) >= 2:
                raw = cells[1].get_text(' ', strip=True)
                if stamp := re.fullmatch(r':?\s*(\d{2}\.\d{2}\.\d{4}-\d{2}:\d{2})', raw):
                    stamps.append(datetime.strptime(stamp[1], '%d.%m.%Y-%H:%M').replace(tzinfo=TZ))
        if len(stamps) != 1:
            raise ForecastError('forecast_period_missing')
        periods[key] = stamps[0].isoformat()
    rows = []
    for row in soup.select('tr'):
        cells = row.find_all(['th', 'td'], recursive=False)
        if len(cells) == 4 and cells[0].get_text(' ', strip=True) == 'Isparta':
            rows.append([c.get_text(' ', strip=True) for c in cells])
    if len(rows) != 1:
        raise ForecastError('forecast_district_missing')
    _, condition, low, high = rows[0]
    temperatures = []
    for raw in (low, high):
        if not raw:
            temperatures.append(None)
        elif re.fullmatch(r'-?\d{1,2}', raw):
            temperatures.append(int(raw))
        else:
            raise ForecastError('forecast_temperature_missing')
    if temperatures == [None, None]:
        raise ForecastError('forecast_temperature_missing')
    value = dict(date=at.date().isoformat(), place='Isparta', condition=condition,
                 low=temperatures[0], high=temperatures[1], **periods, fetched_at=at.isoformat(),
                 source_url=SOURCE, display_version=DISPLAY_VERSION, brand_version=BRAND_VERSION)
    validate_forecast(value)
    from .security import assert_no_secrets
    assert_no_secrets(value)
    return value


def fetch_forecast(at, fetcher=None):
    if fetcher is None:
        from .collect import Fetcher
        # One second read after a timeout or dropped connection, never a loop.
        fetcher = Fetcher([{'url': SOURCE, 'enabled': True, 'transient_retries': 1}])
    html, _ = fetcher.get(SOURCE)
    return parse_forecast(html, at)


def weather_error_code(exc):
    if isinstance(exc, WeatherTextError):
        return 'forecast_text_unreadable'
    if isinstance(exc, ForecastError):
        return exc.code
    if isinstance(exc, requests.exceptions.SSLError):
        return 'source_tls_failed'
    if isinstance(exc, requests.Timeout):
        return 'source_timeout'
    if isinstance(exc, requests.HTTPError):
        return 'source_http_error'
    if isinstance(exc, requests.ConnectionError):
        return 'source_connection_failed'
    if isinstance(exc, requests.RequestException):
        return 'source_unavailable'
    if isinstance(exc, ValueError) and str(exc) == 'robots.txt disallows this path':
        return 'source_robots_denied'
    return 'forecast_invalid'


# The source did not answer; it said nothing about the forecast already read.
# TLS, robots and unreadable/changed bulletins are not in this set: they block.
UNANSWERED = frozenset(('source_timeout', 'source_connection_failed', 'source_http_error', 'source_unavailable'))
MORNING_HOUR = 6


def still_valid(payload, at):
    """Today's forecast, read today, inside MGM's own validity period."""
    try:
        return fresh(json.loads(payload), at)
    except ValueError:
        return False


def _payload(value, day):
    if value['date'] != day:
        raise ValueError('Research crossed a local day boundary')
    from .weather_render import condition_layout
    try:
        condition_layout(value)
    except (ValueError, OSError):
        raise WeatherTextError('Complete forecast cannot fit safely') from None
    return json.dumps(value, ensure_ascii=False)


def backup_payload(backup, day):
    """The second source's card for this morning, or None; it never raises."""
    if backup is None:
        return None
    from .weather_backup import read_backup
    try:
        return _payload(read_backup(backup, now), day)
    except (requests.RequestException, ValueError, TypeError, KeyError, IndexError, AttributeError):
        return None


def refresh_weather(store, at, fetcher=None, backup=None):
    """Read today's forecast in any research run before 09:00.

    27 Dec 2026: Seferihisar threw away a forecast valid until 18:00 because
    later checks timed out; this factory shared the rule. A check without an
    answer now keeps a still-valid card. 28 Dec 2026: MGM stayed silent for a
    second morning, so `backup` (weather_backup) supplies the card when MGM has
    none; `last_result` keeps MGM's own reason, and a later MGM answer wins.
    """
    at = at.astimezone(TZ)
    if at.hour >= 9:
        return
    day = at.date().isoformat()
    old = store.rows('SELECT * FROM weather_stories WHERE day=?', (day,))
    old = old[0] if old else None
    if old and old['status'] in ('publishing', 'published', 'uncertain'):
        return
    if (old and old['status'] == 'prepared' and old['forecast']
            and datetime.fromisoformat(old['checked_at']) > at-timedelta(minutes=15)):
        return
    valid = bool(old and old['status'] == 'prepared' and old['forecast'] and still_valid(old['forecast'], at))
    if valid and at.hour < MORNING_HOUR:
        return  # One good night read is enough; morning runs look for a newer bulletin.
    try:
        payload = _payload(fetch_forecast(now(), fetcher), day)
        status = result = 'prepared'
    except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
        payload = old['forecast'] if old else None
        status, result = 'blocked', weather_error_code(exc)
        if at.hour < MORNING_HOUR:
            return  # A night miss is not the morning's result; the next run asks again.
        if valid and (result in UNANSWERED or json.loads(old['forecast'])['source_url'] == BACKUP_SOURCE):
            # Keep the card and its last successful check time; show only the reason.
            with store.db:
                store.db.execute("UPDATE weather_stories SET last_result=? WHERE day=? AND status='prepared'", (result, day))
            return
        if replacement := backup_payload(backup, day):
            payload, status = replacement, 'prepared'
    with store.db:
        store.db.execute('INSERT INTO weather_stories(day,forecast,status,checked_at,last_result) VALUES(?,?,?,?,?) '
                         'ON CONFLICT(day) DO UPDATE SET forecast=excluded.forecast,status=excluded.status,'
                         'checked_at=excluded.checked_at,last_result=excluded.last_result '
                         "WHERE weather_stories.status IN ('prepared','blocked')",
                         (day, payload, status, now().isoformat(), result))


def export_weather(store, public_dir, at):
    today = at.astimezone(TZ).date().isoformat()
    current = None
    # Previously published URLs remain available after the local day changes.
    rows = store.rows("SELECT * FROM weather_stories WHERE day=? OR status IN ('publishing','published','uncertain') ORDER BY day", (today,))
    for row in rows:
        result = {k: row[k] for k in ('day', 'status', 'last_result', 'checked_at', 'published_at')}
        result.update(target_time='08:00', timezone='Europe/Istanbul')
        if row['forecast']:
            forecast = validate_forecast(json.loads(row['forecast']))
            result.update(forecast=forecast, display_condition=display_condition(forecast))
            if row['status'] != 'blocked':
                from .weather_render import render_weather
                try:
                    path = render_weather(forecast, public_dir)
                    expected = f'media/{asset_id(forecast)}/story-1.jpg'
                    if path != expected:
                        raise ValueError('Unexpected weather renderer path')
                    result.update(asset=path, asset_id=asset_id(forecast),
                                  sha256={path: hashlib.sha256((Path(public_dir)/path).read_bytes()).hexdigest()})
                except (ValueError, OSError):
                    if row['status'] != 'prepared':
                        raise  # Never rewrite a frozen claim to repair its card.
                    with store.db:
                        store.db.execute("UPDATE weather_stories SET status='blocked',last_result='forecast_text_unreadable' WHERE day=? AND status='prepared'", (row['day'],))
                    result.update(status='blocked', last_result='forecast_text_unreadable')
        if row['day'] == today:
            current = result
    return current


def _profile_enabled():
    settings = json.loads((Path(__file__).resolve().parents[1]/'config/runtime.json').read_text(encoding='utf-8'))
    return (settings.get('repository') == REPOSITORY and settings.get('publishing_enabled') is True
            and settings.get('meta_connected') is True and settings.get('weather_enabled') is True
            and settings.get('instagram_auth_mode') == os.getenv('INSTAGRAM_AUTH_MODE') == 'instagram_login')


def account_matches(api):
    if (api.account != ACCOUNT or getattr(api, 'auth_mode', None) != 'instagram_login'
            or not re.fullmatch(r'https://graph\.instagram\.com/v\d+\.0', api.base)):
        return False
    from .meta_identity import identity_problem
    return identity_problem(api.call('me', 'GET', fields='user_id,username,account_type'),
                            'instagram_login', ACCOUNT, 'ispartaofficial') is None


@dataclass(frozen=True)
class ReadyWeather:
    day: str
    forecast_json: str
    url: str


def _weather_readiness(store, at, site_url, api, *, retry=False):
    """`retry`: the day's first claim was proven unsent (see resolve_weather)."""
    if not _profile_enabled() or not api.enabled():
        return {'status': 'disabled'}
    if (api.account != ACCOUNT or getattr(api, 'auth_mode', None) != 'instagram_login'
            or not re.fullmatch(r'https://graph\.instagram\.com/v\d+\.0', api.base)):
        return {'status': 'account_mismatch'}
    if site_url.rstrip('/') != SITE:
        raise ValueError('Unexpected Isparta weather media site')
    day = at.astimezone(TZ).date().isoformat()
    rows = store.rows('SELECT * FROM weather_stories WHERE day=?', (day,))
    if not rows:
        return {'status': 'not_ready'}
    row = rows[0]
    if row['status'] == 'published':
        return {'status': 'already_published'}
    if row['status'] == 'publishing' or (row['status'] == 'uncertain' and not retry):
        return {'status': 'awaiting_resolution'}
    if row['status'] != ('uncertain' if retry else 'prepared') or not row['forecast']:
        return {'status': row['last_result'] if row['status'] == 'blocked' else 'source_unavailable'}
    forecast = json.loads(row['forecast'])
    if not fresh(forecast, at):
        return {'status': 'forecast_stale'}
    try:
        response = api.session.get(SITE+'/data.json', timeout=(8, 20), allow_redirects=False)
        if response.status_code != 200 or len(response.content) > 8_000_000:
            return {'status': 'media_not_deployed'}
        snapshot = response.json()
        deployed = snapshot.get('weather_story') or {}
        expected = f'media/{asset_id(forecast)}/story-1.jpg'
        hashes = deployed.get('sha256', {})
        if (snapshot.get('demo') is not False or snapshot.get('brand', {}).get('version') != BRAND_VERSION
                or deployed.get('status') not in (CLAIMED_CARD if retry else ('prepared',))
                or deployed.get('forecast') != forecast
                or deployed.get('display_condition') != display_condition(forecast)
                or deployed.get('asset') != expected or deployed.get('asset_id') != asset_id(forecast)
                or set(hashes) != {expected} or not re.fullmatch(r'[a-f0-9]{64}', hashes[expected])):
            return {'status': 'media_not_deployed'}
        image = api.session.get(SITE+'/'+expected, timeout=(8, 20), allow_redirects=False)
        if (image.status_code != 200 or not image.headers.get('Content-Type', '').startswith('image/jpeg')
                or len(image.content) > 6_000_000 or hashlib.sha256(image.content).hexdigest() != hashes[expected]):
            return {'status': 'media_not_deployed'}
        from PIL import Image
        with Image.open(BytesIO(image.content)) as jpeg:
            if jpeg.size != (1080, 1920) or jpeg.format != 'JPEG':
                return {'status': 'media_not_deployed'}
            jpeg.verify()
    except (requests.RequestException, ValueError, KeyError, TypeError, OSError):
        return {'status': 'media_not_deployed'}
    return ReadyWeather(day, row['forecast'], SITE+'/'+expected)


def publish_weather(store, at, site_url, adapter=None, checkpoint=None):
    at = at.astimezone(TZ)
    if at.hour != 8:
        return {'status': 'outside_window'}
    if checkpoint is None:
        return {'status': 'disabled'}
    from .instagram import Instagram
    api = adapter or Instagram()
    ready = _weather_readiness(store, at, site_url, api)
    if ready == {'status': 'awaiting_resolution'}:
        return resolve_weather(store, at, site_url, api, checkpoint)
    if not isinstance(ready, ReadyWeather):
        return ready
    try:
        if not account_matches(api):
            return {'status': 'account_mismatch'}
    except (requests.RequestException, RuntimeError, ValueError, TypeError, KeyError):
        return {'status': 'account_mismatch'}
    with store.db:
        changed = store.db.execute("UPDATE weather_stories SET status='publishing',published_at=?,last_result='awaiting_resolution' "
                                   "WHERE day=? AND status='prepared' AND forecast=?",
                                   (at.isoformat(), ready.day, ready.forecast_json))
    if changed.rowcount != 1:
        return {'status': 'awaiting_resolution'}
    return _deliver(store, api, ready, checkpoint, failed='uncertain')


def _deliver(store, api, ready, checkpoint, *, failed):
    """Container, wait, media_publish for a claim already marked `publishing`."""
    from .instagram import error_detail
    checkpoint()  # Required remote claim before the first Meta mutation.
    stage = 'container'
    try:
        container = api.container([ready.url], '', True)
        if not isinstance(container, str) or not re.fullmatch(r'\d{1,32}', container):
            raise ValueError('Invalid weather container identity')
        with store.db:
            store.db.execute('UPDATE weather_stories SET container_id=? WHERE day=?', (container, ready.day))
        stage = 'container_saved'
        checkpoint()
        stage = 'wait'
        api.wait(container)
        stage = 'media_publish'
        media = api.call(f'{api.account}/media_publish', creation_id=container)['id']
        if not isinstance(media, str) or not re.fullmatch(r'\d{1,32}', media):
            raise ValueError('Invalid weather media identity')
        stage = 'published_saved'
        with store.db:
            store.db.execute("UPDATE weather_stories SET status='published',media_id=?,last_result='published' WHERE day=?", (media, ready.day))
        checkpoint()
        return {'status': 'published'}
    except (requests.RequestException, RuntimeError, KeyError, ValueError, TypeError) as exc:
        with store.db:
            store.db.execute("UPDATE weather_stories SET status='uncertain',last_result=? WHERE day=? AND status='publishing'",
                             (failed, ready.day))
        checkpoint()
        # Which call failed and Meta's numeric code; never a body, URL or token.
        return {'status': 'uncertain', 'stage': stage, **error_detail(exc)}


# An earlier job of the same production lock has ended by then; a story that a
# claim published carries a timestamp inside the job's own lifetime (35 min).
RESOLVE_AFTER = timedelta(minutes=10)
CLAIM_SPAN = timedelta(minutes=45)
CLAIMED_CARD = ('prepared', 'publishing', 'uncertain')
UNUSED_CONTAINER = ('FINISHED', 'ERROR', 'EXPIRED')


def _story_stamp(value):
    try:
        stamp = datetime.strptime(value, '%Y-%m-%dT%H:%M:%S%z')
    except (TypeError, ValueError):
        return None
    return stamp


def _known_media(store):
    """Every media id this factory recorded; a story outside it is someone else's or unknown."""
    known = set()
    for table in ('posts', 'weather_stories', 'city_features'):
        known.update(r['media_id'] for r in store.rows(f'SELECT media_id FROM {table} WHERE media_id IS NOT NULL'))
    for table in ('pharmacy_stories', 'office_stories'):
        for r in store.rows(f'SELECT media_ids FROM {table}'):
            values = json.loads(r['media_ids'] or '[]')
            known.update(v for v in values if isinstance(v, str))
    return known


def _unclaimed_stories(store, api, claimed):
    """Current account stories not recorded by us that could belong to this claim.

    A story without a readable timestamp counts as possibly ours.
    """
    value = api.call(f'{api.account}/stories', 'GET', fields='id,timestamp', limit=100)
    data = value.get('data')
    if (not isinstance(data, list) or (value.get('paging') or {}).get('next')
            or any(not isinstance(v, dict) or not isinstance(v.get('id'), str) or not re.fullmatch(r'\d{1,32}', v['id'])
                   for v in data)):
        raise ValueError('Unreadable story list')
    known = _known_media(store)
    found = []
    for story in data:
        if story['id'] in known:
            continue
        stamp = _story_stamp(story.get('timestamp'))
        if stamp is None or claimed - timedelta(minutes=2) <= stamp <= claimed + CLAIM_SPAN:
            found.append((story['id'], stamp))
    return found


def _delivery_outcome(store, api, row, claimed):
    """`published` (+ media id), `not_published`, or a code that keeps the claim open. GET only."""
    if row['container_id']:
        state = api.call(row['container_id'], 'GET', fields='status_code').get('status_code')
        if state == 'PUBLISHED':
            stories = _unclaimed_stories(store, api, claimed)
            if len(stories) == 1 and stories[0][1] is not None:
                return 'published', stories[0][0]
            return 'published_unidentified', None
        if state not in UNUSED_CONTAINER:
            return 'container_in_progress' if state == 'IN_PROGRESS' else 'container_unknown', None
    # No saved container: media_publish only ever follows a saved, checkpointed
    # container, so this claim never reached it. The story list must agree.
    if _unclaimed_stories(store, api, claimed):
        return 'unknown_story_present', None
    return 'not_published', None


def resolve_weather(store, at, site_url, api, checkpoint):
    """Close today's `uncertain` weather claim from GET evidence; retry at most once.

    14 Dec 2026: the 08:00 container call failed, the claim became `uncertain`
    and every later run of the hour answered `awaiting_resolution`. Published
    evidence records the media id. A claim proven unsent is sent again once,
    in the same 08:00 hour, and only from the first claim (`last_result`
    `uncertain`); a failed retry ends `retry_uncertain`, then `not_published`.
    Anything unclear stays open, so a story is never sent twice.
    """
    from .instagram import error_detail
    day = at.date().isoformat()
    rows = store.rows('SELECT * FROM weather_stories WHERE day=?', (day,))
    row = rows[0] if rows else None
    if (not row or row['status'] != 'uncertain' or row['media_id']
            or row['last_result'] not in ('uncertain', 'retry_uncertain')):
        return {'status': 'awaiting_resolution'}
    claimed = datetime.fromisoformat(row['published_at'])
    if at - claimed < RESOLVE_AFTER:
        return {'status': 'awaiting_resolution', 'resolution': 'too_recent'}
    try:
        if not account_matches(api):
            return {'status': 'account_mismatch'}
        outcome, media = _delivery_outcome(store, api, row, claimed)
    except (requests.RequestException, RuntimeError, ValueError, TypeError, KeyError, AttributeError) as exc:
        return {'status': 'awaiting_resolution', 'resolution': 'read_failed', **error_detail(exc)}
    if outcome == 'published':
        with store.db:
            changed = store.db.execute("UPDATE weather_stories SET status='published',media_id=?,last_result='published' "
                                       "WHERE day=? AND status='uncertain' AND container_id=? AND media_id IS NULL",
                                       (media, day, row['container_id']))
        if changed.rowcount != 1:
            return {'status': 'awaiting_resolution', 'resolution': 'changed'}
        checkpoint()
        return {'status': 'published', 'resolution': 'found_published'}
    if outcome != 'not_published':
        return {'status': 'awaiting_resolution', 'resolution': outcome}
    if row['last_result'] == 'retry_uncertain':
        with store.db:
            store.db.execute("UPDATE weather_stories SET last_result='not_published' "
                             "WHERE day=? AND status='uncertain' AND last_result='retry_uncertain'", (day,))
        checkpoint()
        return {'status': 'not_published', 'resolution': 'retry_spent'}
    ready = _weather_readiness(store, at, site_url, api, retry=True)
    if not isinstance(ready, ReadyWeather):
        return {**ready, 'resolution': 'not_published'}  # The next run of the hour checks again.
    with store.db:
        changed = store.db.execute("UPDATE weather_stories SET status='publishing',published_at=?,container_id=NULL,"
                                   "last_result='retry_publishing' WHERE day=? AND status='uncertain' AND last_result='uncertain' "
                                   "AND forecast=? AND media_id IS NULL AND container_id IS ?",
                                   (at.isoformat(), day, ready.forecast_json, row['container_id']))
    if changed.rowcount != 1:
        return {'status': 'awaiting_resolution', 'resolution': 'changed'}
    return {**_deliver(store, api, ready, checkpoint, failed='retry_uncertain'), 'resolution': 'retried'}


def run_weather(store, site_url, adapter=None, checkpoint=None, *, wait_for_target=False,
                wait_for_morning=False, clock=None, sleeper=None):
    clock, sleeper = clock or now, sleeper or time.sleep
    at = clock().astimezone(TZ)
    target = at.replace(hour=8, minute=0, second=0, microsecond=0)
    start = target-timedelta(minutes=25)
    if not (wait_for_target or wait_for_morning) or not start <= at < target:
        return publish_weather(store, at, site_url, adapter, checkpoint)
    if checkpoint is None:
        return {'status': 'disabled'}
    from .instagram import Instagram
    api = adapter or Instagram()
    ready = _weather_readiness(store, target, site_url, api)
    if not isinstance(ready, ReadyWeather):
        return ready
    remaining = 25*60
    while at < target:
        if at.date() != target.date() or at < start or remaining <= 0:
            return {'status': 'outside_window'}
        seconds = min(30, (target-at).total_seconds(), remaining)
        sleeper(seconds)
        remaining -= seconds
        at = clock().astimezone(TZ)
    return publish_weather(store, at, site_url, api, checkpoint)


def record_result(store, day, result):
    if result['status'] == 'outside_window':
        return
    with store.db:
        store.db.execute("UPDATE weather_stories SET last_result=? WHERE day=? AND status IN ('prepared','blocked')", (result['status'], day))


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
    if not args.preview:
        parser.error('Use the authorized isparta.production weather entrypoint')
    # Preview never opens durable state, reads a social credential, or contacts Meta.
    from .weather_backup import backup_reader, day_forecast, parse_backup
    at = now().astimezone(TZ)
    text, _ = backup_reader().get(BACKUP_SOURCE)
    day = at.date() + timedelta(days=at.hour >= 12)
    condition, high = day_forecast(text, day, at)
    print(json.dumps({'backup_day': day.isoformat(), 'condition': condition, 'high': high}, ensure_ascii=False))
    try:
        value = fetch_forecast(now())
    except requests.RequestException as exc:
        print(json.dumps({'mgm': weather_error_code(exc)}))
        if at.hour >= 12:
            return  # The backup is read for one morning only; no afternoon card is invented.
        value = parse_backup(text, at)
    from .weather_render import render_weather
    output = Path('work/weather-preview')
    output.mkdir(parents=True, exist_ok=True)
    path = render_weather(value, output, preview=True)
    result = dict(preview_only=True, publication_attempted=False, forecast=value,
                  display_condition=display_condition(value), asset=path,
                  sha256={path: hashlib.sha256((output/path).read_bytes()).hexdigest()})
    (output/'data.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'date': value['date'], 'place': value['place'], 'condition': display_condition(value),
                      'low': value['low'], 'high': value['high'], 'source': value['source_url'],
                      'preview_only': True, 'publication_attempted': False}, ensure_ascii=False))


if __name__ == '__main__':
    main()
