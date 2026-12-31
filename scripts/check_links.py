"""Open the links of a few random players and make sure the pages exist.

A site that blocks or limits GitHub's servers isn't a broken link, so only
"page not found" answers count as failures.

Baseball-Reference takes a while to add brand-new signees and sends their links
to its home page until then. In December 2026 that was 29 of 6,965 players, so
it only counts as a failure when most of the sample is affected.
"""
import csv
import os
import random
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

MAP_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'player_map.csv')
WARNINGS_PATH = os.environ.get('REFRESH_WARNINGS', '')
SAMPLE = 5

# Same addresses that fantrax-extension/content.js builds
SITES = {
    'Fangraphs': ('fgId', 'https://www.fangraphs.com/players/{slug}/{id}/stats'),
    'Baseball Savant': ('mlbId', 'https://baseballsavant.mlb.com/savant-player/{id}'),
    'Baseball-Reference': ('mlbId', 'https://www.baseball-reference.com/redirect.fcgi?player=1&mlb_ID={id}'),
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # a redirect already proves the site knows the player


def visit(url):
    """(answer code, address it forwards to)"""
    opener = urllib.request.build_opener(NoRedirect)
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'PlayerLinkerForFantrax/1.0'})
        with opener.open(req, timeout=30) as resp:
            return resp.status, ''
    except urllib.error.HTTPError as err:
        return err.code, err.headers.get('Location') or ''
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return None, ''


def letters(text):
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode().lower()
    return re.sub('[^a-z]', '', text)


def last_name(row):
    name = re.sub(r'\b(Jr|Sr|II|III|IV)\b\.?', '', row['playerName'])
    return letters(name.split()[-1])


def main():
    with open(MAP_PATH, encoding='utf-8', newline='') as f:
        rows = [r for r in csv.DictReader(f) if r['mlbId'] and r['fgId'] and r['team'] != '(N/A)']
    broken, not_on_bbref = [], []
    for r in random.sample(rows, SAMPLE):
        slug = re.sub('[^a-z0-9]', '-', r['playerName'].lower())
        for site, (column, address) in SITES.items():
            url = address.format(slug=slug, id=r[column])
            code, target = visit(url)
            print(code, site, r['playerName'], url)
            if code in (404, 410):
                broken.append(f"{site} has no page for {r['playerName']}: {url}")
            elif target.rstrip('/') == 'https://www.baseball-reference.com':
                not_on_bbref.append(r['playerName'])
            elif site != 'Baseball-Reference' and target and last_name(r) not in letters(target):
                broken.append(f"{site} opens someone other than {r['playerName']}: {url} goes to {target}")
            time.sleep(1)
    if not_on_bbref:
        print(f"Not on Baseball-Reference yet: {', '.join(not_on_bbref)}")
    if len(not_on_bbref) > SAMPLE / 2:
        broken.append(f"Baseball-Reference links may have stopped working. It didn't know {', '.join(not_on_bbref)}.")
    if broken:
        if WARNINGS_PATH:
            with open(WARNINGS_PATH, 'a', encoding='utf-8') as f:
                f.write('\n'.join(f'- {b}' for b in broken) + '\n')
        sys.exit('\n'.join(broken))


if __name__ == '__main__':
    main()
