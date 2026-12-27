"""Owner-approved office posts and stories through the existing Instagram Graph API path.

Owner decision (8 Dec 2026): @ispartaofficial is not linked to Meta Business
Suite, so the office's non-news posts (carousel or single image) that passed the
office quality check and carry the owner's own approval go out through this
factory's official publisher, at their planned local time.

Owner decision (14 Dec 2026): the office also queues owner-approved stories
(kind "story", 1-6 frames of 1080x1920), e.g. the weekly cinema programme the
owner hands in on Thursdays, shown on Friday and Tuesday at 11:00.

Every entry lives in news_engine/assets/office-queue/ofis-<n>/:
meta.json (office content number, planned Europe/Istanbul time, kind, credit,
sources, the owner's approval words and date, SHA-256 pins), caption.txt (posts
only; a story carries no caption, its text is in the image) and the slides
(01.jpg ...). Nothing is generated or rewritten at run time: the caption is sent
byte for byte. Only safety checks apply (length, hashtags, slides, image size,
private mobile numbers, credential-like text, sales copy); a failing entry is
never published and its reason is shown on the panel (data.json, office_queue).

Delivery follows the city features: a durable claim is checkpointed before the
first Meta call, a claimed entry is never resent, and a publishing/uncertain
claim stops the office queue until it is resolved.
Posts: at most one a day, never in the same run as the city feature post, never
before their planned time, never at night (23:00-09:00).
Stories: at most one a day (independent of posts), planned 09:00-13:59, never
before their planned time; a missed story may still go out the same day until
14:00, after that it is 'expired' (it carries the day's information and never
moves to the next day). A story waits while the weather or pharmacy story is
being published or went out in the last few minutes.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, time, timedelta
from io import BytesIO
from pathlib import Path

from .domain import TZ, digest

ROOT = Path(__file__).resolve().parents[1]
QUEUE = Path(__file__).with_name('assets') / 'office-queue'
VERSION = 'office-queue-v1'
COLUMNS = ['id', 'day', 'status', 'claimed_at', 'container_id', 'media_id', 'permalink']
STORY_COLUMNS = ['id', 'day', 'status', 'claimed_at', 'container_ids', 'media_ids']
STATES = ('publishing', 'published', 'uncertain')
KINDS = ('carousel', 'single')
STORY = 'story'
# A planned slot must be a daytime slot; a late entry waits for the next morning.
EARLIEST_SLOT = time(7, 0)
DAY_START = time(9, 0)
NIGHT_START = time(23, 0)
# A story is current information: same-day catch-up until 14:00, then expired.
STORY_LAST = time(14, 0)
# Never in the same minutes as the weather/pharmacy story (other workflows).
STORY_GAP = timedelta(minutes=10)
# Instagram limits (feed caption, hashtags, carousel children, JPEG size).
MAX_CAPTION = 2200
MAX_HASHTAGS = 30
MAX_SLIDES = 10
MAX_STORY_FRAMES = 6
MAX_BYTES = 8_000_000
MAX_META_TEXT = 1000
SIZES = ((1080, 1350), (1080, 1080))
STORY_SIZES = ((1080, 1920),)
REQUIRED = {'version', 'office_content_id', 'kind', 'scheduled_local', 'timezone', 'slides', 'caption_sha256',
            'slide_sha256', 'credit', 'sources', 'approval', 'ai_generated'}
OPTIONAL = {'title'}
STORY_REQUIRED = REQUIRED - {'caption_sha256'}
STORY_OPTIONAL = {'title', 'alt_text', 'note'}
ID = re.compile(r'ofis-[1-9]\d{0,5}')
SHA = re.compile(r'[a-f0-9]{64}')
PERMALINK = re.compile(r'https://www\.instagram\.com/(?:p|reel)/[A-Za-z0-9_-]{5,40}/?')
# Turkish mobile numbers (5xx xxx xx xx, optionally with 0/+90). Landlines of
# institutions are allowed; a private mobile number is never published.
PHONE = re.compile(r'(?<!\d)(?:\+?\s*90[\s.-]*|0[\s.-]*)?\(?5\d{2}\)?[\s.-]*\d{3}[\s.-]*\d{2}[\s.-]*\d{2}(?!\d)')


def is_story(entry_or_meta: dict) -> bool:
    meta = entry_or_meta.get('meta', entry_or_meta)
    return isinstance(meta, dict) and meta.get('kind') == STORY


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
    first, last = (DAY_START, STORY_LAST) if is_story(meta) else (EARLIEST_SLOT, NIGHT_START)
    if not first <= local.time() < last:
        return None
    return local.replace(tzinfo=TZ)


def _common_meta_reason(folder: Path, meta: dict, required: set, optional: set) -> str | None:
    if not required <= set(meta) or set(meta) - required - optional:
        return 'meta_incomplete'
    number = meta['office_content_id']
    if (meta['version'] != VERSION or type(number) is not int or folder.name != f'ofis-{number}'
            or meta['timezone'] != 'Europe/Istanbul' or type(meta['ai_generated']) is not bool
            or not isinstance(meta['credit'], str) or not meta['credit'].strip()
            or not isinstance(meta['sources'], list) or not meta['sources']
            or not all(isinstance(s, str) and s.startswith('https://') for s in meta['sources'])
            or ('title' in meta and (not isinstance(meta['title'], str) or len(meta['title']) > 200))):
        return 'meta_incomplete'
    return None


def _slides_meta_reason(meta: dict, limit: int) -> str | None:
    slides, pins = meta['slides'], meta['slide_sha256']
    if (not isinstance(slides, list) or not slides or len(set(slides)) != len(slides)
            or not all(isinstance(s, str) and re.fullmatch(r'\d{2}\.jpg', s) for s in slides)):
        return 'meta_incomplete'
    if len(slides) > limit:
        return 'too_many_slides'
    if not isinstance(pins, dict) or set(pins) != set(slides) or not all(isinstance(v, str) and SHA.fullmatch(v) for v in pins.values()):
        return 'meta_incomplete'
    return None


def _meta_reason(folder: Path, meta: dict) -> str | None:
    if reason := _common_meta_reason(folder, meta, REQUIRED, OPTIONAL):
        return reason
    if not isinstance(meta['caption_sha256'], str) or not SHA.fullmatch(meta['caption_sha256']):
        return 'meta_incomplete'
    if meta['kind'] not in KINDS:
        return 'kind_mismatch'
    if _scheduled(meta) is None:
        return 'schedule_invalid'
    if date.fromisoformat(meta['approval']['date']) > _scheduled(meta).date():
        return 'approval_missing'  # An approval dated after the slot is not an approval for it.
    if reason := _slides_meta_reason(meta, MAX_SLIDES):
        return reason
    if (meta['kind'] == 'single') != (len(meta['slides']) == 1):
        return 'kind_mismatch'
    return None


def _story_meta_reason(folder: Path, meta: dict) -> str | None:
    if 'caption_sha256' in meta:
        return 'kind_mismatch'  # A story has no caption; its text is in the image.
    if reason := _common_meta_reason(folder, meta, STORY_REQUIRED, STORY_OPTIONAL):
        return reason
    if 'note' in meta and not isinstance(meta['note'], str):
        return 'meta_incomplete'
    if 'alt_text' in meta and (not isinstance(meta['alt_text'], dict)
                               or not all(isinstance(k, str) and isinstance(v, str) for k, v in meta['alt_text'].items())):
        return 'meta_incomplete'
    if _scheduled(meta) is None:
        return 'schedule_invalid'
    if date.fromisoformat(meta['approval']['date']) > _scheduled(meta).date():
        return 'approval_missing'
    if reason := _slides_meta_reason(meta, MAX_STORY_FRAMES):
        return reason
    if 'alt_text' in meta and not set(meta['alt_text']) <= set(meta['slides']):
        return 'meta_incomplete'
    return None


def text_reason(text: str) -> str | None:
    """Checks every published or panel text shares: no private number, credential or sales copy."""
    if PHONE.search(text):
        return 'private_phone_number'
    from .security import contains_secret
    if contains_secret(text):
        return 'credential_like_text'  # The panel's secret scan would refuse the whole export.
    # The research gate's sales-copy rule (isparta.research); not at import
    # time, so state validation stays on the standard library.
    from isparta.readers import norm
    from isparta.research import SALES_PHRASES, SALES_THRESHOLD
    normalized = norm(text)
    if sum(phrase in normalized for phrase in SALES_PHRASES) >= SALES_THRESHOLD:
        return 'promotional_copy_requires_review'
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
    return text_reason(caption)


def story_text_reason(meta: dict) -> str | None:
    """A story has no caption; its meta texts (credit, title, note, alt text) are still checked."""
    texts = [meta.get('credit'), meta.get('title'), meta.get('note'), *(meta.get('alt_text') or {}).values()]
    texts = [t for t in texts if isinstance(t, str)]
    if any('\r' in t or '\x00' in t or len(t) > MAX_META_TEXT for t in texts):
        return 'meta_text_invalid'
    # One joined text, so sales phrases spread over fields still count together.
    return text_reason('\n'.join(texts))


def _slides_reason(images: list[bytes], sizes=SIZES) -> str | None:
    from PIL import Image
    found = set()
    for data in images:
        if len(data) > MAX_BYTES:
            return 'slide_size_invalid'
        try:
            with Image.open(BytesIO(data)) as jpeg:
                if jpeg.format != 'JPEG' or jpeg.mode != 'RGB':
                    return 'slide_not_jpeg'
                found.add(jpeg.size)
                jpeg.verify()
        except (OSError, ValueError, SyntaxError):
            return 'slide_not_jpeg'
    # A carousel is cropped to its first slide's ratio, so every slide matches.
    if len(found) != 1 or next(iter(found)) not in sizes:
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
    story = is_story(meta)
    if reason := _approval_reason(meta) or (_story_meta_reason if story else _meta_reason)(folder, meta):
        return dict(entry, reason=reason)
    entry['scheduled'] = _scheduled(meta)
    if story and (folder / 'caption.txt').exists():
        return dict(entry, reason='kind_mismatch')
    try:
        raw = b'' if story else (folder / 'caption.txt').read_bytes()
        caption = raw.decode('utf-8')
        images = [(folder / name).read_bytes() for name in meta['slides']]
    except (OSError, UnicodeDecodeError):
        return dict(entry, reason='file_mismatch')
    if ((not story and hashlib.sha256(raw).hexdigest() != meta['caption_sha256'])
            or any(hashlib.sha256(data).hexdigest() != meta['slide_sha256'][name] for name, data in zip(meta['slides'], images))):
        return dict(entry, reason='file_mismatch')
    entry.update(caption=caption, slides=[folder / name for name in meta['slides']])
    if story:
        entry['reason'] = story_text_reason(meta) or _slides_reason(images, STORY_SIZES)
    else:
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
    text = STORY if is_story(entry) else meta['caption_sha256']
    return digest('office:' + VERSION + ':' + entry['id'] + ':' + text + ':' + pins)


def asset_paths(entry: dict) -> list[str]:
    prefix = 'story' if is_story(entry) else 'feed'
    return [f"media/{asset_id(entry)}/{prefix}-{index}.jpg" for index in range(1, len(entry['slides']) + 1)]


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


def story_window_reason(scheduled: datetime, at: datetime) -> str | None:
    """None when a story may go out now: from its slot until 14:00 the same day."""
    at = at.astimezone(TZ)
    if at < scheduled:
        return 'not_due'
    if at.date() != scheduled.date() or at.time() >= STORY_LAST:
        return 'expired'  # The day's information; never moved to another day.
    if not DAY_START <= at.time() < NIGHT_START:
        return 'night_pause'
    return None


def rows(store) -> list[dict]:
    return store.rows('SELECT * FROM office_posts ORDER BY claimed_at')


def story_rows(store) -> list[dict]:
    return [dict(r, container_ids=json.loads(r['container_ids']), media_ids=json.loads(r['media_ids']))
            for r in store.rows('SELECT * FROM office_stories ORDER BY claimed_at')]


def _queue_blocked(store) -> bool:
    """A publishing/uncertain office claim (post or story) stops the whole office queue."""
    return bool(store.rows("SELECT id FROM office_posts WHERE status IN ('publishing','uncertain') "
                           "UNION ALL SELECT id FROM office_stories WHERE status IN ('publishing','uncertain')"))


def export(store, public_dir: Path, at: datetime, queue: Path = QUEUE) -> dict:
    """Panel state and Pages media for every entry; rejected entries show why."""
    claims = {r['id']: r for r in rows(store)}
    claims.update({r['id']: r for r in story_rows(store)})
    entries = []
    for entry in load_queue(queue):
        row = claims.get(entry['id'])
        meta = entry['meta']
        story = is_story(meta)
        item = {'id': entry['id'],
                'office_content_id': meta.get('office_content_id') if type(meta.get('office_content_id')) is int else None,
                'kind': meta.get('kind') if meta.get('kind') in KINDS + (STORY,) else None,
                'scheduled_at': entry['scheduled'].isoformat() if entry['scheduled'] else None}
        if row and story:
            item.update(status=row['status'], claimed_at=row['claimed_at'], media_ids=row['media_ids'])
        elif row:
            item.update(status=row['status'], claimed_at=row['claimed_at'], media_id=row['media_id'],
                        permalink=row['permalink'])
        elif entry['reason']:
            item.update(status='rejected', reason=entry['reason'])
        elif story and story_window_reason(entry['scheduled'], at) == 'expired':
            item.update(status='expired')
        else:
            window = (story_window_reason if story else window_reason)(entry['scheduled'], at)
            item.update(status='planned', window=window or 'due')
        if not entry['reason']:
            if not story:
                item['caption'] = entry['caption']
            if item['status'] in ('planned', 'publishing', 'uncertain'):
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
    story = is_story(entry)
    sizes = STORY_SIZES if story else SIZES
    try:
        response = api.session.get(site + '/data.json', timeout=(8, 20), allow_redirects=False)
        if response.status_code != 200 or len(response.content) > 8_000_000:
            return None
        rows_ = (response.json().get('office_queue') or {}).get('entries') or []
        deployed = next((r for r in rows_ if isinstance(r, dict) and r.get('id') == entry['id']), None)
        if (not deployed or deployed.get('status') != 'planned' or deployed.get('assets') != paths
                or deployed.get('sha256') != expected or deployed.get('kind') != entry['meta']['kind']
                or deployed.get('caption') != (None if story else entry['caption'])):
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
                if jpeg.format != 'JPEG' or jpeg.size not in sizes:
                    return None
            urls.append(url)
        return urls
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError, OSError):
        return None


def _settings() -> dict:
    from .weather import REPOSITORY
    settings = json.loads((ROOT / 'config/runtime.json').read_text(encoding='utf-8'))
    ok = (settings.get('repository') == REPOSITORY and settings.get('publishing_enabled') is True
          and settings.get('meta_connected') is True and settings.get('office_queue_enabled') is True)
    return settings if ok else {}


def _profile_enabled() -> bool:
    return bool(_settings())


def _story_profile_enabled() -> bool:
    return _settings().get('office_story_enabled') is True


def _permalink(api, media: str) -> str | None:
    import requests
    try:
        value = api.call(media, 'GET', fields='permalink').get('permalink')
    except (requests.RequestException, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        return None
    return value if isinstance(value, str) and PERMALINK.fullmatch(value) else None


def publish(store, at: datetime, site_url: str, adapter=None, checkpoint=None, *, city_status: str | None = None,
            queue: Path = QUEUE) -> dict:
    """Office posts (single/carousel); stories go through publish_story."""
    import requests  # Not at import time: state validation runs on the standard library only.
    at = at.astimezone(TZ)
    if checkpoint is None or not _profile_enabled():
        return {'status': 'disabled'}
    from .weather_data import SITE
    if site_url.rstrip('/') != SITE:
        raise ValueError('Unexpected Isparta office queue media site')
    entries = [e for e in load_queue(queue) if not is_story(e)]
    claimed = rows(store)
    taken = {r['id'] for r in claimed}
    rejected = {e['id']: e['reason'] for e in entries if e['reason'] and e['id'] not in taken}
    result = {'rejected': rejected} if rejected else {}
    from .instagram import Instagram
    api = adapter or Instagram()
    if not api.enabled():
        return {'status': 'disabled', **result}
    missing = [r for r in claimed if r['status'] == 'published' and not r['permalink']]
    if _queue_blocked(store):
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
    from .instagram import QUOTA_FULL, quota_blocks
    if quota_blocks(api):  # An uncertain claim here would stop the whole office queue.
        return {'status': QUOTA_FULL, 'id': entry['id'], **result}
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


def story_spacing(store, at: datetime) -> bool:
    """True while the weather/pharmacy story is publishing or went out within STORY_GAP."""
    at = at.astimezone(TZ)
    days = (at.date().isoformat(), (at - timedelta(days=1)).date().isoformat())
    for table in ('weather_stories', 'pharmacy_stories'):
        for row in store.rows(f'SELECT status,published_at FROM {table} WHERE day IN (?,?)', days):
            if row['status'] == 'publishing':
                return True
            try:
                stamp = datetime.fromisoformat(row['published_at']) if row['published_at'] else None
            except (TypeError, ValueError):
                stamp = None
            if stamp and stamp.tzinfo and abs(at - stamp) < STORY_GAP:
                return True
    return False


def publish_story(store, at: datetime, site_url: str, adapter=None, checkpoint=None, *, queue: Path = QUEUE) -> dict:
    """Owner-approved office story: frames in order through the official story adapter."""
    import requests  # Not at import time: state validation runs on the standard library only.
    at = at.astimezone(TZ)
    if checkpoint is None or not _story_profile_enabled():
        return {'status': 'disabled'}
    from .weather_data import SITE
    if site_url.rstrip('/') != SITE:
        raise ValueError('Unexpected Isparta office queue media site')
    entries = [e for e in load_queue(queue) if is_story(e)]
    claimed = story_rows(store)
    taken = {r['id'] for r in claimed}
    rejected = {e['id']: e['reason'] for e in entries if e['reason'] and e['id'] not in taken}
    result = {'rejected': rejected} if rejected else {}
    from .instagram import Instagram
    api = adapter or Instagram()
    if not api.enabled():
        return {'status': 'disabled', **result}
    if _queue_blocked(store):
        return {'status': 'awaiting_resolution', **result}
    waiting = [e for e in entries if not e['reason'] and e['id'] not in taken]
    windows = {e['id']: story_window_reason(e['scheduled'], at) for e in waiting}
    expired = sorted(i for i, w in windows.items() if w == 'expired')
    if expired:
        result['expired'] = expired
    due = [e for e in waiting if windows[e['id']] is None]
    if any(r['day'] == at.date().isoformat() for r in claimed):
        return {'status': 'daily_limit', **result}
    if not due:
        pending = [w for w in windows.values() if w != 'expired']
        status = 'not_due' if 'not_due' in pending else 'night_pause' if pending else 'expired' if expired else 'empty'
        return {'status': status, **result}
    if story_spacing(store, at):
        return {'status': 'story_spacing', **result}
    from .weather import account_matches
    try:
        if not account_matches(api):
            return {'status': 'account_mismatch', **result}
    except (requests.RequestException, RuntimeError, ValueError, TypeError, KeyError):
        return {'status': 'account_mismatch', **result}
    entry = due[0]
    urls = _deployed(api, SITE, entry)
    if not urls:
        return {'status': 'media_not_deployed', 'id': entry['id'], **result}
    from .instagram import QUOTA_FULL, quota_blocks
    if quota_blocks(api, len(urls)):  # Every frame is its own publication.
        return {'status': QUOTA_FULL, 'id': entry['id'], **result}
    with store.db:
        changed = store.db.execute("INSERT OR IGNORE INTO office_stories(id,day,status,claimed_at,container_ids,media_ids) "
                                   "VALUES(?,?,'publishing',?,'[]','[]')", (entry['id'], at.date().isoformat(), at.isoformat()))
    if changed.rowcount != 1:
        return {'status': 'awaiting_resolution', **result}
    checkpoint()  # Durable claim before the first Meta mutation.
    containers, media = [], []
    try:
        for url in urls:
            container = api.container([url], '', True)
            if not isinstance(container, str) or not re.fullmatch(r'\d{1,32}', container):
                raise ValueError('Invalid office story container identity')
            containers.append(container)
            with store.db:
                store.db.execute('UPDATE office_stories SET container_ids=? WHERE id=?', (json.dumps(containers), entry['id']))
            checkpoint()
            api.wait(container)
            item = api.call(f'{api.account}/media_publish', creation_id=container)['id']
            if not isinstance(item, str) or not re.fullmatch(r'\d{1,32}', item):
                raise ValueError('Invalid office story media identity')
            media.append(item)
            with store.db:
                store.db.execute('UPDATE office_stories SET media_ids=? WHERE id=?', (json.dumps(media), entry['id']))
            checkpoint()
        with store.db:
            store.db.execute("UPDATE office_stories SET status='published' WHERE id=?", (entry['id'],))
    except (requests.RequestException, RuntimeError, KeyError, ValueError, TypeError):
        with store.db:
            store.db.execute("UPDATE office_stories SET status='uncertain' WHERE id=?", (entry['id'],))
        checkpoint()
        return {'status': 'uncertain', 'id': entry['id'], 'confirmed_frames': len(media), **result}
    checkpoint()
    return {'status': 'published', 'id': entry['id'], 'kind': STORY, 'media_ids': media, **result}


def validate_row(row) -> None:
    key, day, status, claimed_at, container, media, permalink = row
    if (not ID.fullmatch(str(key)) or status not in STATES or not isinstance(day, str)
            or date.fromisoformat(day).isoformat() != day or datetime.fromisoformat(claimed_at).tzinfo is None
            or (container is not None and not re.fullmatch(r'\d{1,32}', container))
            or (media is not None and not re.fullmatch(r'\d{1,32}', media))
            or (permalink is not None and not PERMALINK.fullmatch(permalink))
            or (status == 'published' and not media) or (permalink is not None and status != 'published')):
        raise ValueError('Invalid office post record')


def validate_story_row(row) -> None:
    key, day, status, claimed_at, containers, media = row
    try:
        ids = [json.loads(containers), json.loads(media)]
        stamp = datetime.fromisoformat(claimed_at)
        valid_day = isinstance(day, str) and date.fromisoformat(day).isoformat() == day
    except (TypeError, ValueError):
        raise ValueError('Invalid office story record') from None
    if (not ID.fullmatch(str(key)) or status not in STATES or not valid_day or stamp.tzinfo is None
            or stamp.astimezone(TZ).date().isoformat() != day
            or any(not isinstance(v, list) or len(v) > MAX_STORY_FRAMES for v in ids)
            or any(not isinstance(x, str) or not re.fullmatch(r'\d{1,32}', x) for v in ids for x in v)
            or len(ids[1]) > len(ids[0])
            or (status == 'published' and (not ids[1] or len(ids[0]) != len(ids[1])))):
        raise ValueError('Invalid office story record')
