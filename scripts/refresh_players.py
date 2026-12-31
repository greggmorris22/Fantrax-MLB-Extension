"""Rebuild data/player_map.csv, the player list the extension downloads.

GitHub runs this every day (.github/workflows/refresh-players.yml). To run it
by hand, set FANTRAX_API_KEY and run: python scripts/refresh_players.py

How each ID is found:
  Fantrax ID    Fantrax's own full list of baseball players.
  MLB ID        MLB's stats site, matched on name + organization + pitcher/hitter.
                Drives the Savant, Baseball-Reference and Prospect Savant links.
  Fangraphs ID  Fangraphs' stat tables, which list the MLB ID next to their own.
When we can't tell which of several same-name players is meant, the ID stays
blank. The extension then shows a Fangraphs name search, which is better than
a link to the wrong person.

Options:
  --fangraphs   download from Fangraphs even if it was done in the last week
  --deep        also look up leftover names one by one on MLB's site (also weekly)
"""
import collections
import csv
import datetime
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
MAP_PATH = os.path.join(ROOT, 'data', 'player_map.csv')
FIXES_PATH = os.path.join(ROOT, 'data', 'fangraphs_id_fixes.csv')
# Date of the last good Fangraphs download. GitHub can start a run hours late or
# skip it, so we go by this instead of by the day of the week.
WEEKLY_PATH = os.path.join(ROOT, 'data', 'last_fangraphs_refresh.txt')
WARNINGS_PATH = os.environ.get('REFRESH_WARNINGS', '')
HEADER = ['fantraxId', 'mlbId', 'fgId', 'playerName', 'team', 'position', 'rookie']
USER_AGENT = 'PlayerLinkerForFantrax/1.0'

MLB_API = 'https://statsapi.mlb.com/api/v1'
FG_API = 'https://www.fangraphs.com/api'
SFBB_URL = 'https://www.smartfantasybaseball.com/PLAYERIDMAPCSV'
SPORTS = [1, 11, 12, 13, 14, 16]  # MLB, AAA, AA, A+, A, rookie (includes the Dominican league)
FG_MINOR_LEAGUES = '2,4,5,6,7,8,9,10,11,14,12,13,15,16,17,18,30,32'

# A real Fangraphs ID is digits (MLB players) or "sa" + digits (prospects).
FG_ID_PATTERN = re.compile(r'^(sa)?\d+$')

# Team abbreviations that differ from MLB's own
TEAM_ALIASES = {'ARI': 'AZ', 'CHW': 'CWS', 'SDP': 'SD', 'SFG': 'SF', 'KCR': 'KC', 'TBR': 'TB', 'WSN': 'WSH'}

# Rookie rule: no more than 130 at-bats and 50 innings in the majors. (The
# 45-days-on-the-roster part isn't in MLB's public stats, so we can't check it.)
MAX_ROOKIE_AT_BATS = 130
MAX_ROOKIE_OUTS = 50 * 3

warnings = []


def warn(message):
    warnings.append(message)
    print(f'WARNING: {message}')


# ------------------------------------------------------------
# Downloading
# ------------------------------------------------------------
def fetch(url, body=None, tries=3):
    headers = {'User-Agent': USER_AGENT}
    data = None
    if body is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(body).encode()
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=90) as resp:
                return resp.read().decode('utf-8-sig')
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == tries - 1:
                raise
            time.sleep(3 * (attempt + 1))


def fetch_json(url, body=None):
    return json.loads(fetch(url, body))


def fetch_all(urls, workers=5):
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(fetch_json, urls))


# ------------------------------------------------------------
# Names and positions
# ------------------------------------------------------------
def simplify(name):
    """'José Peña Jr.' -> 'josepena', so spellings on different sites match."""
    name = unicodedata.normalize('NFKD', name or '').encode('ascii', 'ignore').decode().lower()
    name = re.sub(r'\b(jr|sr|ii|iii|iv)\b\.?', '', name)
    return re.sub('[^a-z]', '', name)


def same_role(fantrax_position, mlb_position):
    """True if both are pitchers or both are hitters."""
    if mlb_position in ('TWP', '', None):  # two-way player, or not listed
        return True
    return (fantrax_position in ('SP', 'RP', 'P')) == (mlb_position == 'P')


def identity(player):
    return simplify(player['name']), player['team'], player['position']


# ------------------------------------------------------------
# Sources
# ------------------------------------------------------------
def load_fantrax():
    key = os.environ.get('FANTRAX_API_KEY', '').strip()
    if not key:
        sys.exit('FANTRAX_API_KEY is not set.')
    raw = fetch_json('https://www.fantrax.com/fxea/general/getPlayerIds', {'sport': 'MLB', 'apiKey': key})
    if 'error' in raw:
        sys.exit(f"Fantrax refused the request: {raw['error'].get('message', 'no reason given')}")
    players = {}
    for fid, p in raw.items():
        if '#' in fid or 'teamShortName' in p:  # "Atlanta Braves Pitching" and so on
            continue
        last, comma, first = p['name'].partition(', ')
        players[fid] = {
            'name': f'{first} {last}' if comma else p['name'],
            'team': p.get('team') or '(N/A)',
            'position': p.get('position') or '',
        }
    return players


class MlbPeople:
    """Everyone MLB lists in pro ball lately, searchable by name."""

    def __init__(self, year):
        teams = fetch_json(f"{MLB_API}/teams?sportIds={','.join(map(str, SPORTS))}&season={year}")['teams']
        if not teams:
            teams = fetch_json(f"{MLB_API}/teams?sportIds={','.join(map(str, SPORTS))}&season={year - 1}")['teams']
        self.parent = {t['id']: t.get('parentOrgId') or t['id'] for t in teams}
        self.org_by_abbr = {t['abbreviation']: t['id'] for t in teams if t['sport']['id'] == 1}
        self.people = {}
        self.by_name = collections.defaultdict(set)

        years = [year, year - 1, year - 2]
        urls = [f'{MLB_API}/sports/{s}/players?season={y}' for y in years for s in SPORTS]
        for page in fetch_all(urls):
            for p in page.get('people', []):
                self.add(p)
        for page in fetch_all([f'{MLB_API}/draft/{y}' for y in years]):
            for rnd in page.get('drafts', {}).get('rounds', []):
                for pick in rnd.get('picks', []):
                    if pick.get('person'):
                        self.add(pick['person'], pick.get('team', {}).get('id'))

    def org(self, abbr):
        return self.org_by_abbr.get(TEAM_ALIASES.get(abbr, abbr))

    def add(self, p, org=None):
        team = p.get('currentTeam', {})
        org = team.get('parentOrgId') or self.parent.get(team.get('id')) or org
        pid = str(p['id'])
        known = self.people.get(pid)
        if known:
            known['org'] = known['org'] or org
            return
        names = {simplify(n) for n in (
            p.get('fullName', ''),
            p.get('useName', '') + p.get('useLastName', p.get('lastName', '')),
            p.get('firstName', '') + p.get('lastName', ''))}
        self.people[pid] = {'names': names - {''}, 'org': org,
                            'position': p.get('primaryPosition', {}).get('abbreviation')}
        for n in names - {''}:
            self.by_name[n].add(pid)

    def refresh(self, ids):
        """Current organization and rookie status for these players."""
        ids = sorted(ids, key=int)
        urls = [f"{MLB_API}/people?personIds={','.join(ids[i:i + 150])}"
                '&hydrate=currentTeam,stats(group=[hitting,pitching],type=[career],sportId=1)'
                for i in range(0, len(ids), 150)]
        for page in fetch_all(urls):
            for p in page.get('people', []):
                self.add(p)
                person = self.people[str(p['id'])]
                team = p.get('currentTeam', {})
                person['org'] = team.get('parentOrgId') or self.parent.get(team.get('id')) or person['org']
                person['rookie'] = is_rookie(p)
                person['debuted'] = bool(p.get('mlbDebutDate'))

    def search(self, names):
        """Look names up one at a time, for players not on any recent roster."""
        urls = [f'{MLB_API}/people/search?hydrate=currentTeam&names={urllib.parse.quote(n)}' for n in names]
        for page in fetch_all(urls):
            for p in page.get('people', []):
                self.add(p)


def is_rookie(person):
    if not person.get('mlbDebutDate'):
        return True
    at_bats, outs = 0, 0
    for group in person.get('stats', []):
        kind = group.get('group', {}).get('displayName')
        for split in group.get('splits', []):
            stat = split.get('stat', {})
            if kind == 'hitting':
                at_bats += int(stat.get('atBats') or 0)
            elif kind == 'pitching':
                whole, _, thirds = str(stat.get('inningsPitched') or '0').partition('.')
                outs += int(whole or 0) * 3 + int(thirds or 0)  # "15.1" is 15 and 1/3
    return at_bats <= MAX_ROOKIE_AT_BATS and outs <= MAX_ROOKIE_OUTS


def load_sfbb():
    """Smart Fantasy Baseball's hand-kept ID map, mostly major leaguers."""
    try:
        rows = list(csv.DictReader(fetch(SFBB_URL).splitlines()))
    except Exception as err:
        warn(f'Smart Fantasy Baseball download failed ({err}). Continuing without it.')
        return {}, {}
    mlb_by_fantrax = {r['FANTRAXID'].strip('* ').lower(): r['MLBID'].strip()
                      for r in rows if r.get('FANTRAXID') and (r.get('MLBID') or '').strip().isdigit()}
    fg_by_mlb = {r['MLBID'].strip(): r['IDFANGRAPHS'].strip()
                 for r in rows if r.get('MLBID') and FG_ID_PATTERN.match((r.get('IDFANGRAPHS') or '').strip())}
    return mlb_by_fantrax, fg_by_mlb


def load_fangraphs(year):
    """Returns ({mlbId: fgId}, [prospect list entries]). Pages are fetched one
    at a time with a pause, to go easy on their site."""
    def pages(path):
        page, seen = 1, 0
        while True:
            result = fetch_json(f'{FG_API}/{path}&pageitems=200&pagenum={page}')
            yield from result['data']
            seen += len(result['data'])
            if not result['data'] or seen >= result.get('totalCount', 0):
                return
            page += 1
            time.sleep(1)

    fg_by_mlb = {}
    # Oldest first, so a newer ID replaces an older one
    for season in (year - 1, year):
        for stats in ('bat', 'pit'):
            for r in pages(f'leaders/minor-league/data?pos=all&level=0&lg={FG_MINOR_LEAGUES}&stats={stats}'
                           f'&qual=0&type=0&team=&season={season}&seasonEnd={season}&org=&ind=0&splitTeam=false'):
                fg = str(r.get('UPID') or r.get('minormasterid') or '')
                if r.get('xMLBAMID') and FG_ID_PATTERN.match(fg):
                    fg_by_mlb[str(r['xMLBAMID'])] = fg
            for r in pages(f'leaders/major-league/data?pos=all&stats={stats}&lg=all&qual=0&type=8'
                           f'&season={season}&season1={season}&ind=0&team=0'):
                if r.get('xMLBAMID') and r.get('playerid'):
                    fg_by_mlb[str(r['xMLBAMID'])] = str(r['playerid'])
    # The prospect list has no MLB IDs but covers draftees who haven't played yet
    prospects = []
    for name in (f'{year}prospect', f'{year}updated'):
        try:
            prospects += fetch_json(f'{FG_API}/prospects/board/data?draft={name}&season={year}')
        except Exception as err:
            print(f'Fangraphs prospect list {name} not available ({err}).')
    return fg_by_mlb, prospects


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


# ------------------------------------------------------------
# Matching
# ------------------------------------------------------------
def match_mlb_ids(fantrax, mlb, old_ids, sfbb_ids):
    """{fantraxId: mlbId}. Goes from the surest evidence to the weakest, and
    each MLB player is given out once, so namesakes can't share an ID."""
    result, taken = {}, {}

    def give(fid, pid):
        result[fid] = pid
        taken.setdefault(pid, fid)

    def candidates(fid):
        p = fantrax[fid]
        return [i for i in mlb.by_name.get(simplify(p['name']), ()) if i not in taken]

    def run(rule):
        # Decide everyone in a pass first. If two Fantrax players want the
        # same person, neither gets it on this evidence.
        picks = {fid: rule(fid) for fid in fantrax if fid not in result}
        wanted = collections.defaultdict(list)
        for fid, pid in picks.items():
            if pid:
                wanted[pid].append(fid)
        for pid, fids in wanted.items():
            # Fantrax sometimes lists one player twice; identical entries can share
            if pid not in taken and len({identity(fantrax[fid]) for fid in fids}) == 1:
                for fid in fids:
                    give(fid, pid)

    def only(ids):
        ids = list(ids)
        return ids[0] if len(ids) == 1 else None

    def in_org(fid, role):
        p = fantrax[fid]
        org = mlb.org(p['team'])
        return only(i for i in candidates(fid) if org and mlb.people[i]['org'] == org
                    and (not role or same_role(p['position'], mlb.people[i]['position'])))

    def carried(source, need_name):
        def rule(fid):
            pid = source.get(fid)
            person = mlb.people.get(pid)
            if not person or pid in taken:
                return None
            name_ok = simplify(fantrax[fid]['name']) in person['names']
            role_ok = same_role(fantrax[fid]['position'], person['position'])
            return pid if role_ok and (name_ok or not need_name) else None
        return rule

    run(lambda fid: in_org(fid, role=True))
    # Same name and team twice over: keep yesterday's answer if it's one of them
    run(lambda fid: (lambda pid: pid if pid in candidates(fid) and mlb.org(fantrax[fid]['team'])
                     and mlb.people[pid]['org'] == mlb.org(fantrax[fid]['team'])
                     and same_role(fantrax[fid]['position'], mlb.people[pid]['position']) else None)(old_ids.get(fid)))
    run(carried(sfbb_ids, need_name=False))
    run(lambda fid: in_org(fid, role=False))
    run(carried(old_ids, need_name=True))
    # Free agents and recent trades: accept if only one person fits
    run(lambda fid: only(i for i in candidates(fid)
                         if same_role(fantrax[fid]['position'], mlb.people[i]['position'])))
    # Nickname or shortened name: trust the old ID if the last name still fits
    def similar_name(fid):
        pid = old_ids.get(fid)
        person = mlb.people.get(pid)
        last = simplify(fantrax[fid]['name'].split(' ', 1)[-1])
        if person and pid not in taken and same_role(fantrax[fid]['position'], person['position']) \
                and len(last) > 3 and any(last in n for n in person['names']):
            return pid
    run(similar_name)
    # "Matt" on Fantrax, "Matthew" at MLB: same team, role, last name and
    # first initial, with nobody else fitting
    by_org = collections.defaultdict(list)
    for pid, person in mlb.people.items():
        by_org[person['org']].append(pid)

    def nickname(fid):
        p = fantrax[fid]
        org, last = mlb.org(p['team']), simplify(p['name'].split(' ', 1)[-1])
        if org and len(last) > 3:
            return only(i for i in by_org[org] if i not in taken
                        and same_role(p['position'], mlb.people[i]['position'])
                        and any(n.endswith(last) and n[0] == simplify(p['name'])[0] for n in mlb.people[i]['names']))
    run(nickname)
    # Fantrax splits two-way players into two entries ("Shohei Ohtani-P")
    whole = {simplify(p['name']): fid for fid, p in fantrax.items() if fid in result}
    for fid, p in fantrax.items():
        split = re.match(r'^(.*)-(P|H)$', p['name'])
        if fid not in result and split and simplify(split[1]) in whole:
            result[fid] = result[whole[simplify(split[1])]]
    return result


def match_fangraphs_ids(fantrax, mlb, mlb_ids, old, fixes, sfbb_fg, fg_by_mlb, prospects):
    by_name = collections.defaultdict(dict)
    for x in prospects:
        fg = str(x.get('UPID') or x.get('minorMasterId') or '')
        if FG_ID_PATTERN.match(fg):
            by_name[simplify(x['playerName']), mlb.org(x.get('Team'))][x.get('minorMasterId') or fg] = fg
    owner = {fg: pid for pid, fg in fg_by_mlb.items()}
    result = {}
    for fid, p in fantrax.items():
        pid = mlb_ids.get(fid)
        listed = by_name.get((simplify(p['name']), mlb.org(p['team'])), {})
        before = old.get(fid, {})
        fg = fg_by_mlb.get(pid) or fixes.get(fid)
        if not fg and FG_ID_PATTERN.match(before.get('fgId', '')) and (before.get('mlbId') or None) == pid:
            # Keep the one we had, unless it's a big-league ID on a player who
            # never reached the majors (a sign it's an old namesake's)
            if before['fgId'].startswith('sa') or mlb.people.get(pid, {}).get('debuted'):
                fg = before['fgId']
        if not fg and mlb.org(p['team']) and len(listed) == 1:
            fg = next(iter(listed.values()))
        fg = fg or sfbb_fg.get(pid)
        if fg and owner.get(fg, pid) != pid:
            fg = None
        result[fid] = fg or ''
    # One Fangraphs page can't be two different people. Keep it for the player
    # Fangraphs (or our fixes file) names, or else whoever had it yesterday.
    users = collections.defaultdict(set)
    for fid, fg in result.items():
        if fg:
            users[fg].add(mlb_ids.get(fid) or fid)

    def confirmed(fid, fg):
        return fg in (fg_by_mlb.get(mlb_ids.get(fid)), fixes.get(fid))

    def had_it(fid, fg):
        before = old.get(fid, {})
        return before.get('fgId') == fg and before.get('mlbId') == mlb_ids.get(fid, '')

    for fg, people in users.items():
        if len(people) > 1:
            fids = [fid for fid in result if result[fid] == fg]
            keep = [f for f in fids if confirmed(f, fg)] or [f for f in fids if had_it(f, fg)]
            for fid in set(fids) - set(keep):
                result[fid] = ''
    return result


# ------------------------------------------------------------
# Safety checks
# ------------------------------------------------------------
def coverage(rows):
    active = [r for r in rows if r['team'] != '(N/A)']
    return {'players': len(rows), 'players on a team': len(active),
            'MLB IDs (on a team)': sum(bool(r['mlbId']) for r in active),
            'Fangraphs IDs (on a team)': sum(bool(r['fgId']) for r in active)}


def problems(rows, old_rows, dropped=()):
    """Reasons not to publish. A bad list would break links for everyone."""
    found = []
    now, before = coverage(rows), coverage(old_rows)
    for what, count in now.items():
        if count < before[what] * 0.95:
            found.append(f'{what} fell from {before[what]} to {count}.')
    if now['players'] < 5000:
        found.append(f"Only {now['players']} players.")
    for r in rows:
        if r['mlbId'] and not r['mlbId'].isdigit() or r['fgId'] and not FG_ID_PATTERN.match(r['fgId']):
            found.append(f'Badly formed ID: {r}')
    users = collections.defaultdict(set)
    for r in rows:
        # Two-way players' split entries ("Shohei Ohtani-P") share an ID on purpose
        if r['mlbId'] and not re.search(r'-(P|H)$', r['playerName']) and r.get('fantraxId') not in dropped:
            users[r['mlbId']].add((simplify(r['playerName']), r['team'], r['position']))
    found += [f'MLB ID {i} is used by different players.' for i, u in users.items() if len(u) > 1]
    return found


def weekly_due(today):
    try:
        with open(WEEKLY_PATH, encoding='utf-8') as f:
            last = datetime.date.fromisoformat(f.read().strip())
    except (OSError, ValueError):
        return True
    return (today - last).days >= 7


# ------------------------------------------------------------
def main():
    today = datetime.datetime.now(datetime.timezone.utc).date()
    weekly = weekly_due(today)
    old_rows = read_csv(MAP_PATH)
    old = {r['fantraxId']: r for r in old_rows}
    fixes = {r['fantraxId']: r['fgId'] for r in read_csv(FIXES_PATH)}

    fantrax = load_fantrax()
    # Fantrax drops a few players from its list who are still on league rosters,
    # so anyone we already had stays
    dropped = {fid: {'name': r['playerName'], 'team': r['team'], 'position': r['position']}
               for fid, r in old.items() if fid not in fantrax}
    everyone = {**fantrax, **dropped}
    print(f'Fantrax lists {len(fantrax)} players. Keeping {len(dropped)} it no longer lists.')
    mlb = MlbPeople(today.year)
    sfbb_ids, sfbb_fg = load_sfbb()
    old_ids = {fid: r['mlbId'] for fid, r in old.items() if r['mlbId'].isdigit()}
    sfbb_ids = {fid: pid for fid, pid in sfbb_ids.items() if fid in everyone}
    unknown = [p['name'] for fid, p in fantrax.items() if simplify(p['name']) not in mlb.by_name
               and fid not in old_ids and fid not in sfbb_ids]
    if weekly or '--deep' in sys.argv:
        mlb.search(sorted(set(unknown)))
    same_names = {i for p in everyone.values() for i in mlb.by_name.get(simplify(p['name']), ())}
    mlb.refresh(same_names | set(old_ids.values()) | set(sfbb_ids.values()))
    print(f'MLB lists {len(mlb.people)} people.')

    fg_by_mlb, prospects = {}, []
    if weekly or '--fangraphs' in sys.argv:
        try:
            fg_by_mlb, prospects = load_fangraphs(today.year)
            print(f'Fangraphs matched {len(fg_by_mlb)} MLB IDs.')
        except Exception as err:
            warn(f'Fangraphs download failed ({err}). Kept the Fangraphs IDs we already had.')

    mlb_ids = match_mlb_ids(fantrax, mlb, old_ids, sfbb_ids)
    # Matched separately so an outdated entry can't take a listed player's ID
    mlb_ids.update(match_mlb_ids(dropped, mlb, old_ids, sfbb_ids))
    # Nickname matches weren't in the first lookup, so get their rookie status too
    mlb.refresh({i for i in mlb_ids.values() if 'rookie' not in mlb.people[i]})
    fg_ids = match_fangraphs_ids(everyone, mlb, mlb_ids, old, fixes, sfbb_fg, fg_by_mlb, prospects)
    rows = []
    for fid in sorted(everyone):
        p, pid = everyone[fid], mlb_ids.get(fid, '')
        rows.append({'fantraxId': fid, 'mlbId': pid, 'fgId': fg_ids[fid], 'playerName': p['name'],
                     'team': p['team'], 'position': p['position'],
                     'rookie': '1' if mlb.people.get(pid, {}).get('rookie') else ''})

    for what, count in coverage(rows).items():
        print(f'  {what}: {coverage(old_rows)[what]} -> {count}')
    bad = problems(rows, old_rows, dropped)
    if WARNINGS_PATH and (warnings or bad):
        with open(WARNINGS_PATH, 'w', encoding='utf-8') as f:
            f.write('\n'.join(f'- {w}' for w in bad + warnings) + '\n')
    if bad:
        sys.exit('Not saving the new list:\n' + '\n'.join(bad[:20]))
    with open(MAP_PATH, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, HEADER, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    if fg_by_mlb:
        with open(WEEKLY_PATH, 'w', encoding='utf-8') as f:
            f.write(f'{today}\n')
    print(f'Saved {len(rows)} players.')


if __name__ == '__main__':
    main()
