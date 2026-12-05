from datetime import date
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from lxml import html

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from discover_official_races import discover_jra


class JraResultDiscoveryTests(unittest.TestCase):
    def test_expands_meetings_first_seen_on_another_meetings_race_page(self):
        # The index may expose just the first meeting. Its race page links the
        # other venues, whose own page must be read to discover their races.
        def url(venue, race):
            return ('https://www.jra.go.jp/JRADB/accessS.html?CNAME='
                    f'pw01sde01{venue}20260501{race:02d}20261205%2FAA')

        first = {venue: url(venue, 1) for venue in ('06', '09', '07')}
        pages = {'INDEX': html.fromstring(f'<div><a href="{first["06"]}">中山</a></div>')}
        for venue in first:
            links = [*first.values(), *(url(venue, race) for race in range(1, 11))]
            pages[first[venue]] = html.fromstring('<div id="contentsBody">' + ''.join(
                f'<a href="{value}">result</a>' for value in links) + '</div>')
        with patch('discover_official_races.jra_index', return_value=pages['INDEX']), \
             patch('discover_official_races.jra_page', side_effect=lambda value: pages[value]) as read:
            races, errors = discover_jra([date(2026, 12, 5)], result=True)
        self.assertEqual(errors, [])
        self.assertEqual(set(races), {f'20261205-JRA-{venue}-{race:02d}'
            for venue in ('NAKAYAMA', 'HANSHIN', 'CHUKYO') for race in range(1, 11)})
        self.assertEqual({call.args[0] for call in read.call_args_list}, set(first.values()))


if __name__ == '__main__':
    unittest.main()
