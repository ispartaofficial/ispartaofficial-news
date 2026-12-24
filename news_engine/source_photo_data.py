"""Public-safe source-photo evidence. Standard library only for state writes."""
import json
import re
from datetime import datetime
from urllib.parse import urlsplit

from .domain import digest
from .image_safety import validate_jpeg,MAX_CACHE_BYTES,MAX_CACHED_IMAGES

VERSION='source-photo-v1'
INSTAGRAM_VERSION='source-photo-instagram-v1'
EVENT_VERSION='source-photo-event-v1'
FIELDS={'version','source_id','source_url','image_url','title','published_at','checked_at','subject','sha256'}
INSTAGRAM_FIELDS=(FIELDS-{'image_url'})|{'media_id'}
EVENT_FIELDS=(FIELDS-{'published_at'})|{'start','end'}
# Another source's photograph of this same story. The record stays bound to the
# story that shows it and names the page and publisher the picture came from.
STORY_VERSION='source-photo-story-v1'
STORY_FIELDS=FIELDS|{'photo_source_id','photo_source_name','photo_url'}
# Current news outside the reviewed topics: the publisher's own photo of this
# exact article, checked as a photograph rather than against a topic label.
ARTICLE_PHOTO='article_photo'
SUBJECTS=(ARTICLE_PHOTO,'thyme_herbs','meeting','flood','traffic','citrus_harvest','roadworks','hiking','glass_litter','football','landscape','parking','bus','electrical','water_utility','weather_sky','land_planning','education','health_workspace','public_service','food','market','concert','theatre','cinema','festival','culture','animal_care','citrus_processing','public_park')
EVENT_SUBJECTS=('theatre','concert','cinema','festival','culture','family','sport','market','food','education','yoga','tile_art','workshop','event_poster','electrical','water_utility')

# Reviewed publisher-owned delivery origins. Exact source host, CDN host and
# path namespace are mandatory; this never grants arbitrary subdomain trust.
IMAGE_ORIGINS = {
    # 12 Nov 2026: Bubilet added `format=auto` to its transform options.
    'bubilet-isparta': ('www.bubilet.com.tr', 'cdn.bubilet.com.tr',
                r'/cdn-cgi/image/width=\d{2,4},quality=\d{2,3}(?:,format=auto)?/files/Etkinlik/[A-Za-z0-9_.-]+\.(?:jpe?g|png|webp)'),
    'haber32': ('www.haber32.com.tr', 'haber32comtr.teimg.com',
                r'/(?:crop/\d{2,4}x\d{2,4}/)?haber32-com-tr/uploads/[A-Za-z0-9_./-]+\.(?:jpe?g|png|webp)'),
    'bomba32': ('www.bomba32.com', 'bomba32com.teimg.com',
                r'/(?:crop/\d{2,4}x\d{2,4}/)?bomba32-com/uploads/[A-Za-z0-9_./-]+\.(?:jpe?g|png|webp)'),
    # Same publisher platform as Bomba32 (5 Nov 2026 check: og:image and hero).
    'demokrat32': ('www.demokrat32.com', 'demokrat32com.teimg.com',
                r'/(?:crop/\d{2,4}x\d{2,4}/)?demokrat32-com/uploads/[A-Za-z0-9_./-]+\.(?:jpe?g|png|webp)'),
    'uyan32': ('www.uyan32.com', 'uyan32com.teimg.com',
                r'/(?:crop/\d{2,4}x\d{2,4}/)?uyan32-com/uploads/[A-Za-z0-9_./-]+\.(?:jpe?g|png|webp)'),
    'ajans32': ('www.ajans32.com', 'cdn.ajans32.com',
                r'/news(?:_t|_ts)?/\d+\.(?:jpe?g|png|webp)'),
    # 15 Nov 2026: Davraz Haber's article photos live under its own tenant
    # folder (1054) on its news platform's shared CDN; other tenants stay out.
    'davrazhaber': ('www.davrazhaber.com.tr', 'cdn.haberyazilimiai.com',
                    r'/uploads/1054/images/haber/(?:\d{4}/\d{2}/\d{2}/)?[a-z0-9-]+\.(?:jpe?g|png|webp)'),
}
# 24 Dec 2026, owner's photo permission for the agency sources (credit line
# required, news_engine.collect.ROBOTS_PHOTO_PERMISSIONS): each publisher's own
# image host and article-photo path only, checked on live pages that day.
IMAGE_ORIGINS.update({
    'dha-isparta': ('www.dha.com.tr', 'image.dha.com.tr',
                    r'/i/dha/\d{1,3}/\d{1,4}x\d{1,4}/[a-f0-9]{24}\.(?:jpe?g|png|webp)'),
    'haberler-isparta': ('www.haberler.com', 'foto.haberler.com',
                         r'/(?:crop/\d{2,4}x\d{1,4}/)?haber/20\d{2}/\d{2}/\d{2}/[a-z0-9-]+-\d{7,}(?:(?:_\d+)?_amp|_o)\.jpg'),
    'sondakika-isparta': ('www.sondakika.com', 'foto.sondakika.com',
                          r'/(?:crop/\d{2,4}x\d{1,4}/(?:webp/)?)?haber/20\d{2}/\d{2}/\d{2}/[a-z0-9-]+-\d{7,}(?:(?:_\d+)?_sd|_o)\.jpg'),
})
# 24 Dec 2026 ("Tüm mevcut kaynaklar bugün ki ler dahil"): Kanal32's article
# photographs live under its own tenant folder (13754) on its platform's image
# host, whose robots.txt allows every path. Its logos (cdn.haberyazilimiai.com
# /uploads/13754/logo/) and other tenants stay out.
IMAGE_ORIGINS['kanal32'] = ('www.kanal32.com.tr', 'cdn.webaksiyon.com',
                            r'/uploads/13754/20\d{2}/\d{2}/\d{2}/[a-z0-9-]+\.(?:jpe?g|png|webp)')
# Their page hosts serve only interface files (Sondakika.com's video-play icons
# sat inside the article on 24 Dec); news photographs come from the image host.
IMAGE_HOST_ONLY = frozenset(('dha-isparta', 'haberler-isparta', 'sondakika-isparta'))
# Biletinial names each session's poster on its own image host (12 Nov 2026 check).
BILETINIAL = ('biletinial-isparta', 'biletinial-isparta-sahne')
IMAGE_ORIGINS.update({sid: ('biletinial.com', 'b6s54eznn8xq.merlincdn.net',
                            r'/Uploads/Films/[A-Za-z0-9_.-]+\.(?:jpe?g|png|webp)') for sid in BILETINIAL})


def approved_image_url(source_id, source_url, image_url):
    from .security import public_url
    if not public_url(image_url) or len(image_url) > 2048:
        return False
    page, image = urlsplit(source_url), urlsplit(image_url)
    if image.hostname == page.hostname and source_id not in IMAGE_HOST_ONLY:
        return True
    origin = IMAGE_ORIGINS.get(source_id)
    return bool(origin and page.hostname == origin[0] and image.hostname == origin[1]
                and not image.query and not image.fragment
                and not any(part in ('.', '..') for part in image.path.split('/'))
                and re.fullmatch(origin[2], image.path, re.I))


def key(item_id,revision,evidence):
    # Each new source check is a separate binding. Never refresh the timestamp
    # of evidence already frozen by another publication of the same article.
    return digest(evidence.get('version',VERSION)+item_id+str(revision)+json.dumps(evidence,sort_keys=True,ensure_ascii=False))


def validate_evidence(value):
    from .security import assert_no_secrets,public_url
    if not isinstance(value,dict):raise ValueError('Invalid source photo evidence')
    instagram=value.get('version')==INSTAGRAM_VERSION
    event=value.get('version')==EVENT_VERSION
    story=value.get('version')==STORY_VERSION
    if (set(value)!=(EVENT_FIELDS if event else INSTAGRAM_FIELDS if instagram else STORY_FIELDS if story else FIELDS)
            or value['version'] not in (VERSION,INSTAGRAM_VERSION,EVENT_VERSION,STORY_VERSION)
            or value['subject'] not in (EVENT_SUBJECTS if event else SUBJECTS)):
        raise ValueError('Invalid source photo evidence')
    assert_no_secrets(value)
    if (not public_url(value['source_url']) or len(value['source_url'])>2048
            or not isinstance(value['source_id'],str) or not re.fullmatch(r'[a-z0-9-]{1,80}',value['source_id'])
            # A show can have a one-word name ("Perde", "Kadın"); a headline cannot.
            or not isinstance(value['title'],str) or not (2 if event else 8)<=len(value['title'])<=240
            or not all(isinstance(value[k],str) and datetime.fromisoformat(value[k]).tzinfo is not None
                       for k in (('checked_at','start','end') if event else ('checked_at','published_at')))
            or not isinstance(value['sha256'],str) or not re.fullmatch(r'(?:[a-f0-9]{2}:){31}[a-f0-9]{2}',value['sha256'])):
        raise ValueError('Invalid source photo evidence')
    if story and (not public_url(value['photo_url']) or len(value['photo_url'])>2048
                  or not isinstance(value['photo_source_id'],str) or not re.fullmatch(r'[a-z0-9-]{1,80}',value['photo_source_id'])
                  or not isinstance(value['photo_source_name'],str) or not 2<=len(value['photo_source_name'])<=120):
        raise ValueError('Invalid same-story photograph identity')
    if event and datetime.fromisoformat(value['end']) < datetime.fromisoformat(value['start']):
        raise ValueError('Invalid event photograph interval')
    if instagram:
        parts=urlsplit(value['source_url'])
        if (parts.hostname!='www.instagram.com' or parts.query or parts.fragment
                or not re.fullmatch(r'/p/[a-zA-Z0-9_-]{5,40}/',parts.path)
                or not isinstance(value['media_id'],str) or not re.fullmatch(r'\d{8,32}',value['media_id'])):
            raise ValueError('Invalid Instagram photograph identity')
    elif not approved_image_url(*((value['photo_source_id'], value['photo_url']) if story
                                  else (value['source_id'], value['source_url'])), value['image_url']):
        raise ValueError('Invalid article photograph identity')
    return value


def validate_record(photo_id,item_id,revision,payload,image):
    value=validate_evidence(json.loads(payload))
    if (type(revision) is not int or not 1<=revision<=1000000
            or any(not isinstance(v,str) or not re.fullmatch(r'[a-f0-9]{24}',v) for v in (photo_id,item_id))):
        raise ValueError('Invalid source photo record')
    validate_jpeg(image)
    import hashlib
    if hashlib.sha256(image).digest().hex(':')!=value['sha256'] or key(item_id,revision,value)!=photo_id:
        raise ValueError('Source photo fingerprint mismatch')
    return value


def valid_bindings(value):
    return (isinstance(value,dict) and len(value)<=1 and all(
        index=='0' and isinstance(photo,str) and re.fullmatch(r'[a-f0-9]{24}',photo)
        for index,photo in value.items()))


def reviewed_ticket_source(source):
    return (source.get('id') in ('bubilet','bubilet-bademler','bubilet-isparta')
            and urlsplit(source.get('url','')).hostname == 'www.bubilet.com.tr'
            and (source.get('kind') == 'ticketing' or source.get('reader') == 'ticketing'))


def delivery_sources(sources):
    # A reviewed CDN with HTTP 404/410 robots has no published robot rules.
    # Existing disallow rules, 403/429/5xx, redirects, TLS and MIME checks stay
    # closed. This opt-in does not apply to any other publisher/CDN.
    # Biletinial's poster host (owner decision, 12 Nov 2026) is an object store:
    # it serves every poster publicly and answers 403 for the robots.txt it lacks.
    # DHA's image host answers robots.txt with a redirect to a missing file
    # (24 Dec 2026): it publishes no rules, as DHA's own site does not.
    return [{'enabled':True,'url':'https://'+origin[1]+'/',
             'allow_missing_robots': (origin[1]=='cdn.bubilet.com.tr' and reviewed_ticket_source(sources[sid]))
                                     or (origin[1]=='image.dha.com.tr' and sid=='dha-isparta'),
             'robots_absent_as_403': origin[1]=='b6s54eznn8xq.merlincdn.net' and sid in BILETINIAL}
            for sid,origin in IMAGE_ORIGINS.items() if sid in sources
            and urlsplit(sources[sid]['url']).hostname==origin[0]]


def same_event_artwork(evidence,item):
    # A provider's date-free poster can belong to several exact sessions of
    # the same show. Each new session still needs source binding AND OCR.
    from .domain import normalized
    if (evidence.get('version')!=EVENT_VERSION or item.get('kind')!='event'
            or evidence.get('source_id')!=item.get('source_id')
            or item.get('source_id') not in ('bubilet','bubilet-bademler','bubilet-isparta',*BILETINIAL)
            or evidence.get('subject')!=photo_subject_for_reuse(item)
            or normalized(evidence.get('title',''))!=normalized(item.get('title',''))):
        return False
    a,b=urlsplit(evidence.get('source_url','')),urlsplit(item.get('url',''))
    if item['source_id'] in BILETINIAL:
        # Every session of one show lives on that show's single page.
        return a.hostname==b.hostname=='biletinial.com' and not a.query and not b.query and a.path==b.path
    pattern=r'/[^/]+/etkinlik/[a-z0-9-]+/seans/\d+'
    return (a.hostname==b.hostname=='www.bubilet.com.tr' and not a.query and not b.query
            and re.fullmatch(pattern,a.path) and re.fullmatch(pattern,b.path)
            and a.path.rsplit('/seans/',1)[0]==b.path.rsplit('/seans/',1)[0])


def own_photo(evidence,item):
    # Another story's card borrowed this file; it stays the publisher's own.
    return evidence.get('version')==STORY_VERSION and evidence.get('photo_url')==item.get('url')


def photo_subject_for_reuse(item):
    from .source_photos import photo_subject
    return photo_subject(item)
