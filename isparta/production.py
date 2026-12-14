"""Authorized production entrypoints using the same encrypted credential state."""
import argparse
import json
import os
from pathlib import Path

from .credentials import CredentialError, active, resolve
from news_engine.domain import TZ, now
from news_engine.state_git import persist
from news_engine.store import Store


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('publish', 'pharmacy', 'pharmacy-observe', 'weather', 'check', 'resolve-uncertain'))
    parser.add_argument('--wait-for-target', action='store_true')
    parser.add_argument('--apply', action='store_true', help='resolve-uncertain only: write the closures (default: report only)')
    parser.add_argument('--post-id', default=None, help='resolve-uncertain only: a single claim')
    args = parser.parse_args()
    if args.action == 'resolve-uncertain':
        from news_engine.resolve import valid_post_id
        if args.post_id is not None and not valid_post_id(args.post_id):
            raise SystemExit('invalid_post_id')
    elif args.apply or args.post_id is not None:
        raise SystemExit('--apply/--post-id belong to resolve-uncertain')
    path = Path('state/platform.sqlite')
    store = Store(path)
    try:
        token, renewal = resolve(store, maintain=args.action in ('publish', 'pharmacy', 'weather'),
                                 checkpoint=lambda: persist(path))
        if target := os.getenv('GITHUB_STEP_SUMMARY'):
            with Path(target).open('a', encoding='utf-8') as out:
                out.write('### Instagram bağlantı sürekliliği\n\n```json\n' + json.dumps(renewal, indent=2) + '\n```\n')
        with active(token):
            if args.action == 'publish':
                from .runtime import publish
                from news_engine.operations import write_job_summary, alarming
                result = publish(path, Path('dist'))
                write_job_summary(result)
                # Reviewed city feature of the day; independent of the news result.
                from news_engine.city_features import publish as publish_city
                from news_engine.weather_data import SITE
                city = publish_city(store, now(), SITE, checkpoint=lambda: persist(path))
                if target := os.getenv('GITHUB_STEP_SUMMARY'):
                    with Path(target).open('a', encoding='utf-8') as out:
                        out.write('### Şehir köşesi\n\n```json\n' + json.dumps(city, indent=2) + '\n```\n')
                # Owner-approved office post (8 Dec 2026): planned slot, never in
                # the same run as the city feature post, at most one a day.
                from news_engine.office_queue import publish as publish_office
                office = publish_office(store, now(), SITE, checkpoint=lambda: persist(path), city_status=city['status'])
                if target := os.getenv('GITHUB_STEP_SUMMARY'):
                    with Path(target).open('a', encoding='utf-8') as out:
                        out.write('### Ofis kuyruğu\n\n```json\n' + json.dumps(office, indent=2, ensure_ascii=False) + '\n```\n')
                # Owner-approved office story (14 Dec 2026): its own daily limit,
                # same-day catch-up until 14:00, sent after the posts above.
                from news_engine.office_queue import publish_story as publish_office_story
                office_story = publish_office_story(store, now(), SITE, checkpoint=lambda: persist(path))
                if target := os.getenv('GITHUB_STEP_SUMMARY'):
                    with Path(target).open('a', encoding='utf-8') as out:
                        out.write('### Ofis story\n\n```json\n' + json.dumps(office_story, indent=2, ensure_ascii=False) + '\n```\n')
                from news_engine.delivery_audit import refresh
                observations = refresh(store)
                print(json.dumps({'publication': result, 'city_feature': city, 'office_queue': office,
                                  'office_story': office_story, 'observation': observations}))
                if city['status'] == 'uncertain' or office['status'] == 'uncertain' or office_story['status'] == 'uncertain':
                    raise SystemExit(1)
                if alarming(store, result, now()):
                    raise SystemExit(1)
            elif args.action == 'weather':
                from news_engine.weather import record_result, run_weather
                from news_engine.weather_data import SITE
                result = run_weather(store, SITE, checkpoint=lambda: persist(path),
                                     wait_for_target=args.wait_for_target)
                record_result(store, now().astimezone(TZ).date().isoformat(), result)
                from news_engine.delivery_audit import refresh
                observations = refresh(store)
                print(json.dumps({'weather': result, 'observation': observations}))
                if target := os.getenv('GITHUB_STEP_SUMMARY'):
                    with Path(target).open('a', encoding='utf-8') as out:
                        out.write('### Günlük hava durumu story\n\n```json\n' + json.dumps(result, indent=2) + '\n```\n')
                # A card still deploying is retried by the next run in the window; a
                # day that ends unpublished is reported once by ops_watch (weather_missing).
                if result['status'] not in ('published', 'already_published', 'outside_window', 'media_not_deployed'):
                    raise SystemExit(1)
            elif args.action == 'check':
                from news_engine.connection_health import main as check
                check()
            elif args.action == 'resolve-uncertain':
                # Owner-run, GET-only. The workflow persists state afterwards,
                # and only when the owner chose to apply.
                from news_engine.instagram import Instagram
                from news_engine.resolve import resolve as resolve_claims, write_summary
                result = resolve_claims(store, Instagram(), now(), apply=args.apply, post_id=args.post_id)
                print(json.dumps(result))
                if target := os.getenv('GITHUB_STEP_SUMMARY'):
                    write_summary(result, target)
            else:
                from news_engine.pharmacy import run, observe
                from news_engine.pharmacy_data import profile
                result = (observe(store, now()) if args.action == 'pharmacy-observe' else
                          run(store, profile()['site'], checkpoint=lambda: persist(path), wait_for_target=args.wait_for_target))
                print(json.dumps(result))
                if target := os.getenv('GITHUB_STEP_SUMMARY'):
                    with Path(target).open('a', encoding='utf-8') as out:
                        out.write('### Nöbetçi eczane story\n\n```json\n' + json.dumps(result, indent=2) + '\n```\n')
                # Same for the 17:00 list; ops_watch reports a missed day (pharmacy_missing).
                if args.action == 'pharmacy' and result['status'] not in ('published', 'already_published', 'outside_window', 'media_not_deployed'):
                    raise SystemExit(1)
    except CredentialError as exc:
        raise SystemExit(str(exc)) from None
    finally:
        store.close()


if __name__ == '__main__':
    main()
