import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('news_api', Path(__file__).resolve().parents[1] / 'server/server.py')
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


class NewsTests(unittest.TestCase):
    def setUp(self):
        thumbnails = patch.object(api, 'story_thumbnail', return_value='')
        thumbnails.start()
        self.addCleanup(thumbnails.stop)

    def test_question_and_clickbait_headlines_are_excluded_before_limits(self):
        from xml.sax.saxutils import escape
        blocked = ['Will interest rates rise?', 'Job hunting? Employers prefer critical thinking',
                   'What happens next？', 'An unexpected result‽', 'Ready for winter&#63;',
                   'Here’s what the court decision means', 'What you need to know about the election',
                   'Long headline ' + 'word ' * 60 + '?']
        titles = blocked * 2 + ['Federal Reserve cuts interest rates', 'WHO declares global health emergency']
        body = ('<rss><channel>' + ''.join('<item><title>' + escape(title) + '</title>'
                '<category>Breaking news</category><pubDate>Fri, 27 Nov 2026 00:00:00 GMT</pubDate>'
                '</item>' for title in titles) + '</channel></rss>').encode()
        items = api.select_news('NPR National', body, 1795737600)
        self.assertEqual([item['title'] for item in items], titles[-2:])
        self.assertTrue(all(item['breaking'] for item in items))

    def test_publisher_summary_is_plain_bounded_and_not_invented(self):
        import xml.etree.ElementTree as ET
        item = ET.fromstring('''<item><title>FDA recalls contaminated spinach</title>
            <description><![CDATA[<p>The FDA recalled <b>three brands</b> of spinach.</p>
            <p>Stores in 12 states are affected.</p><script>secret()</script>
            <p>Read more to find out.</p><img src="https://example.com/tracking.gif">]]></description></item>''')
        self.assertEqual(api.news_summary(item, item.findtext('title')),
                         'The FDA recalled three brands of spinach. Stores in 12 states are affected.')
        item.find('description').text = 'What does this mean? The recall affects 12 states. Click here to learn more.'
        self.assertEqual(api.news_summary(item, 'FDA recalls spinach'), 'The recall affects 12 states.')
        item.find('description').text = 'An announcement ' + 'with details ' * 50
        result = api.news_summary(item, 'FDA recalls spinach')
        self.assertLessEqual(len(result), 240)
        self.assertTrue(result.endswith('…'))
        item.find('description').text = 'FDA recalls spinach'
        self.assertEqual(api.news_summary(item, 'FDA recalls spinach'), '')

    def test_summary_uses_rss_content_fallback_and_survives_selection(self):
        body = b'''<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item>
            <title>FDA recalls spinach</title><description>FDA recalls spinach</description>
            <content:encoded><![CDATA[<p>Three brands sold in 12 states are affected.</p>]]></content:encoded>
            </item><item><title>Another factual headline</title></item></channel></rss>'''
        items = api.select_news('NPR Health', body, 1000)
        self.assertEqual(items[0]['summary'], 'Three brands sold in 12 states are affected.')
        self.assertEqual(items[1]['summary'], '')

    def test_failed_feed_cannot_restore_cached_question_headlines(self):
        previous = {'NPR National': [dict(title='What happens next?', source='NPR National', checked_at=990),
                                    dict(title='Court blocks new law', summary='The decision takes effect Friday.',
                                         source='NPR National', checked_at=990)]}
        state = {}
        with patch.object(api, 'NEWS_FEEDS', (('NPR National', 'https://example.com/rss'),)), \
                patch.object(api, 'NEWS', state), patch.object(api, 'fetch_news', side_effect=TimeoutError), \
                patch.object(api.time, 'time', return_value=1000):
            api.refresh_news(previous)
        self.assertEqual([item['title'] for item in state['items']], ['Court blocks new law'])
        self.assertEqual(state['items'][0]['summary'], 'The decision takes effect Friday.')

    def test_recent_breaking_news_includes_multiple_categories_but_excludes_tech_outages(self):
        now = 1795737600
        body = b'''<rss><channel>
        <item><title>Breaking: Explosion kills 100 people</title><category>Breaking news</category><pubDate>Fri, 27 Nov 2026 00:00:00 GMT</pubDate><link>https://example.com/report</link></item>
        <item><title>Earthquake kills 200 people in Nepal</title><pubDate>Fri, 27 Nov 2026 00:00:00 GMT</pubDate></item>
        <item><title>BREAKING: Cloudflare outage</title><link>javascript:alert(1)</link></item>
        </channel></rss>'''
        items = api.select_news('NPR National', body, now)
        self.assertEqual(len(items), 3)
        self.assertEqual([item['breaking'] for item in items], [True, True, False])
        self.assertEqual(items[0]['url'], 'https://example.com/report')
        self.assertEqual(items[2]['url'], '')
        revised = api.select_news('Other source', body.replace(b'Explosion kills 100 people', b'Revised report'), now)
        self.assertEqual(items[0]['id'], revised[0]['id'])
        with self.assertRaises(ValueError):
            api.select_news('Example', b'<html/>', now)

    def test_breaking_rules_cover_major_us_news_without_literal_breaking_label(self):
        examples = ('Hurricane makes landfall as officials order evacuations',
                    'Explosion kills several people', 'Supreme Court strikes down federal law',
                    'President resigns after scandal', 'Candidate wins presidential election',
                    'Fed cuts interest rates', 'CDC declares public health emergency',
                    'Earthquake kills 200 people in Nepal')
        for title in examples:
            self.assertIsNotNone(api.news_breaking_reason(title, []), title)
        for title in ('President discusses holiday plans', 'Opinion: Supreme Court could overturn law',
                      'Scientists explain earthquake predictions', 'Breaking: Cloudflare outage disrupts websites',
                      'Magnitude 5 earthquake hits California', 'Breaking: Alaska earthquake prompts brief tsunami warning',
                      'New movie opens this weekend'):
            self.assertIsNone(api.news_breaking_reason(title, []), title)
        now = 1795737600
        prefix = '<item><title>Ordinary headline</title></item>' * 12
        story = '<item><title>Supreme Court strikes down federal law</title><pubDate>Thu, 26 Nov 2026 18:00:00 GMT</pubDate></item>'
        items = api.select_news('NPR Politics', ('<rss><channel>'+prefix+story+'</channel></rss>').encode(), now)
        self.assertTrue(items[0]['breaking'])
        self.assertEqual(items[0]['breaking_until'], now+21600)

    def test_confirmed_vetoes_and_override_votes_without_publisher_tags(self):
        for title in ('Trump vetoes Epstein transparency bill, as lawmakers look to override',
                      'President vetoes spending measure', 'White House announces veto of defence bill',
                      'US president has vetoed the trade legislation'):
            self.assertEqual(api.news_breaking_reason(title, []), 'Presidential veto', title)
        for title in ('Congress overrides presidential veto', 'Senate votes to override the president’s veto',
                      'House overrode Trump’s veto of the budget bill'):
            self.assertEqual(api.news_breaking_reason(title, []), 'Congressional veto override', title)
        for title in ('If Trump vetoes the bill, lawmakers may respond', 'President threatens to veto bill',
                      'Congress to vote on overriding Trump after he vetoes new Epstein bill',
                      'Senate plans to override veto', 'What to know about the veto',
                      'State House overrides governor’s veto', 'Foreign president vetoes spending bill',
                      'Opinion: Trump vetoes bad bill', 'Trump vetoed tax bill years ago'):
            self.assertIsNone(api.news_breaking_reason(title, []), title)

    def test_independent_feeds_one_pin_per_veto_and_normal_expiry(self):
        feeds = dict(api.NEWS_FEEDS)
        cases = {
            'CBS News US': 'Trump vetoes Epstein files bill minutes before deadline',
            'NBC Politics': 'Trump vetoes Epstein bill, setting up showdown',
            'New York Times US': 'Trump announces veto of Epstein files bill',
            'Guardian US': 'Trump vetoes bill requiring release of more Epstein files minutes before deadline',
            'NPR Politics': 'Trump vetoes national housing bill',
            'NPR National': 'President vetoes national parks bill',
        }
        sources = [(label, feeds[label]) for label in cases]
        self.assertEqual(len(set(url for _, url in sources)), len(cases))
        def fetch(source):
            label, _ = source
            minute = list(cases).index(label)
            body = (f'<rss><channel><item><title>{cases[label]}</title>'
                    f'<pubDate>Fri, 27 Nov 2026 00:0{minute}:00 GMT</pubDate></item>'
                    f'<item><title>Routine report from {label}</title></item></channel></rss>').encode()
            self.assertFalse(api.select_news(label, body, 1795737600 + 60*minute + 43200)[0]['breaking'])
            return api.select_news(label, body, 1795738200)
        state = {}
        with patch.object(api, 'NEWS_FEEDS', sources), patch.object(api, 'NEWS', state), \
                patch.object(api, 'fetch_news', side_effect=fetch), patch.object(api.time, 'time', return_value=1795738200):
            cache = api.refresh_news({})
        self.assertEqual(len(state['items']), 2*len(cases))
        self.assertEqual([i['source'] for i in state['items'] if i['breaking']],
                         ['NPR National', 'NPR Politics', 'Guardian US'])
        self.assertTrue(cache['CBS News US'][0]['breaking'])
        positions = [i for i, item in enumerate(state['items']) if 'Epstein' in item['title']]
        self.assertEqual(len(positions), 4)
        self.assertTrue(all(b - a > 1 for a, b in zip(positions, positions[1:])))
        self.assertTrue(all(i['breaking_until'] is None for i in state['items'] if not i['breaking']))

    def test_international_news_requires_major_event_but_stays_ordinary(self):
        for title in ('Country declares war', 'Nuclear accident forces evacuation', 'Explosion kills 150 people',
                      'Prime minister resigns after scandal', 'WHO declares global health emergency'):
            self.assertTrue(api.major_world_news(title), title)
        for title in ('Foreign celebrity attends concert', 'Country could declare war', 'Nuclear accident anniversary explained'):
            self.assertFalse(api.major_world_news(title), title)
        body = b'<rss><channel><item><title>Foreign celebrity attends concert</title></item><item><title>Country declares war</title></item></channel></rss>'
        items = api.select_news('BBC World', body, 1000)
        self.assertEqual([item['title'] for item in items], ['Country declares war'])
        self.assertFalse(items[0]['breaking'])

    def test_only_major_global_earthquake_news_survives_even_with_breaking_labels(self):
        now = 1795737600
        titles = ('Magnitude 7.4 earthquake hits remote Alaska',
                  'Breaking: California earthquake prompts brief tsunami warning',
                  'More than 100 aftershocks recorded after Los Angeles earthquake',
                  'Earthquake kills 200 people in Nepal',
                  'Devastating earthquake causes widespread destruction',
                  'Opinion: A devastating earthquake could strike tomorrow')
        body = ('<rss><channel>' + ''.join(
            '<item><title>'+title+'</title><category>Breaking news</category>'
            '<pubDate>Fri, 27 Nov 2026 00:00:00 GMT</pubDate></item>' for title in titles) +
            '</channel></rss>').encode()
        for source in ('NPR National', 'BBC World'):
            items = api.select_news(source, body, now)
            self.assertEqual([item['title'] for item in items], list(titles[3:5]))
            self.assertTrue(all(item['breaking'] for item in items))
        self.assertNotIn('USGS Earthquakes', [name for name, _ in api.NEWS_FEEDS])

    def test_major_quake_uses_recent_news_window_and_stable_publisher_identity(self):
        now = 1795737600
        body = b'<rss><channel><item><title>Earthquake kills 200 people</title><link>https://example.com/quake</link><pubDate>Thu, 26 Nov 2026 18:00:00 GMT</pubDate></item></channel></rss>'
        item = api.select_news('NPR National', body, now)[0]
        self.assertTrue(item['breaking'])
        self.assertEqual(item['breaking_until'], now + 21600)
        revised = api.select_news('NPR National', body.replace(b'200 people', b'250 people'), now)[0]
        self.assertEqual(item['id'], revised['id'])
        self.assertFalse(api.select_news('NPR National', body, now+21600)[0]['breaking'])

    def test_cross_publisher_quake_limit_and_failed_feed_cannot_restore_routine_quakes(self):
        now = 1795737600
        feeds = (('NPR National', 'https://example.com/npr'), ('BBC World', 'https://example.com/bbc'))
        def item(ident, title, source):
            return dict(id=ident, title=title, source=source, checked_at=now, published_at=now,
                        breaking=True, region='US')
        previous = {'NPR National': [item('oldRoutine', 'Powerful Alaska earthquake prompts brief tsunami warning', 'NPR National')]}
        incoming = [item('major', 'Earthquake kills 200 people in Nepal', 'BBC World'),
                    item('repeat', 'Devastating Nepal quake causes widespread destruction', 'BBC World'),
                    item('court', 'Supreme Court strikes down federal law', 'BBC World')]
        state = {}
        with patch.object(api, 'NEWS_FEEDS', feeds), patch.object(api, 'NEWS', state), \
                patch.object(api, 'fetch_news', side_effect=[TimeoutError(), incoming]), patch.object(api.time, 'time', return_value=now):
            api.refresh_news(previous)
        self.assertEqual({item['id'] for item in state['items']}, {'major', 'court'})

    def test_mixed_sources_interleave_deduplicate_and_retain_failed_source_age(self):
        feeds = (('World', 'https://example.com/world'), ('Sport', 'https://example.com/sport'))
        def item(title, source, checked=990):
            return dict(title=title, source=source, checked_at=checked, breaking=False)
        previous = {'Sport': [item('Sport headline', 'Sport', 900)]}
        state = {}
        with patch.object(api, 'NEWS_FEEDS', feeds), patch.object(api, 'NEWS', state), patch.object(api.time, 'time', return_value=1000):
            with patch.object(api, 'fetch_news', side_effect=[[item('World headline', 'World'), item('World headline', 'World')], TimeoutError]):
                current = api.refresh_news(previous)
            self.assertEqual([x['title'] for x in state['items']], ['World headline', 'Sport headline'])
            self.assertEqual(state['items'][1]['checked_at'], 900)
            self.assertEqual(state['unavailable_sources'], ['Sport'])
            with patch.object(api, 'fetch_news', side_effect=TimeoutError), patch.object(api.time, 'time', return_value=5000):
                api.refresh_news(current)
            self.assertEqual(state['items'], [])

    def test_configured_news_is_broad(self):
        labels = ' '.join(label for label, _ in api.NEWS_FEEDS)
        for topic in ('National', 'Politics', 'US', 'Business', 'Science', 'Health', 'Culture', 'Sports', 'Ars'):
            self.assertIn(topic, labels)

    def test_pin_list_orders_us_before_international_then_importance_and_recency(self):
        source = ('NPR National', 'https://example.com/news')
        def item(ident, region, published):
            return dict(id=ident, title=ident, source=source[0], checked_at=1000,
                        breaking=True, region=region, published_at=published)
        incoming = [item('foreign', 'International', 999), item('usLower', 'US', 999),
                    item('usHigherOlder', 'US', 800), item('usHigherNewer', 'US', 900)]
        incoming[2]['breaking_priority'] = 3
        state = {}
        with patch.object(api, 'NEWS_FEEDS', (source,)), patch.object(api, 'NEWS', state), \
                patch.object(api, 'fetch_news', return_value=incoming), patch.object(api.time, 'time', return_value=1000):
            api.refresh_news({})
        self.assertEqual([item['id'] for item in state['items']], ['usHigherOlder', 'usLower', 'usHigherNewer', 'foreign'])


if __name__ == '__main__':
    unittest.main()
