#!/usr/bin/env python3
"""Re-run the field scan quoted in docs/FIRMWARE_EVIDENCE.md (section 7).

Reads every topic in the Innovation Fund Phase 2 Project Submission category
(Discourse JSON API, public), takes the first post of each, and counts how many
mention the per-toolhead / ringing problem this project addresses.

    python3 tools/field_scan.py                 # live, needs network
    python3 tools/field_scan.py --json scan.json
    python3 tools/field_scan.py --limit 20 --json -   # quick sample

Results in FIRMWARE_EVIDENCE.md were produced by this script on 2026-12-23:
185 submission topics, 0 mentioning "input shaper" or "resonance" as whole words
(the bare substring "ringing" only shows up inside "stringing"/"bringing").
No network at hand? The script fails with exit code 2 and says so.
"""

import argparse
import html
import json
import re
import sys
import time
import urllib.request

BASE = 'https://forum.snapmaker.com'
CATEGORY = 114  # Innovation Fund Phase 2 Project Submission
TERMS = ['input shaper', 'resonance', 'ringing']  # whole words (re.search with \b)
UA = {'User-Agent': 'u1-shaper-per-head field_scan (public forum JSON API)'}


def get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode('utf-8'))


def strip_html(cooked):
    return html.unescape(re.sub(r'<[^>]+>', ' ', cooked or ''))


def list_topics():
    topics = []
    page = 0
    while True:
        data = get_json('%s/c/innovation-fund-phase-2-project-submission/%d.json?page=%d'
                        % (BASE, CATEGORY, page))
        batch = data.get('topic_list', {}).get('topics', [])
        if not batch:
            break
        topics.extend(batch)
        page += 1
        if page > 40:
            break
        time.sleep(0.3)
    return topics


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--limit', type=int, default=0, help='only the first N topics (0 = all)')
    ap.add_argument('--json', metavar='FILE', help='write the result here ("-" = stdout)')
    args = ap.parse_args(argv)
    try:
        topics = list_topics()
    except Exception as exc:
        print('error: cannot reach the forum API: %s' % exc, file=sys.stderr)
        return 2
    if args.limit:
        topics = topics[:args.limit]
    hits = []
    scanned = 0
    failed = 0
    for i, t in enumerate(topics, 1):
        try:
            d = get_json('%s/t/%d.json' % (BASE, t['id']))
            first = strip_html(d['post_stream']['posts'][0]['cooked']).lower()
        except Exception as exc:
            failed += 1
            print('  (skip %s: %s)' % (t.get('title', t['id']), exc), file=sys.stderr)
            continue
        scanned += 1
        found = [term for term in TERMS if re.search(r'\b%s\b' % re.escape(term), first)]
        if found:
            hits.append({'id': t['id'], 'title': t.get('title'), 'terms': found})
        if i % 25 == 0:
            print('  ... %d/%d' % (i, len(topics)), file=sys.stderr)
        time.sleep(0.15)
    per_term = {term: sum(1 for h in hits if term in h['terms']) for term in TERMS}
    result = {'topics': len(topics), 'scanned': scanned, 'failed': failed, 'hits': len(hits),
              'terms': TERMS, 'per_term': per_term, 'matches': hits}
    if scanned == 0:
        print('error: no topic could be read (%d failed) - not a zero result' % failed,
              file=sys.stderr)
        return 2
    if failed:
        print('warning: %d of %d topics could not be read - the counts are partial'
              % (failed, len(topics)), file=sys.stderr)
    print('%d topics scanned, %d mention any of %s  %s'
          % (scanned, len(hits), ', '.join(TERMS), per_term))
    for h in hits[:20]:
        print('  %s  [%s]' % (h['title'], ', '.join(h['terms'])))
    if args.json:
        text = json.dumps(result, indent=2)
        if args.json == '-':
            print(text)
        else:
            with open(args.json, 'w', encoding='utf-8', newline='\n') as fh:
                fh.write(text + '\n')
            print('wrote %s' % args.json)
    return 0


if __name__ == '__main__':
    sys.exit(main())
