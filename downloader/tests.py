from django.test import TestCase, Client
from django.urls import reverse
from unittest.mock import patch, MagicMock

class DownloaderTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_home_page_status(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'LiteDL')

    def test_about_page_status(self):
        response = self.client.get(reverse('about'))
        self.assertEqual(response.status_code, 200)

    @patch('downloader.views.YouTube')
    def test_get_video_info_ajax(self, mock_youtube):
        # Mocking YouTube object
        mock_yt = MagicMock()
        mock_yt.title = "Test Video"
        mock_yt.thumbnail_url = "http://example.com/thumb.jpg"
        mock_yt.length = 120
        mock_yt.author = "Test Channel"

        mock_stream = MagicMock()
        mock_stream.itag = 22
        mock_stream.resolution = "720p"
        mock_stream.filesize = 1024 * 1024

        mock_yt.streams.filter.return_value.order_by.return_value.desc.return_value = [mock_stream]
        mock_youtube.return_value = mock_yt

        response = self.client.post(reverse('get_video_info'), {
            'video_url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['title'], "Test Video")
        self.assertEqual(data['channel'], "Test Channel")
