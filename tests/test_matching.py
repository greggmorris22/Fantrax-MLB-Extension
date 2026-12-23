"""The rules that keep a link from opening the wrong player's page."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import refresh_players as rp


def make_mlb(*people):
    """people: (id, name, org id, position)"""
    mlb = rp.MlbPeople.__new__(rp.MlbPeople)
    mlb.parent, mlb.people = {}, {}
    mlb.by_name = rp.collections.defaultdict(set)
    mlb.org_by_abbr = {'SD': 1, 'KC': 2, 'TB': 3}
    for pid, name, org, position in people:
        first, _, last = name.partition(' ')
        mlb.add({'id': pid, 'fullName': name, 'firstName': first, 'lastName': last,
                 'primaryPosition': {'abbreviation': position}}, org)
    return mlb


def player(name, team, position):
    return {'name': name, 'team': team, 'position': position}


class MlbIds(unittest.TestCase):
    def match(self, fantrax, mlb, old=None):
        return rp.match_mlb_ids(fantrax, mlb, old or {}, {})

    def test_namesakes_on_different_teams(self):
        mlb = make_mlb((10, 'Mason Miller', 1, 'P'), (20, 'Mason Miller', 2, 'P'))
        fantrax = {'a': player('Mason Miller', 'SD', 'RP'), 'b': player('Mason Miller', 'KC', 'RP')}
        # Yesterday's list wrongly gave both of them the same ID
        self.assertEqual(self.match(fantrax, mlb, {'a': '10', 'b': '10'}), {'a': '10', 'b': '20'})

    def test_namesake_missing_from_mlb_stays_blank(self):
        mlb = make_mlb((10, 'Mason Miller', 1, 'P'))
        fantrax = {'a': player('Mason Miller', 'SD', 'RP'), 'b': player('Mason Miller', 'KC', 'RP')}
        self.assertEqual(self.match(fantrax, mlb, {'b': '10'}), {'a': '10'})

    def test_pitcher_and_hitter_on_same_team(self):
        mlb = make_mlb((10, 'Jared Jones', 1, 'P'), (20, 'Jared Jones', 1, 'C'))
        fantrax = {'a': player('Jared Jones', 'SD', 'SP'), 'b': player('Jared Jones', 'SD', 'C')}
        self.assertEqual(self.match(fantrax, mlb), {'a': '10', 'b': '20'})

    def test_two_possible_people_stays_blank(self):
        mlb = make_mlb((10, 'Jose Perez', 1, 'P'), (20, 'Jose Perez', 2, 'P'))
        self.assertEqual(self.match({'a': player('Jose Perez', '(N/A)', 'RP')}, mlb), {})

    def test_accents_suffixes_and_nicknames(self):
        mlb = make_mlb((10, 'José Peña Jr.', 1, 'SS'), (20, 'Matthew Wood', 2, 'C'))
        fantrax = {'a': player('Jose Pena', 'SD', 'SS'), 'b': player('Matt Wood', 'KC', 'C')}
        self.assertEqual(self.match(fantrax, mlb), {'a': '10', 'b': '20'})

    def test_two_way_split_entries_share_the_id(self):
        mlb = make_mlb((10, 'Shohei Ohtani', 1, 'TWP'))
        fantrax = {'a': player('Shohei Ohtani', 'SD', 'DH'), 'b': player('Shohei Ohtani-P', 'SD', 'SP')}
        self.assertEqual(self.match(fantrax, mlb), {'a': '10', 'b': '10'})


class FangraphsIds(unittest.TestCase):
    def test_wrong_old_id_is_replaced_or_dropped(self):
        mlb = make_mlb((10, 'Eric Hartman', 1, 'OF'), (20, 'Sam Horn', 2, 'P'))
        fantrax = {'a': player('Eric Hartman', 'SD', 'CF'), 'b': player('Sam Horn', 'KC', 'SP')}
        old = {'a': {'mlbId': '10', 'fgId': 'sa1'}, 'b': {'mlbId': '20', 'fgId': '1006029'}}
        result = rp.match_fangraphs_ids(fantrax, mlb, {'a': '10', 'b': '20'}, old, {}, {}, {'10': 'sa2'}, [])
        self.assertEqual(result, {'a': 'sa2', 'b': ''})


class SafetyChecks(unittest.TestCase):
    def test_big_drop_is_not_published(self):
        row = {'mlbId': '', 'fgId': '', 'playerName': 'A B', 'team': 'SD', 'position': 'SP'}
        old = [dict(row, mlbId=str(i), fgId=str(i)) for i in range(6000)]
        self.assertEqual(rp.problems(old, old), [])
        self.assertTrue(rp.problems(old[:3000] + [dict(row)] * 3000, old))


if __name__ == '__main__':
    unittest.main()
