import base64
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from PIL import Image

spec = importlib.util.spec_from_file_location('image_api', Path(__file__).resolve().parents[1] / 'server/server.py')
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


class NewsImagesTests(unittest.TestCase):
    def png(self, size=(240, 160)):
        output = io.BytesIO()
        Image.new('RGB', size, '#7799aa').save(output, format='PNG')
        return output.getvalue()

    def test_feed_thumbnail_and_html_photo_selection_excludes_tracking(self):
        item = ET.fromstring('''<item xmlns:media="http://search.yahoo.com/mrss/">
            <media:thumbnail url="https://evil.example/pic.jpg"/>
            <media:thumbnail url="https://ichef.bbci.co.uk/news/pic.jpg"/></item>''')
        self.assertEqual(api.rss_image_url(item), 'https://ichef.bbci.co.uk/news/pic.jpg')
        item = ET.fromstring('''<item><description><![CDATA[
            <img src="https://media.npr.org/include/images/tracking/npr-rss-pixel.png">
            <img src="https://npr.brightspotcdn.com/dims3/default/resize/5650x3767!/quality/85/photo.jpg">
            ]]></description></item>''')
        self.assertEqual(api.rss_image_url(item), 'https://npr.brightspotcdn.com/dims3/default/resize/240x160/quality/65/photo.jpg')

    def test_new_publisher_images_are_bounded_to_known_hosts(self):
        for host in ('media-cldnry.s-nbcnews.com', 'static01.nyt.com', 'assets2.cbsnewsstatic.com', 'i.guim.co.uk'):
            self.assertTrue(api.trusted_image_url(f'https://{host}/image.jpg'))
            self.assertFalse(api.trusted_image_url(f'https://{host}.example.com/image.jpg'))
        cbs = ET.fromstring('<item><image>https://assets2.cbsnewsstatic.com/photo.jpg</image></item>')
        self.assertEqual(api.rss_image_url(cbs), 'https://assets2.cbsnewsstatic.com/photo.jpg')
        guardian = ET.fromstring('''<item xmlns:media="http://search.yahoo.com/mrss/">
            <media:content width="140" url="https://i.guim.co.uk/small.jpg"/>
            <media:content width="460" url="https://i.guim.co.uk/photo.jpg"/></item>''')
        self.assertEqual(api.rss_image_url(guardian), 'https://i.guim.co.uk/photo.jpg')

    def test_reject_untrusted_urls_and_redirects(self):
        for url in ('http://ichef.bbci.co.uk/pic.jpg', 'https://127.0.0.1/pic.jpg',
                    'https://ichef.bbci.co.uk.evil.example/pic.jpg', 'https://user:pass@ichef.bbci.co.uk/pic.jpg',
                    'https://ichef.bbci.co.uk:8768/pic.jpg', 'https://ichef.bbci.co.uk:invalid/pic.jpg',
                    'https://media.npr.org/include/images/tracking/pixel.png'):
            self.assertFalse(api.trusted_image_url(url), url)
        with self.assertRaises(ValueError):
            api.ImageRedirects().redirect_request(None, None, 302, '', {}, 'http://127.0.0.1/secret')

    def test_verified_raster_becomes_small_jpeg_and_nonimages_fail(self):
        data = api.thumbnail_jpeg(self.png())
        decoded = base64.b64decode(data.split(',', 1)[1])
        self.assertLessEqual(len(decoded), 6000)
        with Image.open(io.BytesIO(decoded)) as image:
            self.assertEqual(image.format, 'JPEG')
            self.assertEqual(image.size, (160, 100))
            self.assertFalse(image.getexif())
        original = io.BytesIO()
        exif = Image.Exif()
        exif[315] = 'Original metadata'
        Image.new('RGB', (240, 160), '#7799aa').save(original, format='JPEG', exif=exif, icc_profile=b'original-profile')
        clean = api.thumbnail_jpeg(original.getvalue())
        with Image.open(io.BytesIO(base64.b64decode(clean.split(',', 1)[1]))) as image:
            self.assertFalse(image.getexif())
            self.assertNotIn('icc_profile', image.info)
        for body in (b'MZ executable masquerading as jpg', self.png((1, 1))):
            with self.assertRaises(Exception):
                api.thumbnail_jpeg(body)

    def test_cached_success_and_failure_do_not_repeat_downloads(self):
        item = {'image_url': 'https://ichef.bbci.co.uk/news/test.jpg'}
        with patch.object(api, 'IMAGE_CACHE', {}), patch.object(api, 'read_image_asset', return_value=self.png()) as fetch:
            self.assertTrue(api.story_thumbnail(item))
            self.assertTrue(api.story_thumbnail(item))
            self.assertEqual(fetch.call_count, 1)
        with patch.object(api, 'IMAGE_CACHE', {}), patch.object(api, 'read_image_asset', side_effect=TimeoutError) as fetch:
            self.assertEqual(api.story_thumbnail(item), '')
            self.assertEqual(api.story_thumbnail(item), '')
            self.assertEqual(fetch.call_count, 1)

    def test_official_quake_map_and_missing_map_fallback(self):
        item = {'source': 'USGS Earthquakes', 'id': 'usgs:ci12345'}
        detail = {'properties': {'products': {'shakemap': [{'contents': {'download/pin-thumbnail.png':
            {'url': 'https://earthquake.usgs.gov/pdl/products/map.png'}}}]}}}
        with patch.object(api, 'IMAGE_CACHE', {}), patch.object(api, 'read_image_asset', side_effect=[json.dumps(detail).encode(), self.png()]):
            self.assertTrue(api.story_thumbnail(item).startswith('data:image/jpeg;base64,'))
        with patch.object(api, 'IMAGE_CACHE', {}), patch.object(api, 'read_image_asset', return_value=b'{"properties":{}}'):
            self.assertEqual(api.story_thumbnail(item), '')

    def test_image_budget_preserves_all_headlines_and_breaking_fields(self):
        items = [dict(id=str(index), title='A story', breaking=True, image_url='https://ichef.bbci.co.uk/news/'+str(index)) for index in range(200)]
        with patch.object(api, 'story_thumbnail', return_value='x'*8000):
            result = api.add_news_images(items)
        self.assertEqual(len(result), 200)
        self.assertTrue(all(item['breaking'] for item in result))
        self.assertLessEqual(sum(len(item.get('image', '')) for item in result), 350_000)
        self.assertLess(len(json.dumps(result)), 1_000_000)


if __name__ == '__main__':
    unittest.main()
