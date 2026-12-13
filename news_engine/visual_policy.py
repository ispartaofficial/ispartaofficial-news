"""A relevant picture is preferred; a source or category alone is not proof."""
from datetime import timedelta

VERSION = 'relevant-visual-first-v3'
# Last resort, 13 Dec 2026: a news story whose source shows no usable picture
# was left waiting for one until it expired (about ten due checks a day on
# 11-12 Dec). After TEXT_CARD_WAIT it may go out as the existing branded
# typographic card: no photograph, no generated scene, no stock picture.
TEXT_CARD = 'news-text-card-v1'
# Three hours give the article's own picture six half-hourly research runs and
# at least two retries of each one-hour photo cooldown (`source_photo_retry`),
# plus the same-story photo search of other sources. A current story stays
# current for eight hours (`IMMEDIATE_FIRST_SEEN`) and expires after 48, so it
# still goes out the same day instead of expiring unseen.
TEXT_CARD_WAIT = timedelta(hours=3)


def text_card_due(post, item, at):
    """Whether this prepared news card may now fall back to its text-only cover."""
    from .domain import parse_date
    from .publication_policy import story_only
    if (post.get('kind') != 'news' or post.get('publish_format') or post.get('status', 'prepared') != 'prepared'
            or not item or item.get('kind') != 'news' or item.get('id') != post.get('item_id') or story_only(post)):
        return False
    created = parse_date(post.get('created_at'))
    return bool(created and at - created >= TEXT_CARD_WAIT)


def text_card(post):
    """A research-reviewed text cover: marked, no bound picture, no reviewed pixels."""
    proof = post.get('visual_review') or {}
    return (post.get('visual_fallback') == TEXT_CARD and post.get('kind') == 'news'
            and not post.get('source_photo_keys', {}).get('0') and not post.get('illustration_keys', {}).get('0')
            and isinstance(proof.get('images'), dict) and not proof['images'])


def summary(store):
    from .visual_gate import valid_review
    counts = {'source_photo':0, 'topic_visual':0, 'information_card':0, 'text_card':0}
    for post in store.posts():
        if post['status']!='prepared' or post.get('publish_format'):
            continue
        images = post.get('visual_review',{}).get('images',{}) if valid_review(post) else {}
        # Count the visible cover, not a photograph on a later calendar slide.
        kind = ('source_photo' if '0' in images and post.get('source_photo_keys',{}).get('0') else
                'topic_visual' if '0' in images and post.get('illustration_keys',{}).get('0') else
                'text_card' if valid_review(post) and text_card(post) else
                'information_card')
        counts[kind] += 1
    return {'version':VERSION, 'preference':['verified_source_image','reviewed_topic_scene','wait_for_valid_image',
                                             'news_text_card_after_wait'],
            'pending_covers':counts, 'unrelated_filler_allowed':False,
            'content_image_required':False, 'information_card_publishable':False,
            'text_card_publishable':'news_only_after_wait', 'text_card_wait_hours':int(TEXT_CARD_WAIT.total_seconds()//3600),
            'scope':'Source image first, supported generic scene second; a news story still without one after '
                    'the wait goes out as a branded text card, never as a photograph or generated scene'}


def retired_scene(post, items):
    """A prepared cover still bound to a free-form article scene, now disabled.

    Only an unclassified news story (no reviewed subject) could receive such a
    scene, so its illustration binding proves it. The next research render
    drops the binding; until then the card must not go out with that picture.
    """
    from .illustrations import ARTICLE_SCENES_ENABLED
    if ARTICLE_SCENES_ENABLED or post.get('status') in ('published', 'publishing', 'uncertain'):
        return False
    item = (items or {}).get(post.get('item_id'))
    if not item or not post.get('illustration_keys', {}).get('0'):
        return False
    from .visual_subject import subject
    from .visual_topics import unclassified_news
    return subject(item) is None and unclassified_news(item)


def image_reason(post, items=None):
    if post.get('status') in ('published', 'publishing', 'uncertain'):
        return None
    if items is not None and retired_scene(post, items):
        return 'article_scene_retired'
    proof = post.get('visual_review', {})
    bound = post.get('source_photo_keys', {}).get('0') or post.get('illustration_keys', {}).get('0')
    if not bound or not proof.get('images', {}).get('0'):
        # The research run that set the marker reviewed this exact text card.
        return None if text_card(post) else 'awaiting_content_visual'
    return None
