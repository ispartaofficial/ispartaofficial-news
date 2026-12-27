from datetime import datetime, timedelta
from io import BytesIO
import hashlib
import json
from pathlib import Path

from PIL import Image
import pytest
import requests

from news_engine import weather as w
from news_engine.domain import TZ
from news_engine.store import Store
from news_engine.weather_copy import display_condition
from news_engine.weather_data import SOURCE, SITE, asset_id, fresh, validate_forecast, validate_record

AT = datetime(2026, 10, 24, 8, 0, tzinfo=TZ)
HTML = (Path(__file__).parent/'fixtures/mgm-isparta-20261024.html').read_text(encoding='utf-8')


def forecast():
    return w.parse_forecast(HTML, AT-timedelta(minutes=30))


class Response:
    def __init__(self, data=None, content=b'', content_type='application/json'):
        self.status_code = 200
        self.data, self.content = data, content
        self.headers = {'Content-Type': content_type}

    def json(self):
        return self.data


class API:
    account = w.ACCOUNT
    auth_mode = 'instagram_login'
    base = 'https://graph.instagram.com/v26.0'

    def __init__(self, value=None, *, wrong_hash=False, wrong_image=False):
        self.value = value or forecast()
        data = BytesIO()
        Image.new('RGB', (100, 100) if wrong_image else (1080, 1920), 'white').save(data, format='JPEG')
        raw = data.getvalue()
        self.path = f'media/{asset_id(self.value)}/story-1.jpg'
        self.manifest = dict(demo=False, brand={'version': 'isparta-rose-v1'}, weather_story={
            'forecast': self.value, 'status': 'prepared', 'display_condition': display_condition(self.value),
            'asset': self.path, 'asset_id': asset_id(self.value),
            'sha256': {self.path: '0'*64 if wrong_hash else hashlib.sha256(raw).hexdigest()}})
        self.responses = {SITE+'/data.json': Response(self.manifest),
                          SITE+'/'+self.path: Response(content=raw, content_type='image/jpeg')}
        self.session = self
        self.reads, self.mutations = [], []
        self.fail = False

    def get(self, url, **kwargs):
        assert kwargs['allow_redirects'] is False
        self.reads.append(url)
        return self.responses[url]

    def enabled(self):
        return True

    def call(self, path, method=None, **kwargs):
        if path == 'me':
            assert method == 'GET'
            return {'user_id': self.account, 'username': 'ispartaofficial', 'account_type': 'BUSINESS'}
        self.mutations.append(('publish', path, kwargs))
        return {'id': '222'}

    def container(self, urls, caption, story):
        self.mutations.append(('container', urls, caption, story))
        if self.fail:
            raise requests.Timeout()
        return '111'

    def wait(self, container):
        assert container == '111'


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    monkeypatch.setattr(w, '_profile_enabled', lambda: True)
    store = Store(tmp_path/'state.sqlite')
    value = forecast()
    with store.db:
        store.db.execute('INSERT INTO weather_stories(day,forecast,status,checked_at,last_result) VALUES(?,?,?,?,?)',
                         (value['date'], json.dumps(value), 'prepared', value['fetched_at'], 'prepared'))
    yield store
    store.close()


def test_real_official_antalya_fixture_isparta_not_guessed_region_or_temperature():
    value = forecast()
    assert SOURCE.endswith('?b=2')
    assert value['place'] == 'Isparta' and value['high'] == 24 and value['low'] is None
    assert value['condition'] == 'Parçalı az bulutlu'
    assert value['period_start'] == '2026-10-24T06:00:00+03:00'


def test_ambiguous_or_missing_district_refused():
    for html in (HTML.replace('Isparta', 'Antalya'), HTML.replace('</table>', '<tr><td>Isparta</td><td>Açık</td><td>3</td><td>20</td></tr></table>')):
        with pytest.raises(w.ForecastError, match='district'):
            w.parse_forecast(html, AT)


@pytest.mark.parametrize('html', [HTML.replace('Başlangıç', 'Başlama'), HTML.replace('Bitiş', 'Sona erme')])
def test_explicit_bulletin_period_required(html):
    with pytest.raises(w.ForecastError, match='period'):
        w.parse_forecast(html, AT)


def test_future_day_does_not_reuse_today_bulletin():
    with pytest.raises(ValueError, match='cover'):
        w.parse_forecast(HTML, AT+timedelta(days=1))


@pytest.mark.parametrize('changes', [dict(place='Seferihisar'), dict(source_url=SOURCE.replace('b=2', 'b=7')),
                                     dict(low=25, high=24), dict(low=None, high=None), dict(high=True),
                                     dict(brand_version='snail-s-v1'), dict(display_version='old')])
def test_forecast_contract_rejects_foreign_or_invalid_values(changes):
    with pytest.raises(ValueError):
        validate_forecast(dict(forecast(), **changes))


def test_freshness_is_the_same_day_and_mgms_own_period():
    value = forecast()
    assert fresh(value, AT)
    # 27 Dec 2026: the age of our last read no longer matters.
    assert fresh(value, AT+timedelta(minutes=61))
    ended = dict(value, period_start='2026-10-23T18:00:00+03:00', period_end='2026-10-24T08:30:00+03:00')
    assert fresh(ended, AT) and not fresh(ended, AT+timedelta(minutes=30))
    assert not fresh(value, AT+timedelta(days=1))
    changed_check = dict(value, fetched_at=(AT-timedelta(minutes=10)).isoformat())
    assert asset_id(value) == asset_id(changed_check)


def refresh(store, monkeypatch, at, *, html=HTML, error=None):
    calls = []
    class Fetcher:
        def get(self, url):
            assert url == SOURCE
            calls.append(url)
            if error:
                raise error
            return html, url
    monkeypatch.setattr(w, 'now', lambda: at)
    w.refresh_weather(store, at, Fetcher())
    return len(calls)


@pytest.mark.parametrize('error', [requests.Timeout(), requests.ConnectionError(), requests.HTTPError(), requests.RequestException()])
def test_an_unanswered_check_keeps_a_valid_forecast_and_it_is_published(prepared, monkeypatch, error):
    before = prepared.rows('SELECT * FROM weather_stories')[0]
    at = AT+timedelta(minutes=5)
    assert refresh(prepared, monkeypatch, at, error=error) == 1
    row = prepared.rows('SELECT * FROM weather_stories')[0]
    assert row == dict(before, last_result=w.weather_error_code(error))
    validate_record(row)
    api = API()
    assert w.publish_weather(prepared, at, SITE, api, lambda: None)['status'] == 'published'
    assert w.publish_weather(prepared, at+timedelta(minutes=12), SITE, api, lambda: None)['status'] == 'already_published'


@pytest.mark.parametrize('change,code', [
    (dict(error=requests.exceptions.SSLError()), 'source_tls_failed'),
    (dict(error=ValueError('robots.txt disallows this path')), 'source_robots_denied'),
    (dict(html=HTML.replace('Isparta', 'Antalya')), 'forecast_district_missing')])
def test_a_refusal_or_changed_bulletin_still_blocks(prepared, monkeypatch, change, code):
    at = AT+timedelta(minutes=5)
    refresh(prepared, monkeypatch, at, **change)
    row = prepared.rows('SELECT * FROM weather_stories')[0]
    assert (row['status'], row['last_result']) == ('blocked', code)
    refresh(prepared, monkeypatch, at+timedelta(minutes=16), error=requests.Timeout())
    row = prepared.rows('SELECT * FROM weather_stories')[0]
    assert row['status'] == 'blocked'
    assert w.publish_weather(prepared, at+timedelta(minutes=17), SITE, API(), lambda: None)['status'] == 'source_timeout'


def test_a_morning_without_any_forecast_stays_blocked(tmp_path, monkeypatch):
    store = Store(tmp_path/'state.sqlite')
    try:
        assert refresh(store, monkeypatch, AT-timedelta(hours=5), error=requests.Timeout()) == 1
        assert store.rows('SELECT * FROM weather_stories') == []  # A night miss is not the morning's result.
        refresh(store, monkeypatch, AT, error=requests.Timeout())
        row = store.rows('SELECT * FROM weather_stories')[0]
        assert (row['status'], row['forecast'], row['last_result']) == ('blocked', None, 'source_timeout')
        validate_record(row)
    finally:
        store.close()


def test_early_reads_stop_after_one_answer_until_six(tmp_path, monkeypatch):
    # The evening bulletin (18:00-18:00) read after midnight covers this morning.
    html = HTML.replace('24.10.2026-06:00', '23.10.2026-18:00').replace('25.10.2026-06:00', '24.10.2026-18:00')
    store = Store(tmp_path/'state.sqlite')
    try:
        assert refresh(store, monkeypatch, AT.replace(hour=0, minute=10), html=html) == 1
        validate_record(store.rows('SELECT * FROM weather_stories')[0])
        assert refresh(store, monkeypatch, AT.replace(hour=1), html=html) == 0
        assert refresh(store, monkeypatch, AT.replace(hour=6, minute=20)) == 1
        value = json.loads(store.rows('SELECT forecast FROM weather_stories')[0]['forecast'])
        assert value['period_start'] == '2026-10-24T06:00:00+03:00'
        assert refresh(store, monkeypatch, AT.replace(hour=9)) == 0
    finally:
        store.close()


def test_the_default_reader_tries_a_timeout_once_more_and_never_loops(monkeypatch):
    from news_engine import collect
    calls = []
    def timeout(self, url):
        calls.append(url)
        raise requests.Timeout()
    monkeypatch.setattr(collect.Fetcher, '_get', timeout)
    monkeypatch.setattr(collect.time, 'sleep', lambda seconds: None)
    with pytest.raises(requests.Timeout):
        w.fetch_forecast(AT)
    assert calls == [SOURCE, SOURCE]


@pytest.mark.parametrize('at', [AT-timedelta(minutes=1), AT+timedelta(hours=1)])
def test_no_weather_post_outside_morning_hour(prepared, at):
    api = API()
    assert w.publish_weather(prepared, at, SITE, api, lambda: None) == {'status': 'outside_window'}
    assert not api.reads and not api.mutations


def test_checkpoint_is_required_before_any_meta_mutation(prepared):
    api = API()
    assert w.publish_weather(prepared, AT, SITE, api)['status'] == 'disabled'
    assert not api.reads and not api.mutations


@pytest.mark.parametrize('flag', ['wrong_hash', 'wrong_image'])
def test_actual_jpeg_hash_and_geometry_gate_publication(prepared, flag):
    api = API(**{flag: True})
    assert w.publish_weather(prepared, AT, SITE, api, lambda: None)['status'] == 'media_not_deployed'
    assert not api.mutations
    assert prepared.rows('SELECT status FROM weather_stories')[0]['status'] == 'prepared'


def test_manifest_must_match_the_exact_forecast_and_version(prepared):
    api = API()
    api.manifest['weather_story']['forecast'] = dict(api.value, high=25)
    assert w.publish_weather(prepared, AT, SITE, api, lambda: None)['status'] == 'media_not_deployed'
    assert not api.mutations


def test_foreign_account_stops_before_meta_mutations(prepared):
    api = API()
    api.account = '999'
    assert w.publish_weather(prepared, AT, SITE, api, lambda: None)['status'] == 'account_mismatch'
    assert not api.mutations


def test_one_daily_claim_is_durable_and_restarts_cannot_republish(prepared):
    api = API()
    statuses = []
    def checkpoint():
        row = prepared.rows('SELECT * FROM weather_stories')[0]
        validate_record(row)
        statuses.append((row['status'], row['container_id'], row['media_id'], len(api.mutations)))
    assert w.publish_weather(prepared, AT, SITE, api, checkpoint) == {'status': 'published'}
    assert statuses[0] == ('publishing', None, None, 0)
    assert statuses[-1][:3] == ('published', '111', '222')
    frozen = prepared.rows('SELECT * FROM weather_stories')
    mutations = list(api.mutations)
    assert w.publish_weather(prepared, AT+timedelta(minutes=10), SITE, api, checkpoint)['status'] == 'already_published'
    w.refresh_weather(prepared, AT+timedelta(minutes=10))
    assert prepared.rows('SELECT * FROM weather_stories') == frozen
    assert api.mutations == mutations
    assert prepared.rows('SELECT * FROM posts') == []
    assert prepared.rows('SELECT * FROM pharmacy_stories') == []


def test_uncertain_delivery_consumes_the_claim_without_retry(prepared):
    api = API()
    api.fail = True
    assert w.publish_weather(prepared, AT, SITE, api, lambda: None)['status'] == 'uncertain'
    mutations = list(api.mutations)
    assert w.publish_weather(prepared, AT+timedelta(minutes=5), SITE, api, lambda: None)['status'] == 'awaiting_resolution'
    assert api.mutations == mutations
    validate_record(prepared.rows('SELECT * FROM weather_stories')[0])


def test_failed_remote_checkpoint_never_calls_meta(prepared):
    api = API()
    def fail():
        raise RuntimeError('Remote state unavailable')
    with pytest.raises(RuntimeError, match='Remote state'):
        w.publish_weather(prepared, AT, SITE, api, fail)
    assert not api.mutations
    assert prepared.rows('SELECT status FROM weather_stories')[0]['status'] == 'publishing'


def test_early_ready_job_waits_boundedly_then_rechecks(prepared):
    api = API()
    clock = [AT-timedelta(minutes=25)]
    slept = []
    def sleep(seconds):
        slept.append(seconds)
        clock[0] += timedelta(seconds=seconds)
    assert w.run_weather(prepared, SITE, api, lambda: None, wait_for_target=True,
                         clock=lambda: clock[0], sleeper=sleep)['status'] == 'published'
    assert sum(slept) == 1500 and max(slept) <= 30
    assert api.reads.count(SITE+'/data.json') == 2


def test_export_preserves_frozen_previous_day_media(prepared, tmp_path):
    api = API()
    assert w.publish_weather(prepared, AT, SITE, api, lambda: None)['status'] == 'published'
    from news_engine.weather import export_weather
    output = tmp_path/'public'
    assert export_weather(prepared, output, AT+timedelta(days=1)) is None
    assert (output/api.path).is_file()
    with Image.open(output/api.path) as image:
        assert image.size == (1080, 1920) and image.format == 'JPEG'


def test_record_requires_identifiers_and_a_real_morning_claim(prepared):
    row = prepared.rows('SELECT * FROM weather_stories')[0]
    for changes in (dict(status='published'), dict(status='publishing', published_at=(AT+timedelta(hours=2)).isoformat()),
                    dict(container_id='not-meta-id')):
        with pytest.raises(ValueError):
            validate_record(dict(row, **changes))


def test_long_complete_condition_blocks_weather_without_aborting_other_exports(prepared, tmp_path, monkeypatch):
    # Legal source copy may still exceed the actual card's readable line budget.
    value = dict(forecast(), condition=('Kıyılarda yer yer kuvvetli sağanak yağmurlu ' * 5).strip())
    validate_forecast(value)
    with prepared.db:
        prepared.db.execute('UPDATE weather_stories SET forecast=?', (json.dumps(value),))
    before_posts = prepared.rows('SELECT * FROM posts')
    result = w.export_weather(prepared, tmp_path/'public', AT)
    assert result['status'] == 'blocked' and result['last_result'] == 'forecast_text_unreadable'
    assert 'asset' not in result
    assert prepared.rows('SELECT * FROM posts') == before_posts
    assert w.export_weather(prepared, tmp_path/'public', AT)['status'] == 'blocked'
    validate_record(prepared.rows('SELECT * FROM weather_stories')[0])


# Real MGM winter copy, 10 Dec 2026: Isparta (129 chars) and Elmalı/Korkuteli (141 chars),
# plus realistic ~150-165 character bulletins of the same shape.
LONG_WINTER_CONDITIONS = [
    'Parçalı çok bulutlu, gece saatlerinden itibaren yağmur ve sağanak yağışlı, yüksekleri karla karışık yağmurlu, yer yer kar yağışlı',
    'Parçalı az bulutlu, gece saatlerinden itibaren çok bulutlu, yağmur ve sağanak yağışlı, yüksekleri karla karışık yağmurlu, yer yer kar yağışlı',
    'Parçalı ve çok bulutlu, öğle saatlerinden itibaren yağmur ve sağanak yağışlı, yüksek kesimleri karla karışık yağmurlu ve kar yağışlı, yer yer gök gürültülü',
    'Parçalı ve çok bulutlu, sabah saatlerinde yer yer pus ve sis, öğle saatlerinden itibaren yağmur ve sağanak yağışlı, yüksekleri karla karışık yağmurlu ve kar yağışlı',
]


@pytest.mark.parametrize('condition', LONG_WINTER_CONDITIONS)
def test_long_winter_mgm_condition_renders_word_for_word(condition, tmp_path):
    from news_engine import weather_render
    value = dict(forecast(), condition=condition)
    validate_forecast(value)
    size, lines = weather_render.condition_layout(value)
    # Nothing shortened, summarised or dropped; no ellipsis; readable floor kept.
    assert ' '.join(lines) == display_condition(value) == condition
    assert not any(line.endswith(('...', '…')) for line in lines)
    assert len(lines) <= 4 and size >= 32
    path = weather_render.render_weather(value, tmp_path)
    with Image.open(tmp_path/path) as image:
        assert image.size == (1080, 1920) and image.format == 'JPEG'


def test_todays_isparta_condition_is_prepared_not_blocked(prepared, monkeypatch, tmp_path):
    value = dict(forecast(), condition=LONG_WINTER_CONDITIONS[0])
    at = AT+timedelta(minutes=5)
    monkeypatch.setattr(w, 'now', lambda: at)
    monkeypatch.setattr(w, 'fetch_forecast', lambda *args: value)
    w.refresh_weather(prepared, at)
    row = prepared.rows('SELECT * FROM weather_stories')[0]
    assert row['status'] == 'prepared' and row['last_result'] == 'prepared'
    validate_record(row)
    result = w.export_weather(prepared, tmp_path/'public', at)
    assert result['status'] == 'prepared' and result['display_condition'] == LONG_WINTER_CONDITIONS[0]
    assert (tmp_path/'public'/result['asset']).is_file()


def test_four_line_blocks_end_where_the_tallest_original_block_ended():
    from news_engine import weather_render as r
    original_end = r.CONDITION_TOP + r.ORIGINAL_BLOCK
    for size, max_lines in r.CONDITION_STEPS:
        lines = ['x'] * max_lines
        lift = r.condition_lift(size, lines)
        assert 0 <= lift <= r.MAX_LIFT
        # Temperatures never slide down onto the scene; the icon keeps its distance.
        assert r.CONDITION_TOP - lift + max_lines * (size + r.CONDITION_GAP) <= original_end
        if max_lines == 3:
            assert lift == 0  # Original layouts are untouched.
    assert min(size for size, _ in r.CONDITION_STEPS) == 32


def test_short_conditions_keep_the_original_three_line_layout():
    from news_engine.weather_render import condition_layout
    assert condition_layout(forecast()) == (44, ['Parçalı az bulutlu'])


@pytest.mark.parametrize('condition', [('Kıyılarda yer yer kuvvetli sağanak yağmurlu ' * 5).strip(),
                                       ('Yer yer kuvvetli sağanak ve gök gürültülü sağanak yağışlı, ' * 4).strip(' ,')])
def test_condition_beyond_four_readable_lines_is_still_refused(condition):
    from news_engine.weather_render import condition_layout
    value = dict(forecast(), condition=condition)
    validate_forecast(value)
    with pytest.raises(ValueError, match='readable'):
        condition_layout(value)


def test_unreadable_new_source_never_becomes_prepared(prepared, monkeypatch, tmp_path):
    value = dict(forecast(), condition=('Kıyılarda yer yer kuvvetli sağanak yağmurlu ' * 5).strip())
    at = AT+timedelta(minutes=5)
    monkeypatch.setattr(w, 'now', lambda: at)
    monkeypatch.setattr(w, 'fetch_forecast', lambda *args: value)
    w.refresh_weather(prepared, at)
    row = prepared.rows('SELECT * FROM weather_stories')[0]
    assert row['status'] == 'blocked' and row['last_result'] == 'forecast_text_unreadable'
    assert 'asset' not in w.export_weather(prepared, tmp_path/'public', at)


def test_frozen_claim_is_not_rewritten_to_repair_rendering(prepared, monkeypatch, tmp_path):
    api = API()
    assert w.publish_weather(prepared, AT, SITE, api, lambda: None)['status'] == 'published'
    frozen = prepared.rows('SELECT * FROM weather_stories')
    from news_engine import weather_render
    def cannot_render(*args, **kwargs):
        raise ValueError('No readable layout')
    monkeypatch.setattr(weather_render, 'render_weather', cannot_render)
    with pytest.raises(ValueError, match='readable'):
        w.export_weather(prepared, tmp_path/'public', AT)
    assert prepared.rows('SELECT * FROM weather_stories') == frozen


# 14 Dec 2026: the 08:00 container call failed; the claim stayed `uncertain`
# and no later run of the hour sent or resolved the story.
UTC_CLAIM = '2026-10-24T05:00:20+0000'  # 08:00:20 TR, inside the claim's own job


class ResolvingAPI(API):
    """Records every GET separately; any other call or container is a mutation."""

    def __init__(self, *args, state='FINISHED', stories=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.state, self.stories, self.gets = state, list(stories), []
        self.publish_fail = self.stories_fail = False

    def call(self, path, method=None, **kwargs):
        if method == 'GET' and path != 'me':
            self.gets.append(path)
            if path.endswith('/stories'):
                assert kwargs['fields'] == 'id,timestamp'
                if self.stories_fail:
                    raise RuntimeError('Meta API request failed (HTTP 500)')
                return {'data': list(self.stories)}
            assert kwargs == {'fields': 'status_code'}
            return {'status_code': self.state}
        if path.endswith('/media_publish') and self.publish_fail:
            self.mutations.append(('publish', path, kwargs))
            raise requests.Timeout()
        return super().call(path, method, **kwargs)


def uncertain_at_eight(store, api, *, after_container=False):
    if after_container:
        api.publish_fail = True
    else:
        api.fail = True
    assert w.publish_weather(store, AT, SITE, api, lambda: None)['status'] == 'uncertain'
    api.fail = api.publish_fail = False
    api.manifest['weather_story']['status'] = 'uncertain'  # The next deploy shows the open claim.
    api.mutations.clear()
    row = store.rows('SELECT * FROM weather_stories')[0]
    assert row['status'] == 'uncertain' and row['last_result'] == 'uncertain'
    return row


def test_unsent_claim_is_proven_by_get_and_sent_once_in_the_same_hour(prepared):
    api = ResolvingAPI()
    assert uncertain_at_eight(prepared, api)['container_id'] is None
    saved = []
    def checkpoint():
        row = prepared.rows('SELECT * FROM weather_stories')[0]
        validate_record(row)
        saved.append((row['status'], row['last_result'], len(api.gets), len(api.mutations)))
    at = AT+timedelta(minutes=17)
    result = w.publish_weather(prepared, at, SITE, api, checkpoint)
    assert result == {'status': 'published', 'resolution': 'retried'}
    # Story list read before the retry claim; the claim saved before any mutation.
    assert api.gets == [w.ACCOUNT+'/stories']
    assert saved[0] == ('publishing', 'retry_publishing', 1, 0)
    assert [m[0] for m in api.mutations] == ['container', 'publish']
    row = prepared.rows('SELECT * FROM weather_stories')[0]
    assert (row['status'], row['media_id'], row['last_result']) == ('published', '222', 'published')
    assert row['published_at'] == at.isoformat()
    assert w.publish_weather(prepared, at+timedelta(minutes=15), SITE, api, checkpoint)['status'] == 'already_published'
    assert len(api.mutations) == 2


def test_a_failed_retry_is_never_sent_a_third_time(prepared):
    api = ResolvingAPI()
    uncertain_at_eight(prepared, api)
    api.fail = True
    result = w.publish_weather(prepared, AT+timedelta(minutes=17), SITE, api, lambda: None)
    assert result['status'] == 'uncertain' and result['resolution'] == 'retried'
    assert prepared.rows('SELECT last_result FROM weather_stories')[0]['last_result'] == 'retry_uncertain'
    api.fail = False
    api.mutations.clear()
    assert w.publish_weather(prepared, AT+timedelta(minutes=32), SITE, api, lambda: None) == {
        'status': 'not_published', 'resolution': 'retry_spent'}
    assert w.publish_weather(prepared, AT+timedelta(minutes=47), SITE, api, lambda: None)['status'] == 'awaiting_resolution'
    assert api.mutations == []
    row = prepared.rows('SELECT * FROM weather_stories')[0]
    assert (row['status'], row['last_result']) == ('uncertain', 'not_published')
    validate_record(row)


@pytest.mark.parametrize('story', [{'id': '333', 'timestamp': UTC_CLAIM}, {'id': '333'},
                                   {'id': '333', 'timestamp': 'yesterday'}])
def test_an_unrecorded_story_from_the_claim_window_keeps_it_open(prepared, story):
    api = ResolvingAPI(stories=[story])
    uncertain_at_eight(prepared, api)
    result = w.publish_weather(prepared, AT+timedelta(minutes=17), SITE, api, lambda: None)
    assert result == {'status': 'awaiting_resolution', 'resolution': 'unknown_story_present'}
    assert api.mutations == []
    assert prepared.rows('SELECT status FROM weather_stories')[0]['status'] == 'uncertain'


def test_recorded_or_older_stories_do_not_hold_the_retry(prepared):
    api = ResolvingAPI(stories=[{'id': '444', 'timestamp': UTC_CLAIM},
                                {'id': '555', 'timestamp': '2026-10-23T18:00:00+0000'}])
    uncertain_at_eight(prepared, api)
    with prepared.db:
        prepared.db.execute("INSERT INTO posts(id,item_id,revision,kind,due_at,status,payload,container_id,media_id) "
                            "VALUES('a'||hex(randomblob(4)),NULL,1,'news',?,'published','{}','1','444')", (AT.isoformat(),))
    result = w.publish_weather(prepared, AT+timedelta(minutes=17), SITE, api, lambda: None)
    assert result['status'] == 'published'


def test_a_published_container_is_recorded_with_its_story_and_never_resent(prepared):
    api = ResolvingAPI(state='PUBLISHED', stories=[{'id': '333', 'timestamp': UTC_CLAIM}])
    assert uncertain_at_eight(prepared, api, after_container=True)['container_id'] == '111'
    result = w.publish_weather(prepared, AT+timedelta(minutes=17), SITE, api, lambda: None)
    assert result == {'status': 'published', 'resolution': 'found_published'}
    assert api.mutations == [] and api.gets == ['111', w.ACCOUNT+'/stories']
    row = prepared.rows('SELECT * FROM weather_stories')[0]
    assert (row['status'], row['container_id'], row['media_id']) == ('published', '111', '333')
    validate_record(row)


def test_a_published_container_without_one_clear_story_stays_open(prepared):
    api = ResolvingAPI(state='PUBLISHED')
    uncertain_at_eight(prepared, api, after_container=True)
    result = w.publish_weather(prepared, AT+timedelta(minutes=17), SITE, api, lambda: None)
    assert result == {'status': 'awaiting_resolution', 'resolution': 'published_unidentified'}
    assert api.mutations == []


def test_an_unused_container_is_proven_unsent_and_retried(prepared):
    api = ResolvingAPI(state='FINISHED')
    uncertain_at_eight(prepared, api, after_container=True)
    result = w.publish_weather(prepared, AT+timedelta(minutes=17), SITE, api, lambda: None)
    assert result == {'status': 'published', 'resolution': 'retried'}
    assert [m[0] for m in api.mutations] == ['container', 'publish']


@pytest.mark.parametrize('state,stories_fail,code', [('IN_PROGRESS', False, 'container_in_progress'),
                                                     ('SOMETHING', False, 'container_unknown'),
                                                     ('FINISHED', True, 'read_failed')])
def test_unclear_evidence_never_sends(prepared, state, stories_fail, code):
    api = ResolvingAPI(state=state)
    uncertain_at_eight(prepared, api, after_container=True)
    api.stories_fail = stories_fail
    result = w.publish_weather(prepared, AT+timedelta(minutes=17), SITE, api, lambda: None)
    assert result['status'] == 'awaiting_resolution' and result['resolution'] == code
    assert api.mutations == []


def test_no_resolution_read_right_after_the_claim_or_after_the_hour(prepared):
    api = ResolvingAPI()
    uncertain_at_eight(prepared, api)
    assert w.publish_weather(prepared, AT+timedelta(minutes=9), SITE, api, lambda: None)['status'] == 'awaiting_resolution'
    assert w.publish_weather(prepared, AT+timedelta(minutes=61), SITE, api, lambda: None)['status'] == 'outside_window'
    assert api.gets == [] and api.mutations == []


def test_retry_still_requires_the_deployed_card(prepared):
    api = ResolvingAPI()
    uncertain_at_eight(prepared, api)
    api.manifest['weather_story']['status'] = 'blocked'
    result = w.publish_weather(prepared, AT+timedelta(minutes=17), SITE, api, lambda: None)
    assert result == {'status': 'media_not_deployed', 'resolution': 'not_published'}
    assert api.mutations == []
    assert prepared.rows('SELECT last_result FROM weather_stories')[0]['last_result'] == 'uncertain'


def test_failure_names_the_call_and_metas_numeric_code_only(prepared, capsys):
    from news_engine.instagram import Instagram, MetaAPIError
    class Session:
        def request(self, method, url, **kwargs):
            body = {'error': {'message': 'secret-looking text', 'code': 2, 'error_subcode': 2207051,
                              'is_transient': True, 'fbtrace_id': 'x'}}
            return type('R', (), {'ok': False, 'status_code': 500, 'json': lambda self: body})()
    meta = Instagram(Session())
    with pytest.raises(MetaAPIError) as raised:
        meta.call(w.ACCOUNT+'/media', image_url='https://example.test/a.jpg', media_type='STORIES')
    assert (raised.value.status, raised.value.code, raised.value.subcode, raised.value.transient) == (500, 2, 2207051, True)
    log = capsys.readouterr().err
    assert '"edge": "{id}/media"' in log and '"http": 500' in log and '"code": 2' in log
    assert 'secret' not in log and 'example.test' not in log and w.ACCOUNT not in log

    api = ResolvingAPI()
    def failing(*args):
        api.mutations.append(('container',))
        raise raised.value
    api.container = failing
    result = w.publish_weather(prepared, AT, SITE, api, lambda: None)
    assert result == {'status': 'uncertain', 'stage': 'container', 'error': 'http_500',
                      'meta_code': 2, 'meta_subcode': 2207051, 'meta_transient': True}
