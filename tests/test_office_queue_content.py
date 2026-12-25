"""The reviewed office queue: the seven posts the owner approved on 8 Dec 2026
("Hepsini onaylıyorum") stay exactly as approved; entries added later must be
valid and carry their own owner approval."""
import hashlib
import json
from datetime import datetime

import pytest
from PIL import Image

from news_engine import office_queue as oq
from news_engine.domain import TZ
from news_engine.security import assert_no_secrets, validate_public
from news_engine.store import Store

SLOT = datetime(2026, 12, 11, 12, 30, tzinfo=TZ)
REVIEWED = {'ofis-20': ('2026-12-11T12:30', 'carousel', 7), 'ofis-14': ('2026-12-12T12:30', 'carousel', 7),
            'ofis-15': ('2026-12-13T12:30', 'carousel', 7), 'ofis-16': ('2026-12-14T12:30', 'carousel', 7),
            'ofis-17': ('2026-12-15T12:30', 'single', 1), 'ofis-18': ('2026-12-16T12:30', 'single', 1),
            'ofis-19': ('2026-12-17T12:30', 'single', 1)}
# The owner's standing approval for the daily cinema stories (14 Dec 2026).
CINEMA_APPROVAL = {'by': 'Sahip', 'words': 'Onaya sunmadan paylaşabilirsin', 'date': '2026-12-14'}


def is_cinema(meta):
    """Any one sign is enough, so a changed title alone does not skip the approval check."""
    return (meta.get('title', '').startswith('Bugün sinemada') or 'Cinema Pink' in meta['credit']
            or any('beyazperde.com/' in s for s in meta['sources']))


def check_added(entry):
    """Rules for every entry outside the seven reviewed posts."""
    meta = entry['meta']
    assert entry['reason'] is None, (entry['id'], entry['reason'])
    approval = meta['approval']
    assert approval['by'] == 'Sahip' and approval['words'].strip() and approval['date'], entry['id']
    assert meta['ai_generated'] is False, entry['id']
    if oq.is_story(entry):
        for path in entry['slides']:
            with Image.open(path) as slide:
                assert slide.size == (1080, 1920), entry['id']
        if is_cinema(meta):
            assert approval == CINEMA_APPROVAL, entry['id']


def test_reviewed_queue_is_complete_valid_and_owner_approved():
    entries = [e for e in oq.load_queue() if e['id'] in REVIEWED]
    planned = {e['id']: (e['meta']['scheduled_local'], e['meta']['kind'], len(e['slides'])) for e in entries}
    assert planned == REVIEWED
    assert [e['id'] for e in entries] == ['ofis-20', 'ofis-14', 'ofis-15', 'ofis-16', 'ofis-17', 'ofis-18', 'ofis-19']
    for entry in entries:
        assert entry['reason'] is None, entry['id']
        assert entry['meta']['approval'] == {'by': 'Sahip', 'words': 'Hepsini onaylıyorum', 'date': '2026-12-08'}
        assert entry['meta']['ai_generated'] is False and entry['caption'].rstrip().split('\n')[-1].startswith('#isparta ')
        for path in entry['slides']:
            with Image.open(path) as slide:
                assert slide.size == (1080, 1350)


def test_added_entries_are_valid_and_owner_approved():
    for entry in oq.load_queue():
        if entry['id'] not in REVIEWED:
            check_added(entry)


def test_reviewed_queue_passes_the_public_panel_checks(tmp_path):
    store = Store(tmp_path / 'state.sqlite')
    try:
        snapshot = oq.export(store, tmp_path / 'dist', SLOT)
    finally:
        store.close()
    assert_no_secrets(snapshot)
    validate_public(tmp_path / 'dist')
    assert [e['status'] for e in snapshot['entries'] if e['id'] in REVIEWED] == ['planned'] * 7
    assert [e['id'] for e in snapshot['entries'] if e['status'] != 'planned'] == []
    assert all(':' in sha for e in snapshot['entries'] for sha in e['sha256'].values())


def cinema_story(root, **changes):
    folder = root / 'ofis-900001'
    folder.mkdir()
    Image.new('RGB', (1080, 1920), '#faf5f8').save(folder / '01.jpg', 'JPEG')
    meta = {'version': oq.VERSION, 'office_content_id': 900001, 'kind': 'story',
            'scheduled_local': '2026-12-25T11:00', 'timezone': 'Europe/Istanbul', 'slides': ['01.jpg'],
            'slide_sha256': {'01.jpg': hashlib.sha256((folder / '01.jpg').read_bytes()).hexdigest()},
            'credit': 'Kaynak: Beyazperde · Cinema Pink İyaşPark seansları',
            'sources': ['https://www.beyazperde.com/sinemalar/sinema-T0140/'],
            'approval': dict(CINEMA_APPROVAL), 'ai_generated': False, 'title': 'Bugün sinemada'}
    meta.update(changes)
    (folder / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')
    return oq.load_entry(folder)


def test_a_valid_cinema_story_is_accepted(tmp_path):
    check_added(cinema_story(tmp_path))


@pytest.mark.parametrize('changes', [
    {'ai_generated': True},
    {'approval': dict(CINEMA_APPROVAL, words='Onaylandı')},
    {'approval': dict(CINEMA_APPROVAL, words='Onaylandı'), 'title': 'Hafta sonu'},
    {'approval': dict(CINEMA_APPROVAL, date='2026-12-15')},
    {'approval': dict(CINEMA_APPROVAL, words=' ')},
    {'slide_sha256': {'01.jpg': '0' * 64}},
])
def test_a_broken_cinema_story_is_refused(tmp_path, changes):
    with pytest.raises(AssertionError):
        check_added(cinema_story(tmp_path, **changes))
