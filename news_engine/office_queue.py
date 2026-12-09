"""Owner-approved office posts through the existing Instagram Graph API path.

Owner decision (8 Dec 2026): @ispartaofficial is not linked to Meta Business
Suite, so the office's non-news posts (carousel or single image) that passed the
office quality check and carry the owner's own approval go out through this
factory's official publisher, at their planned local time.

Every entry lives in news_engine/assets/office-queue/ofis-<n>/:
meta.json (office content number, planned Europe/Istanbul time, kind, credit,
sources, the owner's approval words and date, SHA-256 pins), caption.txt and the
slides (01.jpg ...). Nothing is generated or rewritten at run time: the caption
is sent byte for byte. Only safety checks apply (length, hashtags, slides, image
size, private mobile numbers, sales copy); a failing entry is never published
and its reason is shown on the panel (data.json, office_queue).

Delivery follows the city features: a durable claim is checkpointed before the
first Meta call, a claimed entry is never resent, and a publishing/uncertain
claim stops the office queue until it is resolved. At most one office post a
day, never in the same run as the city feature post, never before its planned
time, never at night (23:00-09:00).
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, time
from io import BytesIO
from pathlib import Path

from .domain import TZ, digest

ROOT = Path(__file__).resolve().parents[1]
QUEUE = Path(__file__).with_name('assets') / 'office-queue'
VERSION = 'office-queue-v1'
COLUMNS = ['id', 'day', 'status', 'claimed_at', 'container_id', 'media_id', 'permalink']
STATES = ('publishing', 'published', 'uncertain')
KINDS = ('carousel', 'single')
# A planned slot must be a daytime slot; a late entry waits for the next morning.
EARLIEST_SLOT = time(7, 0)
DAY_START = time(9, 0)
NIGHT_START = time(23, 0)
# Instagram limits (feed caption, hashtags, carousel children, JPEG size).
MAX_CAPTION = 2200
MAX_HASHTAGS = 30
MAX_SLIDES = 10
MAX_BYTES = 8_000_000
SIZES = ((1080, 1350), (1080, 1080))
REQUIRED = {'version', 'office_content_id', 'kind', 'scheduled_local', 'timezone', 'slides', 'caption_sha256',
            'slide_sha256', 'credit', 'sources', 'approval', 'ai_generated'}
OPTIONAL = {'title'}
ID = re.compile(r'ofis-[1-9]\d{0,5}')
SHA = re.compile(r'[a-f0-9]{64}')
PERMALINK = re.compile(r'https://www\.instagram\.com/(?:p|reel)/[A-Za-z0-9_-]{5,40}/?')
# Turkish mobile numbers (5xx xxx xx xx, optionally with 0/+90). Landlines of
# institutions are allowed; a private mobile number is never published.
PHONE = re.compile(r'(?<!\d)(?:\+?\s*90[\s.-]*|0[\s.-]*)?\(?5\d{2}\)?[\s.-]*\d{3}[\s.-]*\d{2}[\s.-]*\d{2}(?!\d)')


def _approval_reason(meta: dict) -> str | None:
    approval = meta.get('approval')
    if not isinstance(approval, dict) or approval.get('by') != 'Sahip':
        return 'approval_missing'
    words, day = approval.get('words'), approval.get('date')
    if not isinstance(words, str) or not words.strip() or len(words) > 300 or not isinstance(day, str):
        return 'approval_missing'
    try:
        if date.fromisoformat(day).isoformat() != day:
            return 'approval_missing'
    except ValueError:
        return 'approval_missing'
    return None


def _scheduled(meta: dict) -> datetime | None:
    value = meta.get('scheduled_local')
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}', value):
        return None
    try:
        local = datetime.fromisoformat(value)
    except ValueError:
        return None
    if not EARLIEST_SLOT <= local.time() < NIGHT_START:
        return None
    return local.replace(tzinfo=TZ)


def _meta_reason(folder: Path, meta: dict) -> str | None:
    if not REQUIRED <= set(meta) or set(meta) - REQUIRED - OPTIONAL:
        return 'meta_incomplete'
    number = meta['office_content_id']
    if (meta['version'] != VERSION or type(number) is not int or folder.name != f'ofis-{number}'
            or meta['timezone'] != 'Europe/Istanbul' or type(meta['ai_generated']) is not bool
            or not isinstance(meta['credit'], str) or not meta['credit'].strip()
            or not isinstance(meta['sources'], list) or not meta['sources']
            or not all(isinstance(s, str) and s.startswith('https://') for s in meta['sources'])
            or not isinstance(meta['caption_sha256'], str) or not SHA.fullmatch(meta['caption_sha256'])
            or ('title' in meta and (not isinstance(meta['title'], str) or len(meta['title']) > 200))):
        return 'meta_incomplete'
    if meta['kind'] not in KINDS:
        return 'kind_mismatch'
    if _scheduled(meta) is None:
        return 'schedule_invalid'
    if date.fromisoformat(meta['approval']['date']) > _scheduled(meta).date():
        return 'approval_missing'  # An approval dated after the slot is not an approval for it.
    slides, pins = meta['slides'], meta['slide_sha256']
    if (not isinstance(slides, list) or not slides or len(set(slides)) != len(slides)
            or not all(isinstance(s, str) and re.fullmatch(r'\d{2}\.jpg', s) for s in slides)):
        return 'meta_incomplete'
    if len(slides) > MAX_SLIDES:
        return 'too_many_slides'
    if (meta['kind'] == 'single') != (len(slides) == 1):
        return 'kind_mismatch'
    if not isinstance(pins, dict) or set(pins) != set(slides) or not all(isinstance(v, str) and SHA.fullmatch(v) for v in pins.values()):
        return 'meta_incomplete'
    return None


def caption_reason(caption: str) -> str | None:
    """Safety checks only; the reviewed copy itself is never edited."""
    if not caption.strip() or '\r' in caption or '\x00' in caption:
        return 'caption_invalid'
    # Instagram counts UTF-16 code units; an emoji counts twice.
    if len(caption.encode('utf-16-le')) // 2 > MAX_CAPTION:
        return 'caption_too_long'
    if len(re.findall(r'#[^\s#]+', caption)) > MAX_HASHTAGS:
        return 'too_many_hashtags'
    if PHONE.search(caption):
        return 'private_phone_number'
    from .security import contains_secret
    if contains_secret(caption):
        return 'credential_like_text'  # The panel's secret scan would refuse the whole export.
    # The research gate's sales-copy rule (isparta.research); not at import
    # time, so state validation stays on the standard library.
    from isparta.readers import norm
    from isparta.research import SALES_PHRASES, SALES_THRESHOLD
    text = norm(caption)
    if sum(phrase in text for phrase in SALES_PHRASES) >= SALES_THRESHOLD:
        return 'promotional_copy_requires_review'
    return None


def _slides_reason(images: list[bytes]) -> str | None:
    from PIL import Image
    sizes = set()
    for data in images:
        if len(data) > MAX_BYTES:
            return 'slide_size_invalid'
        try:
            with Image.open(BytesIO(data)) as jpeg:
                if jpeg.format != 'JPEG' or jpeg.mode != 'RGB':
                    return 'slide_not_jpeg'
                sizes.add(jpeg.size)
                jpeg.verify()
        except (OSError, ValueError, SyntaxError):
            return 'slide_not_jpeg'
    # A carousel is cropped to its first slide's ratio, so every slide matches.
    if len(sizes) != 1 or next(iter(sizes)) not in SIZES:
        return 'slide_size_invalid'
    return None


def load_entry(folder: Path) -> dict:
    """One queue entry; any problem becomes a reason, never a publication."""
    folder = Path(folder)
    entry = {'id': folder.name, 'reason': None, 'meta': {}, 'caption': '', 'slides': [], 'scheduled': None}
    if not ID.fullmatch(folder.name):
        return dict(entry, reason='meta_incomplete')
    try:
        meta = json.loads((folder / 'meta.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return dict(entry, reason='meta_incomplete')
    if not isinstance(meta, dict):
        return dict(entry, reason='meta_incomplete')
    entry['meta'] = meta
    if reason := _approval_reason(meta) or _meta_reason(folder, meta):
        return dict(entry, reason=reason)
    entry['scheduled'] = _scheduled(meta)
    try:
        raw = (folder / 'caption.txt').read_bytes()
        caption = raw.decode('utf-8')
        images = [(folder / name).read_bytes() for name in meta['slides']]
    except (OSError, UnicodeDecodeError):
        return dict(entry, reason='file_mismatch')
    if (hashlib.sha256(raw).hexdigest() != meta['caption_sha256']
            or any(hashlib.sha256(data).hexdigest() != meta['slide_sha256'][name] for name, data in zip(meta['slides'], images))):
        return dict(entry, reason='file_mismatch')
    entry.update(caption=caption, slides=[folder / name for name in meta['slides']])
    entry['reason'] = caption_reason(caption) or _slides_reason(images)
    return entry


def load_queue(path: Path = QUEUE) -> list[dict]:
    path = Path(path)
    if not path.is_dir():
        return []
    entries = [load_entry(folder) for folder in sorted(path.iterdir()) if folder.is_dir()]
    late = datetime.max.replace(tzinfo=TZ)
    return sorted(entries, key=lambda e: (e['scheduled'] or late, e['id']))


def asset_id(entry: dict) -> str:
    meta = entry['meta']
    pins = ','.join(meta['slide_sha256'][name] for name in meta['slides'])
    return digest('office:' + VERSION + ':' + entry['id'] + ':' + meta['caption_sha256'] + ':' + pins)


def asset_paths(entry: dict) -> list[str]:
    return [f"media/{asset_id(entry)}/feed-{index}.jpg" for index in range(1, len(entry['slides']) + 1)]


def pinned(entry: dict) -> dict[str, str]:
    """Public path -> SHA-256 in the panel's colon form (as visual reviews use).

    A bare 64-character hex digest can resemble a credential to the public-data
    secret scan; the colon form cannot.
    """
    pins = entry['meta']['slide_sha256']
    return {path: ':'.join(pins[slide.name][i:i + 2] for i in range(0, 64, 2))
            for path, slide in zip(asset_paths(entry), entry['slides'])}


def window_reason(scheduled: datetime, at: datetime) -> str | None:
    """None when an entry may go out now: from its slot, by day, never at night."""
    at = at.astimezone(TZ)
    if at < scheduled:
        return 'not_due'
    if at.time() >= NIGHT_START or (at.date() != scheduled.date() and at.time() < DAY_START):
        return 'night_pause'
    return None


def rows(store) -> list[dict]:
    return store.rows('SELECT * FROM office_posts ORDER BY claimed_at')


def export(store, public_dir: Path, at: datetime, queue: Path = QUEUE) -> dict:
    """Panel state and Pages media for every entry; rejected entries show why."""
    claims = {r['id']: r for r in rows(store)}
    entries = []
    for entry in load_queue(queue):
        row = claims.get(entry['id'])
        meta = entry['meta']
        item = {'id': entry['id'],
                'office_content_id': meta.get('office_content_id') if type(meta.get('office_content_id')) is int else None,
                'kind': meta.get('kind') if meta.get('kind') in KINDS else None,
                'scheduled_at': entry['scheduled'].isoformat() if entry['scheduled'] else None}
        if row:
            item.update(status=row['status'], claimed_at=row['claimed_at'], media_id=row['media_id'],
                        permalink=row['permalink'])
        elif entry['reason']:
            item.update(status='rejected', reason=entry['reason'])
        else:
            item.update(status='planned', window=window_reason(entry['scheduled'], at) or 'due')
        if not entry['reason']:
            item['caption'] = entry['caption']
            if item['status'] != 'published':
                paths = asset_paths(entry)
                for path, source in zip(paths, entry['slides']):
                    target = Path(public_dir) / path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(source.read_bytes())  # Byte for byte; never re-encoded.
                item.update(assets=paths, sha256=pinned(entry))
        entries.append(item)
    return {'version': VERSION, 'entries': entries}


def _deployed(api, site: str, entry: dict) -> list[str] | None:
    import requests  # Not at import time: state validation runs on the standard library only.
    paths = asset_paths(entry)
    expected = pinned(entry)
    try:
        response = api.session.get(site + '/data.json', timeout=(8, 20), allow_redirects=False)
        if response.status_code != 200 or len(response.content) > 8_000_000:
            return None
        rows_ = (response.json().get('office_queue') or {}).get('entries') or []
        deployed = next((r for r in rows_ if isinstance(r, dict) and r.get('id') == entry['id']), None)
        if (not deployed or deployed.get('status') != 'planned' or deployed.get('assets') != paths
                or deployed.get('sha256') != expected or deployed.get('caption') != entry['caption']):
            return None
        from PIL import Image
        urls = []
        for path in paths:
            url = site + '/' + path
            image = api.session.get(url, timeout=(8, 20), allow_redirects=False)
            if (image.status_code != 200 or not image.headers.get('Content-Type', '').startswith('image/jpeg')
                    or len(image.content) > MAX_BYTES
                    or hashlib.sha256(image.content).hexdigest() != expected[path].replace(':', '')):
                return None
            with Image.open(BytesIO(image.content)) as jpeg:
                if jpeg.format != 'JPEG' or jpeg.size not in SIZES:
                    return None
            urls.append(url)
        return urls
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError, OSError):
        return None


def _profile_enabled() -> bool:
    from .weather import REPOSITORY
    settings = json.loads((ROOT / 'config/runtime.json').read_text(encoding='utf-8'))
    return (settings.get('repository') == REPOSITORY and settings.get('publishing_enabled') is True
            and settings.get('meta_connected') is True and settings.get('office_queue_enabled') is True)


def _permalink(api, media: str) -> str | None:
    import requests
    try:
        value = api.call(media, 'GET', fields='permalink').get('permalink')
    except (requests.RequestException, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        return None
    return value if isinstance(value, str) and PERMALINK.fullmatch(value) else None


def publish(store, at: datetime, site_url: str, adapter=None, checkpoint=None, *, city_status: str | None = None,
            queue: Path = QUEUE) -> dict:
    import requests  # Not at import time: state validation runs on the standard library only.
    at = at.astimezone(TZ)
    if checkpoint is None or not _profile_enabled():
        return {'status': 'disabled'}
    from .weather_data import SITE
    if site_url.rstrip('/') != SITE:
        raise ValueError('Unexpected Isparta office queue media site')
    entries = load_queue(queue)
    claimed = rows(store)
    taken = {r['id'] for r in claimed}
    rejected = {e['id']: e['reason'] for e in entries if e['reason'] and e['id'] not in taken}
    result = {'rejected': rejected} if rejected else {}
    from .instagram import Instagram
    api = adapter or Instagram()
    if not api.enabled():
        return {'status': 'disabled', **result}
    missing = [r for r in claimed if r['status'] == 'published' and not r['permalink']]
    if any(r['status'] in ('publishing', 'uncertain') for r in claimed):
        return {'status': 'awaiting_resolution', **result}
    waiting = [e for e in entries if not e['reason'] and e['id'] not in taken]
    due = [e for e in waiting if window_reason(e['scheduled'], at) is None]
    status = None
    if city_status in STATES:
        status = 'city_feature_this_run'
    elif any(r['day'] == at.date().isoformat() for r in claimed):
        status = 'daily_limit'
    elif not due:
        reasons = [window_reason(e['scheduled'], at) for e in waiting]
        status = 'night_pause' if 'night_pause' in reasons else 'not_due' if reasons else 'empty'
    if status and not missing:
        return {'status': status, **result}
    from .weather import account_matches
    try:
        if not account_matches(api):
            return {'status': 'account_mismatch', **result}
    except (requests.RequestException, RuntimeError, ValueError, TypeError, KeyError):
        return {'status': 'account_mismatch', **result}
    for row in missing:
        # A GET only: a permalink the publish run could not read is filled in later.
        if link := _permalink(api, row['media_id']):
            with store.db:
                store.db.execute('UPDATE office_posts SET permalink=? WHERE id=? AND permalink IS NULL', (link, row['id']))
            checkpoint()
    if status:
        return {'status': status, **result}
    entry = due[0]
    urls = _deployed(api, SITE, entry)
    if not urls:
        return {'status': 'media_not_deployed', 'id': entry['id'], **result}
    with store.db:
        changed = store.db.execute("INSERT OR IGNORE INTO office_posts(id,day,status,claimed_at) VALUES(?,?,'publishing',?)",
                                   (entry['id'], at.date().isoformat(), at.isoformat()))
    if changed.rowcount != 1:
        return {'status': 'awaiting_resolution', **result}
    checkpoint()  # Durable claim before the first Meta mutation.
    try:
        container = api.container(urls, entry['caption'], False, ai_generated=entry['meta']['ai_generated'])
        if not isinstance(container, str) or not re.fullmatch(r'\d{1,32}', container):
            raise ValueError('Invalid office post container identity')
        with store.db:
            store.db.execute('UPDATE office_posts SET container_id=? WHERE id=?', (container, entry['id']))
        checkpoint()
        api.wait(container)
        media = api.call(f'{api.account}/media_publish', creation_id=container)['id']
        if not isinstance(media, str) or not re.fullmatch(r'\d{1,32}', media):
            raise ValueError('Invalid office post media identity')
        with store.db:
            store.db.execute("UPDATE office_posts SET status='published',media_id=? WHERE id=?", (media, entry['id']))
    except (requests.RequestException, RuntimeError, KeyError, ValueError, TypeError):
        with store.db:
            store.db.execute("UPDATE office_posts SET status='uncertain' WHERE id=?", (entry['id'],))
        checkpoint()
        return {'status': 'uncertain', 'id': entry['id'], **result}
    link = _permalink(api, media)
    if link:
        with store.db:
            store.db.execute('UPDATE office_posts SET permalink=? WHERE id=?', (link, entry['id']))
    checkpoint()
    return {'status': 'published', 'id': entry['id'], 'kind': entry['meta']['kind'], 'media_id': media,
            'permalink': link, **result}


def validate_row(row) -> None:
    key, day, status, claimed_at, container, media, permalink = row
    if (not ID.fullmatch(str(key)) or status not in STATES or not isinstance(day, str)
            or date.fromisoformat(day).isoformat() != day or datetime.fromisoformat(claimed_at).tzinfo is None
            or (container is not None and not re.fullmatch(r'\d{1,32}', container))
            or (media is not None and not re.fullmatch(r'\d{1,32}', media))
            or (permalink is not None and not PERMALINK.fullmatch(permalink))
            or (status == 'published' and not media) or (permalink is not None and status != 'published')):
        raise ValueError('Invalid office post record')
