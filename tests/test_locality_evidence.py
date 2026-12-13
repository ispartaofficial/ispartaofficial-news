"""13 Dec 2026: a press story proven local by its full text stays local.

"Kafeler Caddesinde Soğuk Sessizlik", "Kokina..." and "Çiftçi Kazanacak..."
passed every check at ingest, but only a 600-character excerpt is stored and
it did not repeat the place name. The panel export re-checked that excerpt,
found `not_local` and left the cards off data.json, without a visual review
(32 press items since November, none published).
"""
from contextlib import closing
from datetime import timedelta
import json

import pytest

from test_pending_news import AT, Site, pipeline, statuses, turn
from news_engine.editor import locality_proof, locally_proven, verify
from news_engine.pipeline import _export
from news_engine.security import PUBLIC_ITEM_FIELDS, validate_state
from news_engine.store import Store

TITLE = 'Kafeler caddesinde soğuk sessizlik'
LEAD = ('Özellikle gençlerin vakit geçirmeyi tercih ettiği, şehrin önemli sosyalleşme noktalarından biri olan '
        'kafeler caddesinde soğuk havaların getirdiği sessizlik sürüyor. Esnaf, akşam saatlerinde '
        'müşteri sayısının belirgin biçimde azaldığını ve masaların çoğunun boş kaldığını anlattı. '
        'Kış aylarında kapalı alanlara yönelen vatandaşlar, sıcak içecek siparişlerini daha çok paket '
        'olarak tercih ediyor. Caddede yürüyüş yapanların sayısı da önceki haftalara göre düştü. Esnaf, '
        'havaların ısınmasıyla birlikte hareketliliğin yeniden artmasını beklediklerini söyledi. '
        'Bazı işletmeler bu dönemde çalışma saatlerini kısalttı, bazıları ise iç mekânlarını yeniden '
        'düzenleyerek daha fazla oturma alanı açtı. Hafta sonları öğle saatlerinde ise caddede kısmi bir '
        'hareketlilik gözleniyor. ')
LOCAL = 'Isparta Belediyesi de caddede aydınlatma ve kaldırım düzenlemesinin süreceğini açıkladı.'


def article(body):
    return f'''<meta name="datePublished" content="2026-10-21T15:00:00+03:00">
    <h1 itemprop="headline">{TITLE}</h1><div class="article-text"><p>{body}</p></div>'''


def story(store):
    return next(i for i in store.items() if i['title'].casefold().startswith('kafeler'))


def run_once(tmp_path, store, body=LEAD + LOCAL, at=AT):
    path, sources = pipeline(tmp_path)
    site = Site()
    site.pages['https://www.bomba32.com/kafeler-caddesi'] = article(body)
    site.listing('kafeler-caddesi')
    turn(store, path, sources, site, at)
    return sources


def test_full_text_locality_survives_the_short_stored_excerpt(tmp_path):
    with closing(Store(tmp_path / 'state.sqlite')) as store:
        sources = run_once(tmp_path, store)
        item = story(store)
        assert 'Isparta' not in item['title'] + item['description']  # the excerpt alone
        assert item['local_evidence'] == locality_proof(item) and locally_proven(item)
        source = next(s for s in sources if s['id'] == 'bomba32')
        stored = {k: v for k, v in item.items() if k in PUBLIC_ITEM_FIELDS | {'identity', 'local_evidence'}}
        assert verify(stored, source, AT) is None
        assert statuses(store) == {'prepared'}
        # The panel export keeps the card, so it gets a visual review and assets.
        assets = _export(store, tmp_path / 'public', sources, AT)
        card = next(p for p in store.posts() if p['item_id'] == item['id'] and not p.get('publish_format'))
        assert assets.get(card['id'], {}).get('feed')
        panel = json.loads((tmp_path / 'public/data.json').read_text(encoding='utf-8'))
        assert card['id'] in {p['id'] for p in panel['posts']}
        assert all('local_evidence' not in row for row in panel.get('news', []))
        store.db.commit()
        validate_state(tmp_path / 'state.sqlite')


def test_an_article_without_local_evidence_is_still_held(tmp_path):
    with closing(Store(tmp_path / 'state.sqlite')) as store:
        run_once(tmp_path, store, body=LEAD)
        assert not [i for i in store.items() if i['title'].casefold().startswith('kafeler')]
        assert statuses(store) == set()


def test_changed_stored_text_loses_the_proof(tmp_path):
    with closing(Store(tmp_path / 'state.sqlite')) as store:
        sources = run_once(tmp_path, store)
        item = story(store)
        source = next(s for s in sources if s['id'] == 'bomba32')
        for change in ({'description': item['description'] + ' Ek cümle.'}, {'title': 'Başka bir başlık'},
                       {'url': 'https://www.bomba32.com/baska'}, {'local_evidence': 'a' * 64}):
            edited = {k: v for k, v in {**item, **change}.items() if k in PUBLIC_ITEM_FIELDS | {'identity', 'local_evidence'}}
            assert verify(edited, source, AT) in ('not_local', 'unverified_origin')
            assert not locally_proven(edited)


def test_rereading_the_same_story_neither_revises_nor_supersedes_it(tmp_path):
    with closing(Store(tmp_path / 'state.sqlite')) as store:
        run_once(tmp_path, store)
        before = story(store)
        run_once(tmp_path, store, at=AT + timedelta(minutes=30))
        after = story(store)
        assert after['revision'] == before['revision'] == 1 and after['local_evidence'] == before['local_evidence']
        assert statuses(store) == {'prepared'}


def test_proof_is_only_kept_where_the_excerpt_needs_it(tmp_path):
    with closing(Store(tmp_path / 'state.sqlite')) as store:
        run_once(tmp_path, store, body=LOCAL + ' ' + LEAD)
        assert 'local_evidence' not in story(store)


def test_state_check_refuses_a_malformed_proof(tmp_path):
    path = tmp_path / 'state.sqlite'
    with closing(Store(path)) as store:
        run_once(tmp_path, store)
        item = story(store)
        payload = json.loads(store.rows('SELECT payload FROM items WHERE id=?', (item['id'],))[0]['payload'])
        payload['local_evidence'] = 'yes'
        with store.db:
            store.db.execute('UPDATE items SET payload=? WHERE id=?', (json.dumps(payload, ensure_ascii=False), item['id']))
    with pytest.raises(ValueError, match='locality evidence'):
        validate_state(path)
