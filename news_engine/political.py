"""Political news waits for the owner instead of going out by itself.

Office rule 6: political content is not published automatically. 29 Dec 2026:
"Yeni Parti Isparta'da Üye Çalışması Yaptı" (a membership stand) went out as
ordinary news. The sensitive-word list knows only "partisi" and "siyasi", so
party branches, deputies and ministers had been passing since November. The
Seferihisar factory got this rule on 26 Dec; this is the same rule here.

The story stays stored and visible on the panel; only its card is held, so an
earlier publication's record is never touched. An approval is one entry in
config/political-approvals.json with the article address and the owner's own
words; it reaches production through a reviewed pull request.

Not politics here: municipal work reported with the mayor's name, a governor's
or district governor's appointment that names the signature under the decree,
and the late 9th President Süleyman Demirel, whose tomb and museum are local.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from .domain import canonical, normalized, without_guest_list

REASON = 'political_review_required'
APPROVALS = Path(__file__).resolve().parents[1] / 'config/political-approvals.json'
# Matched on `normalized` text ("ı" is "i", punctuation is a space).
# "Cumhurbaşkanlığı" alone (a cup, a decree number) and the surname Erdoğan
# alone are not politics.
POLITICAL = re.compile(r'\bcumhurbaşkan(?!liği|liğ)\w*|\btayyip erdoğan\w*|\bmilletvekil\w*|\bgenel başkan\w*'
                       r'|\bbakani\b|\bbakanimiz\w*|\bbakan yardimci\w*|\bparti(?:si|li|ye|nin|den|de|ler)?\w*'
                       r'|\b(?:akp|chp|mhp)\w*|\bhüda par\b')
# Removed before matching; anything political in the rest still holds the story.
NEUTRAL = re.compile(r'\bcumhurbaşkani (?:merhum )?süleyman demirel\w*'
                     r'|\bcumhurbaşkani (?:recep )?(?:tayyip )?erdoğan (?:in )?imzasi(?:yla|ni taşi\w*)')



def political(item: dict) -> bool:
    if item.get('kind') != 'news':
        return False
    # A ceremony's guest list ("siyasi parti temsilcileri") is not politics.
    text = normalized(str(item.get('title') or '') + ' ' + without_guest_list(str(item.get('description') or '')))
    return bool(POLITICAL.search(NEUTRAL.sub(' ', text)))


@lru_cache(maxsize=8)
def _approved(path: str, stamp: int) -> frozenset:
    try:
        rows = json.loads(Path(path).read_text(encoding='utf-8'))
        return frozenset(canonical(row['url']) for row in rows
                         if set(row) == {'url', 'owner_statement', 'recorded_on'}
                         and all(isinstance(v, str) and v.strip() for v in row.values()))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return frozenset()  # A damaged record approves nothing.


def reason(item: dict, path: Path | None = None) -> str | None:
    if not political(item):
        return None
    path = Path(path or APPROVALS)
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return REASON
    return None if canonical(str(item.get('url') or '')) in _approved(str(path), stamp) else REASON
