"""Conservative, article-bound news photos; never infer incident identity from CLIP."""
import io
import json
import os
import re
from datetime import timedelta
from urllib.parse import unquote,urljoin,urlsplit

import requests
from bs4 import BeautifulSoup
from PIL import Image

from .collect import Fetcher,MAX_PICTURE_BYTES,structured
from .domain import canonical,normalized,parse_date
from .illustrations import clean_image
from .security import public_url,contains_secret
from .source_photo_data import VERSION,EVENT_VERSION,key,validate_record,valid_bindings,MAX_CACHE_BYTES,MAX_CACHED_IMAGES,approved_image_url,IMAGE_ORIGINS,delivery_sources,reviewed_ticket_source,same_event_artwork,own_photo,ARTICLE_PHOTO,STORY_VERSION
from .visual_gate import fingerprint
from .visual_match import validate_news_photo,MatchRejected,MatchUnavailable
from .image_safety import IllustrationCheckUnavailable

# One run renews every draft's photograph; two reads left most drafts to a
# generated scene, and the same-story search needs its own reads.
MAX_READS=6
MAX_SOURCE_CHECKS=12
# Session posters on a ticket platform: stable files, read apart from news.
MAX_ARTWORK_READS=4
MAX_ARTWORK_CHECKS=6
MAX_STORY_REPORTS=3
MAX_ARTICLE_IMAGES=2
# A published card keeps its photograph while its Facebook mirror (same day,
# within the hour) and its story can still be checked against the deployed
# file. After that the oldest give way: by 17 Nov all 80 cache slots held
# published cards, and from 18 Nov no new draft could bind its own picture.
PUBLISHED_RETENTION=timedelta(days=2)
ACTIVE=('prepared','publishing','uncertain')
ARCHIVE=re.compile(r'\b(?:ar[şs]iv\w*|temsili\w*|illustration\w*|ill[uü]strasyon\w*|stok|stock|yapay zek[aâ]\w*|ai generated)\b')
# Image generators name their own files (Seferihisar, 25 Dec 2026). A generated
# picture is no photograph of the story, whoever publishes it.
CHROME=re.compile(r'logo|avatar|banner|reklam|placeholder|no-image'
                  r'|gemini[_-]generated[_-]image|chatgpt[_-]image|midjourney',re.I)
RASTER=re.compile(r'\.(?:jpe?g|png|webp)$',re.I)
# Ticket platforms name each session's own artwork in that session's schema.
PROVIDER_ARTWORK=('ticketing','listed_sessions')


# 24 Dec 2026: most of Kanal32's article pictures are screen captures of other
# pages. Its files named as screenshots don't use the 12 Nov own-picture
# exception; every other source keeps that exception unchanged.
SCREENSHOT_SOURCES=frozenset(('kanal32',))
SCREENSHOT_NAME=re.compile(r'ekran-al[iı]nt[iı]s[iı]|ekran-g[oö]r[uü]nt[uü]s[uü]|screen-?shot',re.I)


def screenshot_file(source,url):
    return ((source or {}).get('id') in SCREENSHOT_SOURCES
            and bool(SCREENSHOT_NAME.search(unquote(urlsplit(url).path.rsplit('/',1)[-1]))))


def page_base(soup,final_url):
    """The page's own <base>, when it stays on the page's host."""
    node=soup.select_one('base[href]')
    base=urljoin(final_url,node['href']) if node else final_url
    return base if urlsplit(base).scheme=='https' and urlsplit(base).hostname==urlsplit(final_url).hostname else final_url


def picture_url(base,value):
    """An address on the page's own host written as http is read over https."""
    url=urljoin(base,value);parts=urlsplit(url);host=urlsplit(base).hostname or ''
    if parts.scheme=='http' and (parts.hostname or '').removeprefix('www.')==host.removeprefix('www.'):
        return parts._replace(scheme='https',netloc=host).geturl()
    return url


class NoArticleImage(ValueError):
    """The exact article was read and shows no picture of its own."""


def news_subject(item):
    if item.get('kind') != 'news':
        return None
    from .visual_topics import news_subjects
    return news_subjects(item)[0]



def photo_subject(item):
    if item.get('kind') == 'event':
        if item.get('status') not in ('scheduled','rescheduled'):
            return None
        from .visual_subject import subject
        return subject(item) or ('event_poster' if item.get('category')=='event' else None)
    from .visual_topics import unclassified_news
    from .source_photo_data import ARTICLE_PHOTO
    return news_subject(item) or (ARTICLE_PHOTO if unclassified_news(item) else None)


def identity_dates(item):
    return {k:item.get(k) for k in (('start','end') if item.get('kind')=='event' else ('published_at',))}


def candidate_urls(html,final_url,item,source):
    """Bounded candidates from one exact article/session, never related stories."""
    session_parent = (reviewed_ticket_source(source)
                      and re.fullmatch(re.escape(final_url.rstrip('/')) + r'/seans/\d+', item['url']))
    if canonical(final_url)!=canonical(item['url']) and not session_parent:
        raise ValueError('Article redirected')
    if source.get('photo_identity_reader') == 'isparta-source-images-v1':
        from isparta.source_images import identity_rows
        rows = identity_rows(html, final_url, source)
    else:
        rows = structured(html, final_url, source)
    matches=[row for row in rows if row['kind']==item.get('kind')
             and not row.get('parser_holds') and not row.get('date_conflict')
             and canonical(row['url'])==canonical(item['url'])
             and normalized(row['title'])==normalized(item['title'])
             and all(parse_date(row.get(k))==parse_date(v) and parse_date(v) is not None
                     for k,v in identity_dates(item).items())
             and (item.get('kind')!='event' or all(row.get(k)==item.get(k)
                  for k in ('location','status','time_known')))]
    if len(matches)!=1:raise ValueError('Article identity mismatch')
    soup=BeautifulSoup(html,'html.parser');base_url=page_base(soup,final_url)
    canonical_node=soup.select_one('link[rel="canonical"][href]')
    # 24 Dec 2026: DHA prints "file:///yerel-haberler/..." as its canonical.
    # A canonical that is no public web address names no other page; the
    # identity above (address, headline, date) still binds this article.
    if (canonical_node and urlsplit(urljoin(final_url,canonical_node['href'])).scheme=='https'
            and canonical(urljoin(final_url,canonical_node['href']))!=canonical(final_url if session_parent else item['url'])):
        raise ValueError('Article canonical mismatch')
    if source.get('photo_identity_reader') == 'isparta-source-images-v1' and source.get('reader') in ('sdu','isubu',*PROVIDER_ARTWORK):
        # Each calendar reader scopes image_candidate to this exact session,
        # and rejects shared placeholders before it reaches the photo gate.
        url = matches[0].get('image_candidate')
        if not url:raise NoArticleImage('No session-bound source image')
        if not approved_image_url(item['source_id'], item['url'], url):
            raise ValueError('No session-bound source image')
        if source.get('reader') in PROVIDER_ARTWORK:
            # This exact scheduled session supplies the image in its own
            # schema. Provider posters use transformed CDN URLs, not a body
            # photograph selector.
            return [url]
        nodes = [node for node in soup.select('img[src]') if urljoin(final_url,node['src'])==url]
        if not nodes or any(ARCHIVE.search(normalized(' '.join(str(node.get(k,'')) for k in ('alt','title')))) for node in nodes):
            raise ValueError('Session image label rejected')
        return [url]
    article=soup.select_one(source.get('photo_article_selector') or source.get('article_selector','article .entry-content, article .article-content, article, .news-detail, .haber-detay'))
    if not article:
        # A video or gallery layout has no reviewed body. The identity above is
        # already exact, so the page's own OpenGraph picture is this article's.
        declared=soup.select_one('meta[property="og:image"][content]')
        if not declared:raise NoArticleImage('No article photograph')
        url=picture_url(base_url,declared['content'])
        if not approved_image_url(item['source_id'],item['url'],url) or CHROME.search(urlsplit(url).path):
            raise ValueError('No article image scope')
        return [url]
    # WordPress featured photos often sit beside entry-content inside article.
    article=article.find_parent('article') or article
    heading=soup.select_one(source['title_selector']) if source.get('title_selector') else article.find('h1')
    if heading and normalized(heading.get_text(' ',strip=True))!=normalized(item['title']):
        raise ValueError('Visible article headline mismatch')
    image_alt=soup.select_one('meta[property="og:image:alt"][content]')
    if image_alt and ARCHIVE.search(normalized(image_alt['content'])):
        raise ValueError('Archival article photograph')
    images={};foreign=False
    # The reviewed body can be a sibling of the hero wrapper. Bind its direct
    # paragraphs to the exact body already parsed for this article; do not
    # expand to sidebars, comments or a second infinite-scroll article.
    scope = source.get('photo_inline_scope') or source.get('body_selector')
    body = soup.select_one(scope) if scope else None
    inline = ([node for node in soup.select(source['photo_inline_selector'])
               if any(parent is body for parent in node.parents)]
              if body is not None and source.get('photo_inline_selector') else [])
    inline_nodes = {id(node) for node in inline}
    inline_images = []
    nodes = list({id(node):node for node in article.select('img') + inline}.values())
    for node in nodes:
        if node.find_parent(['aside','nav','footer','header']):continue
        label=normalized(' '.join(str(node.get(k,'')) for k in ('alt','title')))
        figure=node.find_parent('figure')
        if figure and (caption:=figure.find('figcaption')):label+=' '+normalized(caption.get_text(' ',strip=True))
        raw_urls = [node.get('data-src'), node.get('src')]
        # Reviewed lazy-loading publishers omit src entirely. A valid bounded
        # srcset supplies candidates; OpenGraph must still choose an exact one.
        for field in ('srcset', 'data-srcset'):
            value = node.get(field, '')
            if isinstance(value, str) and len(value) <= 8192:
                raw_urls += [m[1] for part in value.split(',')[:12]
                             if (m:=re.fullmatch(r'\s*(\S+)\s+(\d{2,4})w\s*', part)) and int(m[2])<=4096]
        for raw in raw_urls:
            if not isinstance(raw,str):continue
            url=picture_url(base_url,raw)
            if ARCHIVE.search(label) or CHROME.search(urlsplit(url).path):
                continue
            link=node.find_parent('a',href=True)
            if link:
                href=urljoin(final_url,link['href'])
                if canonical(href) not in (canonical(url),canonical(item['url'])):continue
            if not approved_image_url(item['source_id'], item['url'], url):
                # A picture on a host nobody reviewed is still the article's own.
                foreign=foreign or bool(urlsplit(url).scheme in ('http','https') and RASTER.search(urlsplit(url).path))
                continue
            images[url]=label
            if id(node) in inline_nodes and url not in inline_images:
                inline_images.append(url)
    # Natural, directly embedded source photographs are evaluated before an
    # editorial collage. Each actual file is still read and format-checked.
    if inline_images:
        return inline_images[:MAX_ARTICLE_IMAGES]
    primary=soup.select_one('meta[property="og:image"][content]')
    if primary:
        url=picture_url(base_url,primary['content'])
        if url in images:return [url]
        # A WordPress featured img can be a resized derivative of the exact
        # OpenGraph file. Match the same host/path, never filename alone.
        # Publishers may percent-encode the OpenGraph copy of the same address.
        base=lambda value:re.sub(r'-\d{2,5}x\d{2,5}(?=\.(?:jpe?g|png|webp)$)','',canonical(unquote(value)),flags=re.I)
        variants=[image for image in images if base(image)==base(url)]
        if (approved_image_url(item['source_id'], item['url'], url)
                and len(variants)==1):return [variants[0]]
    if not images and foreign:raise ValueError('Article photograph on an unreviewed host')
    if not images:raise NoArticleImage('No article photograph')
    # Several pictures of this one article and no OpenGraph choice: the first
    # in page order are tried, each still format-checked as an actual file.
    return list(images)[:MAX_ARTICLE_IMAGES]


def candidate(html,final_url,item,source):
    """Compatibility accessor; all identity checks precede image selection."""
    return candidate_urls(html,final_url,item,source)[0]


# A camera original is 12-50 megapixels; only a JPEG can be opened already reduced.
PIXELS={'JPEG':60_000_000,'PNG':16_000_000,'WEBP':16_000_000}
WORKING_PIXELS=4_000_000


def reduced(raw):
    """A large original as an upright 1600-pixel copy; the card uses 768 pixels."""
    with Image.open(io.BytesIO(raw)) as image:
        if image.width*image.height<=WORKING_PIXELS:return raw
        image.draft('RGB',(1600,1600))
        pixels=image.convert('RGB');pixels.thumbnail((1600,1600),Image.Resampling.LANCZOS)
        target=io.BytesIO();pixels.save(target,format='JPEG',quality=93)
    return target.getvalue()


def cleaned_photo(raw, *, poster=False):
    if len(raw)>MAX_PICTURE_BYTES:raise ValueError('Oversized source photo')
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if (image.width*image.height>PIXELS.get(image.format,0)
                    or not ((image.width>=480 and image.height>=300 and max(image.size)>=600 and 0.5<=image.width/image.height<=2.6)
                            or (poster and image.width>=480 and image.height>=640 and .5<=image.width/image.height<1.4))
                    or getattr(image,'n_frames',1)!=1 or image.getexif().get(274,1) not in (0,1)):
                # EXIF 0 is undefined/no transform; decoded pixels stay upright.
                # Actual rotation/mirroring values 2..8 remain rejected.
                # Cleaning strips EXIF. Do not silently turn an orientation-
                # dependent photograph sideways or change its displayed frame.
                raise ValueError('Unsupported source photo dimensions')
    except Image.DecompressionBombError:
        raise ValueError('Oversized source photo') from None
    return clean_image(reduced(raw))


def binding_reason(store,post,items,at):
    bindings=post.get('source_photo_keys',{})
    if not bindings:return None
    if not valid_bindings(bindings):return 'visual_review_stale'
    item=items.get(post.get('item_id'),{})
    for index,photo in bindings.items():
        rows=store.rows('SELECT * FROM source_photos WHERE id=?',(photo,))
        if not rows:return 'visual_review_stale'
        row=rows[0]
        try:value=validate_record(row['id'],row['item_id'],row['revision'],row['payload'],row['image'])
        except (ValueError,TypeError):return 'visual_review_stale'
        event=value['version']==EVENT_VERSION
        if ((item.get('kind')=='event')!=event or (not event and post.get('kind')!='news')
                or row['item_id']!=item.get('id') or row['revision']!=item.get('revision')
                or value['source_id']!=item.get('source_id') or value['source_url']!=item.get('url') or value['title']!=item.get('title')
                or any(value.get(k)!=v for k,v in identity_dates(item).items()) or value['subject']!=photo_subject(item)
                or post.get('visual_review',{}).get('images',{}).get(index)!=value['sha256']):
            return 'visual_review_stale'
        if not at-timedelta(hours=1)<=parse_date(value['checked_at'])<=at+timedelta(minutes=5):
            return 'visual_review_stale'
    return None


class SourcePhotos:
    def __init__(self,store,at,directory,sources,*,demo=False,fetcher=None,instagram_photos=None,instagram_checks=None):
        self.store,self.at,self.directory=store,at,directory
        # Source-owned photos don't require a generation service credential.
        # An explicit false also keeps this path closed if generation is enabled.
        self.enabled=not demo and os.getenv('SOURCE_PHOTOS_ENABLED', os.getenv('ILLUSTRATIONS_ENABLED', 'false'))=='true'
        # A source added after the owner's 24 Dec permission is read, but lends no
        # photograph until the owner has that publisher's permission too.
        self.sources={s['id']:s for s in sources if s.get('enabled') and s.get('trusted') and not s.get('photos_pending_permission')
                      and (((s.get('kind') in ('html','rss') or reviewed_ticket_source(s)) and s.get('access')=='robots')
                           or (s.get('kind')=='instagram_api' and s.get('access')=='api'))}
        self.instagram_photos=instagram_photos or {}
        self.fetcher=fetcher
        self.stats={'enabled':self.enabled,'downloaded':0,'reused':0,'rejected':0,'unavailable':0,'deferred':0,
                    'rejection_stages':{},'source_checks':0,'cooldown':0,'evicted':0}
        if instagram_checks is not None:self.stats['instagram']=instagram_checks
        self.reads=0
        self.results={}
        self.items={}
        self.story_checked=set()
        # News whose own article may still show a picture this run did not bind.
        self.unsettled=set()
        # Ticket posters have their own small budget: news photographs re-read
        # every run used all six reads, and no show got its poster (13 Nov).
        self.artwork_reads=0
        self.artwork_checks=0

    def room(self,artwork,*,image=False):
        if artwork:
            return (self.artwork_reads<MAX_ARTWORK_READS if image else
                    self.artwork_reads<MAX_ARTWORK_READS and self.artwork_checks<MAX_ARTWORK_CHECKS)
        return self.reads<MAX_READS

    def spend(self,artwork):
        if artwork:self.artwork_reads+=1
        else:self.reads+=1

    def awaits_original(self,post,items):
        """Owner's rule, 12 Nov: a generated cover only when the article shows no picture."""
        item=items.get(post.get('item_id'))
        return bool(self.enabled and post['status']=='prepared' and item
                    and item['id'] in self.unsettled and not post.get('source_photo_keys'))

    def failure(self,stage,*,unavailable=False):
        # Enumerated pipeline stages, never exception/provider text or URLs.
        if stage not in ('source_read','source_binding','image_read','image_format',
                         'event_text','visual_subject','cache_binding'):
            raise ValueError('Unknown source photograph check stage')
        self.stats['unavailable' if unavailable else 'rejected']+=1
        reasons=self.stats['rejection_stages']
        reasons[stage]=reasons.get(stage,0)+1

    def materialize(self,row):
        validate_record(row['id'],row['item_id'],row['revision'],row['payload'],row['image'])
        self.directory.mkdir(parents=True,exist_ok=True)
        path=self.directory/(row['id']+'.jpg');path.write_bytes(row['image'])
        return path

    def frozen(self):
        return {key for p in self.store.posts() if p['status'] in ('publishing','published','uncertain')
                for key in p.get('source_photo_keys',{}).values()}

    def retired(self):
        """Rows held only by cards published before the retention window, oldest first.

        A draft, an in-flight or an uncertain claim always keeps its pixels.
        """
        holders={}
        for post in self.store.posts():
            for photo in post.get('source_photo_keys',{}).values():
                holders.setdefault(photo,[]).append(post)
        cutoff=self.at-PUBLISHED_RETENTION
        cached={row['id'] for row in self.store.rows('SELECT id FROM source_photos')}
        rows=[]
        for photo,posts in holders.items():
            if photo not in cached or any(p['status'] in ACTIVE for p in posts):continue
            stamps=[parse_date(p.get('published_at')) for p in posts if p['status']=='published']
            if any(stamp is None or stamp>=cutoff for stamp in stamps):continue
            rows.append((max(stamps,default=cutoff),photo))
        return [photo for _,photo in sorted(rows)]

    def retired_reuse(self,item,sha):
        """A published card's photograph stays its own after its cached file is evicted."""
        items={i['id']:i for i in self.store.items()}
        cached={row['id'] for row in self.store.rows('SELECT id FROM source_photos')}
        for post in self.store.posts():
            if post['status'] not in ('published','publishing','uncertain') or post.get('item_id')==item['id']:
                continue
            images=post.get('visual_review',{}).get('images',{})
            for index,photo in post.get('source_photo_keys',{}).items():
                if photo in cached or images.get(index)!=sha:continue
                owner=items.get(post.get('item_id'))
                # The same show's poster on another of its sessions, as for cached rows.
                if owner and owner.get('kind')=='event' and same_event_artwork(
                        {'version':EVENT_VERSION,'source_id':owner['source_id'],'source_url':owner['url'],
                         'title':owner['title'],'subject':photo_subject(owner)},item):
                    continue
                return True
        return False

    def prune(self,allowed_ids):
        from .source_photo_retry import prune
        prune(self.store,allowed_ids)
        frozen=self.frozen()
        with self.store.db:
            for row in self.store.rows('SELECT id,item_id FROM source_photos'):
                if row['item_id'] not in allowed_ids and row['id'] not in frozen:
                    self.store.db.execute('DELETE FROM source_photos WHERE id=?',(row['id'],))

    def image(self,item):
        return self.article_image(item) or self.story_image(item)

    def news_urls(self,item,source):
        html,final=self.fetcher.get(item['url'])
        return candidate_urls(html,final,item,source)

    def story_image(self,item):
        """A real photograph from another source's report of this same story."""
        if item['id'] in self.story_checked:return self.results.get(item['id'])
        self.story_checked.add(item['id'])
        if item.get('kind')!='news' or contains_secret(item) or not (expected:=photo_subject(item)):return None
        from .same_story import reports
        from .source_photo_retry import active
        found=reports(item,self.items.values())
        for donor in found[:MAX_STORY_REPORTS]:
            source=self.sources.get(donor['source_id'])
            if (not source or source['kind'] not in ('html','rss') or contains_secret(donor)
                    or not public_url(donor['url']) or urlsplit(donor['url']).hostname!=urlsplit(source['url']).hostname
                    or active(self.store,donor,self.at)):
                continue
            if self.reads>=MAX_READS or self.stats['source_checks']>=MAX_SOURCE_CHECKS:
                self.stats['deferred']+=1;return None
            self.stats['source_checks']+=1
            try:
                if self.fetcher is None:
                    self.fetcher=Fetcher(list(self.sources.values())+delivery_sources(self.sources))
                urls=self.news_urls(donor,source)
            except (requests.RequestException,ValueError,TypeError,KeyError,OSError):
                self.failure('source_binding');continue
            for url in urls:
                if self.reads>=MAX_READS:
                    self.stats['deferred']+=1;return None
                self.reads+=1
                try:
                    raw,final_image=self.fetcher.image(url)
                    if final_image!=url:raise ValueError('Image redirected')
                    image=cleaned_photo(raw)
                    validate_news_photo(image,ARTICLE_PHOTO)
                    evidence={'version':STORY_VERSION,'source_id':item['source_id'],'source_url':item['url'],
                              'image_url':url,'title':item['title'],**identity_dates(item),
                              'checked_at':self.at.isoformat(),'subject':expected,'sha256':fingerprint(image),
                              'photo_source_id':donor['source_id'],'photo_source_name':donor['source_name'],
                              'photo_url':donor['url']}
                    if result:=self.save(item,evidence,image,shared={other['id'] for other in found}):
                        return result
                except (MatchUnavailable,IllustrationCheckUnavailable):
                    self.failure('visual_subject',unavailable=True);return None
                except (requests.RequestException,ValueError,TypeError,KeyError,OSError):
                    self.failure('visual_subject')
        return None

    def credit(self,post):
        """The publisher to name when this card's photograph came from another source,
        or the credit a source's recorded photo permission requires (24 Dec 2026)."""
        for photo in post.get('source_photo_keys',{}).values():
            for row in self.store.rows('SELECT payload FROM source_photos WHERE id=?',(photo,)):
                payload=json.loads(row['payload'])
                return self.required_credit(post) or payload.get('photo_source_name')
        return None

    def required_credit(self,post):
        """The credit line a permitted photograph may never appear without."""
        from .collect import photo_permission,photo_permitted
        for photo in post.get('source_photo_keys',{}).values():
            for row in self.store.rows('SELECT payload FROM source_photos WHERE id=?',(photo,)):
                payload=json.loads(row['payload'])
                origin=payload.get('photo_source_id') or payload.get('source_id')
                permission=photo_permission(self.sources.get(origin) or {})
                if permission and photo_permitted(payload.get('image_url',''),{origin}):
                    return permission['credit']
                # 24 Dec 2026, owner: "Tüm kaynaklardan fotoğraf iznimiz var".
                # Every reviewed source's photograph carries that source's credit.
                credit=(self.sources.get(origin) or {}).get('photo_credit')
                if isinstance(credit,str) and credit.strip():
                    return credit
        return None

    def article_image(self,item):
        if item['id'] in self.results:return self.results[item['id']]
        self.results[item['id']]=None
        source=self.sources.get(item['source_id']);expected=photo_subject(item)
        if (not source or not expected or contains_secret(item) or not public_url(item['url'])
                or urlsplit(item['url']).hostname!=urlsplit(source['url']).hostname):return None
        if source['kind']=='instagram_api':
            if item.get('kind')!='news':return None
            result=self.instagram_photos.get(item['url'])
            if not result:return None
            if self.reads>=MAX_READS:self.stats['deferred']+=1;return None
            self.reads+=1
            try:
                evidence,image=result
                # Artifact provenance is revalidated by the consumer; check it
                # again against the actual durable item revision before binding.
                if (evidence['source_id']!=item['source_id'] or evidence['title']!=item['title']
                        or evidence['published_at']!=item['published_at'] or evidence['subject']!=expected):
                    raise ValueError('Instagram photo changed')
                try:
                    validate_news_photo(image,expected)
                except MatchRejected:
                    validate_news_photo(image,ARTICLE_PHOTO)
                return self.save(item,evidence,image)
            except MatchUnavailable:self.stats['unavailable']+=1
            except (ValueError,TypeError,KeyError,OSError):self.stats['rejected']+=1
            return None
        rows=self.store.rows('SELECT * FROM source_photos WHERE item_id=? AND revision=?',(item['id'],item['revision']))
        for row in rows:
            value=validate_record(row['id'],row['item_id'],row['revision'],row['payload'],row['image'])
            if (row['id'] not in self.frozen() and value['title']==item['title'] and value['source_url']==item['url']
                    and value['source_id']==item['source_id'] and all(value.get(k)==v for k,v in identity_dates(item).items())
                    and value['subject']==expected
                    and self.at-timedelta(minutes=45)<=parse_date(value['checked_at'])<=self.at+timedelta(minutes=5)):
                self.stats['reused']+=1
                self.results[item['id']]=(row['id'],self.materialize(row))
                return self.results[item['id']]
        from .source_photo_retry import active,remember,stage as waiting_stage
        # A news article's own picture and a ticket session's own artwork are the
        # original image: the checks below rank them and no longer refuse one.
        artwork=item.get('kind')=='event' and source.get('reader') in PROVIDER_ARTWORK
        own=item.get('kind')=='news' or artwork
        # A lettered cover stays lettered: reading it again in every run took the
        # image slots of other stories (30 Dec 2026), so it waits like any failure.
        strict=item.get('kind')=='news' and source.get('photo_check')=='photograph_only'
        obsolete = (('image_read',) if reviewed_ticket_source(source) else ()) + (('visual_subject','event_text') if own and not strict else ())
        if own:self.unsettled.add(item['id'])
        if active(self.store,item,self.at,obsolete=obsolete):
            if waiting_stage(self.store,item)=='no_image':self.unsettled.discard(item['id'])
            self.stats['cooldown']+=1;return None
        if not self.room(artwork) or (self.stats['source_checks']>=MAX_SOURCE_CHECKS and not artwork):
            self.stats['deferred']+=1;return None
        # Missing images consume bounded page checks, not binary-image slots.
        self.stats['source_checks']+=1
        if artwork:self.artwork_checks+=1
        stage='source_read'
        try:
            if self.fetcher is None:
                cdns = delivery_sources(self.sources)
                self.fetcher=Fetcher(list(self.sources.values()) + cdns)
            page_url = item['url']
            if (source.get('photo_identity_reader') == 'isparta-source-images-v1'
                    and source.get('reader') == 'ticketing'):
                # The reviewed provider serves parent HTML at session URLs
                # without redirecting. Re-read the parent, then require the
                # original exact session/title/date/venue in candidate_urls.
                page_url = re.sub(r'/seans/\d+$', '', page_url)
            html,final=self.fetcher.get(page_url)
            stage='source_binding'
            urls=candidate_urls(html,final,item,source)
        except NoArticleImage:
            # Only now may a scene be generated for this story.
            self.unsettled.discard(item['id'])
            self.failure(stage);remember(self.store,item,self.at,'no_image');return None
        except (requests.RequestException,ValueError,TypeError,KeyError,OSError):
            self.failure(stage);remember(self.store,item,self.at,stage);return None
        last_failure=None
        held=[]
        for url in urls:
            # Every attempted image, including network/quality failures,
            # consumes one of this run's image slots.
            if not self.room(artwork,image=True):
                self.stats['deferred']+=1;last_failure=None;break
            self.spend(artwork)
            stage='image_read'
            try:
                raw,final_image=self.fetcher.image(url)
                if final_image!=url:raise ValueError('Image redirected')
                stage='image_format'
                image=cleaned_photo(raw,poster=item.get('kind')=='event')
                if item.get('kind')=='event':
                    try:
                        stage='event_text'
                        from .event_image_text import validate as validate_event_text
                        with Image.open(io.BytesIO(image)) as pixels:portrait=pixels.width<pixels.height
                        promotional = validate_event_text(image,item,poster=portrait)
                        stage='visual_subject'
                        from .visual_match import validate_event_photo
                        if not promotional:
                            validate_event_photo(image,expected)
                    except (ValueError,IllustrationCheckUnavailable):
                        if not artwork:raise
                        held.append((url,image));continue
                else:
                    # The publisher's headline band under the photograph is cut
                    # away; the picture itself is never redrawn.
                    from .headline_band import without_band
                    image=without_band(image)
                    if strict:
                        # 30 Dec 2026, Isparta Manşet and Yalvaç Haber print their
                        # headline, logo and follow strip on most covers. Such a
                        # cover is no exception like the ones below: the file is
                        # read for printed text and the card waits for a clean one.
                        stage='visual_subject'
                        validate_news_photo(image,ARTICLE_PHOTO)
                        stage='cache_binding'
                        return self.bind(item,url,image,expected)
                    try:
                        try:
                            validate_news_photo(image,expected)
                        except MatchRejected:
                            from .visual_match import validate_headline_photo
                            try:
                                validate_headline_photo(image,expected,item['title'])
                            except (ValueError,IllustrationCheckUnavailable):
                                from .reviewed_source_photos import reviewed_photo
                                if not reviewed_photo(image,item,url,expected):raise
                    except (ValueError,IllustrationCheckUnavailable):
                        # The check ranks this article's pictures; it refuses none.
                        held.append((url,image));continue
                stage='cache_binding'
                return self.bind(item,url,image,expected)
            except (MatchUnavailable,IllustrationCheckUnavailable):
                # A missing checker cannot improve on another photograph.
                self.failure(stage,unavailable=True);last_failure='checker_unavailable';break
            except (requests.RequestException,ValueError,TypeError,KeyError,OSError):
                self.failure(stage)
                last_failure='poster_delivery_v2' if stage=='image_read' and reviewed_ticket_source(source) else stage
        # No picture passed the model check. The publisher's own picture of this
        # exact article is used all the same (owner's rule, 12 Nov): a headline
        # banner or a portrait is the story's real image, a scene is not.
        for url,image in held:
            if screenshot_file(source,url):
                # Owner, 24 Dec 2026 ("Evet, düzelt"): a screen capture is no
                # exception to the photograph check; it covers a card only after
                # passing it like any other picture.
                continue
            try:
                return self.bind(item,url,image,expected)
            except (ValueError,TypeError,KeyError,OSError):
                self.failure('cache_binding');last_failure='cache_binding'
        if last_failure:remember(self.store,item,self.at,last_failure)
        return None

    def bind(self,item,url,image,expected):
        sha=fingerprint(image)
        for previous in self.store.rows('SELECT item_id,payload FROM source_photos WHERE item_id!=?',(item['id'],)):
            old=json.loads(previous['payload'])
            if ((old.get('image_url')==url or old['sha256']==sha) and not same_event_artwork(old,item)
                    and not own_photo(old,item)):
                raise ValueError('Photograph reused by another article')
        evidence={'version':EVENT_VERSION if item.get('kind')=='event' else VERSION,'source_id':item['source_id'],'source_url':item['url'],
                  'image_url':url,'title':item['title'],**identity_dates(item),
                  'checked_at':self.at.isoformat(),'subject':expected,'sha256':sha}
        return self.save(item,evidence,image)

    def save(self,item,evidence,image,*,shared=()):
        photo=key(item['id'],item['revision'],evidence)
        payload=json.dumps(evidence,ensure_ascii=False)
        validate_record(photo,item['id'],item['revision'],payload,image)
        frozen=self.frozen()
        for previous in self.store.rows('SELECT id,item_id,payload FROM source_photos WHERE item_id!=?',(item['id'],)):
            old=json.loads(previous['payload'])
            if ((old['sha256']==evidence['sha256'] or (evidence.get('media_id') and old.get('media_id')==evidence['media_id']))
                    and not same_event_artwork(old,item) and not own_photo(old,item)
                    # One picture never appears on two published cards.
                    and not (previous['item_id'] in shared and previous['id'] not in frozen)):
                raise ValueError('Photograph reused by another item')
        # The evidence row of an older card may already be evicted; its
        # reviewed fingerprint still marks the picture as that card's own.
        if self.retired_reuse(item,evidence['sha256']):
            raise ValueError('Photograph reused by another item')
        with self.store.db:
            # Unreferenced draft rows go first. Draft, in-flight and uncertain
            # pixels always stay; a published card's only after the window.
            used={key for p in self.store.posts() for key in p.get('source_photo_keys',{}).values()}
            for row in self.store.rows('SELECT id FROM source_photos'):
                if row['id'] not in used and row['id']!=photo:self.store.db.execute('DELETE FROM source_photos WHERE id=?',(row['id'],))
            def occupied():
                return self.store.db.execute('SELECT COALESCE(SUM(length(image)),0),COUNT(*) FROM source_photos WHERE id!=?',(photo,)).fetchone()
            size,count=occupied()
            retired=iter([key for key in self.retired() if key!=photo])
            while size+len(image)>MAX_CACHE_BYTES or count>=MAX_CACHED_IMAGES:
                old=next(retired,None)
                if old is None:break
                self.store.db.execute('DELETE FROM source_photos WHERE id=?',(old,))
                self.stats['evicted']+=1
                size,count=occupied()
            if size+len(image)>MAX_CACHE_BYTES or count>=MAX_CACHED_IMAGES:
                self.stats['deferred']+=1;return None
            if photo not in frozen:
                self.store.db.execute('INSERT OR REPLACE INTO source_photos VALUES(?,?,?,?,?)',
                                      (photo,item['id'],item['revision'],payload,image))
        row=self.store.rows('SELECT * FROM source_photos WHERE id=?',(photo,))[0]
        from .source_photo_retry import clear
        clear(self.store,item)
        self.stats['downloaded']+=1
        self.results[item['id']]=(photo,self.materialize(row))
        return self.results[item['id']]

    def for_post(self,post,items):
        assignments={}
        if post.get('source_photo_keys') and (post['status']!='prepared' or not self.enabled):
            for index,photo in post['source_photo_keys'].items():
                rows=self.store.rows('SELECT * FROM source_photos WHERE id=?',(photo,))
                if rows:assignments[int(index)]=self.materialize(rows[0])
            return assignments
        if not self.enabled or post['status']!='prepared' or not post.get('item_id'):return assignments
        bindings={}
        self.items=items
        item=items.get(post.get('item_id'))
        if item and item['revision']==post.get('revision') and (result:=self.image(item)):
            photo,path=result
            bindings['0']=photo;assignments[0]=path
        # Add the field only to photo-bearing drafts, preserving legacy hashes.
        if bindings or 'source_photo_keys' in post:post['source_photo_keys']=bindings
        return assignments
