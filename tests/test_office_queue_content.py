"""The seven office posts the owner approved on 8 Dec 2026 ("Hepsini onaylıyorum"), and
the owner's 24 Dec 2026 post (ofis-25 went out as a bare photo, the owner deleted it
and asked for the usual news card; ofis-26 is that card, the first slot the daily limit allows)."""
from datetime import datetime

from PIL import Image

from news_engine import office_queue as oq
from news_engine.domain import TZ
from news_engine.security import assert_no_secrets, validate_public
from news_engine.store import Store

SLOT = datetime(2026, 12, 11, 12, 30, tzinfo=TZ)
FIRST_SEVEN = ['ofis-20', 'ofis-14', 'ofis-15', 'ofis-16', 'ofis-17', 'ofis-18', 'ofis-19']
OWNER_24_DEC = 'ofis-26'


def test_reviewed_queue_is_complete_valid_and_owner_approved():
    entries = oq.load_queue()
    planned = {e['id']: (e['meta']['scheduled_local'], e['meta']['kind'], len(e['slides'])) for e in entries}
    assert planned == {'ofis-20': ('2026-12-11T12:30', 'carousel', 7), 'ofis-14': ('2026-12-12T12:30', 'carousel', 7),
                       'ofis-15': ('2026-12-13T12:30', 'carousel', 7), 'ofis-16': ('2026-12-14T12:30', 'carousel', 7),
                       'ofis-17': ('2026-12-15T12:30', 'single', 1), 'ofis-18': ('2026-12-16T12:30', 'single', 1),
                       'ofis-19': ('2026-12-17T12:30', 'single', 1), OWNER_24_DEC: ('2026-12-25T09:00', 'single', 1)}
    assert [e['id'] for e in entries] == FIRST_SEVEN + [OWNER_24_DEC]
    for entry in entries:
        assert entry['reason'] is None, entry['id']
        assert entry['meta']['ai_generated'] is False and entry['caption'].rstrip().split('\n')[-1].startswith('#isparta ')
        if entry['id'] in FIRST_SEVEN:
            assert entry['meta']['approval'] == {'by': 'Sahip', 'words': 'Hepsini onaylıyorum', 'date': '2026-12-08'}
            sizes = {(1080, 1350)}
        else:
            assert entry['meta']['approval'] == {
                'by': 'Sahip', 'words': 'Sildim ben, her zaman nasıl paylaşıyorsan o şekilde kartlı paylaş',
                'date': '2026-12-24'}
            sizes = {(1080, 1350)}
        for path in entry['slides']:
            with Image.open(path) as slide:
                assert slide.size in sizes


def test_reviewed_queue_passes_the_public_panel_checks(tmp_path):
    store = Store(tmp_path / 'state.sqlite')
    try:
        snapshot = oq.export(store, tmp_path / 'dist', SLOT)
    finally:
        store.close()
    assert_no_secrets(snapshot)
    validate_public(tmp_path / 'dist')
    assert [e['status'] for e in snapshot['entries']] == ['planned'] * 8
    assert all(':' in sha for e in snapshot['entries'] for sha in e['sha256'].values())
