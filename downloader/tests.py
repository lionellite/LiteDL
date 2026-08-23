from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from LiteDL.views import HomeView, InvalidYouTubeURL

from .models import Download, DownloadJob, DownloadLimit

User = get_user_model()


class YouTubeURLTests(TestCase):
    def test_extracts_supported_video_urls(self):
        valid_urls = (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ?t=10",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
            "https://youtube.com/embed/dQw4w9WgXcQ",
        )
        for url in valid_urls:
            with self.subTest(url=url):
                self.assertEqual(HomeView._extract_video_id(url), "dQw4w9WgXcQ")

    def test_rejects_non_youtube_and_malformed_urls(self):
        invalid_urls = (
            "https://example.com/watch?v=dQw4w9WgXcQ",
            "javascript:alert(1)",
            "https://www.youtube.com/watch?v=too-short",
            "https://www.youtube.com/playlist?list=abc",
        )
        for url in invalid_urls:
            with self.subTest(url=url), self.assertRaises(InvalidYouTubeURL):
                HomeView._extract_video_id(url)


class YouTubeInfoTests(TestCase):
    @patch("LiteDL.views.YoutubeDL")
    def test_normalizes_metadata_and_formats(self, youtube_dl):
        extractor = MagicMock()
        extractor.extract_info.return_value = {
            "id": "dQw4w9WgXcQ",
            "title": "Test vidéo",
            "duration": 125,
            "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
            "uploader": "LiteDL",
            "formats": [
                {
                    "format_id": "18",
                    "ext": "mp4",
                    "resolution": "360p",
                    "height": 360,
                    "vcodec": "avc1",
                    "acodec": "mp4a",
                    "filesize": 1000,
                },
                {
                    "format_id": "140",
                    "ext": "m4a",
                    "vcodec": "none",
                    "acodec": "mp4a",
                    "abr": 128,
                    "filesize": 500,
                },
            ],
        }
        youtube_dl.return_value.__enter__.return_value = extractor

        info = HomeView._extract_video_info("https://youtu.be/dQw4w9WgXcQ")

        self.assertEqual(info["id"], "dQw4w9WgXcQ")
        self.assertEqual(info["video_formats"][0]["format_id"], "18")
        self.assertEqual(info["audio_formats"][0]["format_id"], "140")
        extractor.extract_info.assert_called_once_with(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ", download=False
        )


class DownloadLimitTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="tester", password="pass")

    def test_reserves_until_daily_limit(self):
        limit = DownloadLimit.objects.create(
            user=self.user, daily_limit=1, monthly_limit=10
        )

        self.assertTrue(limit.reserve_download())
        self.assertFalse(limit.reserve_download())
        limit.refresh_from_db()
        self.assertEqual(limit.current_daily_count, 1)
        self.assertEqual(limit.current_monthly_count, 1)

    def test_releases_failed_reservation(self):
        limit = DownloadLimit.objects.create(
            user=self.user, daily_limit=2, monthly_limit=10
        )

        self.assertTrue(limit.reserve_download())
        self.assertTrue(limit.release_download())
        limit.refresh_from_db()
        self.assertEqual(limit.current_daily_count, 0)
        self.assertEqual(limit.current_monthly_count, 0)


class DownloadRequestValidationTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username="tester", password="pass")

    @patch.object(HomeView, "_download_with_ytdlp")
    @patch.object(HomeView, "_check_download_limits")
    @patch.object(HomeView, "_extract_video_info")
    def test_invalid_format_does_not_reserve_quota(
        self, extract_info, check_limits, download
    ):
        extract_info.return_value = {
            "id": "dQw4w9WgXcQ",
            "title": "Test",
            "video_formats": [{"format_id": "18"}],
            "audio_formats": [{"format_id": "140"}],
        }
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("home"),
            {
                "action": "download",
                "url": "https://youtu.be/dQw4w9WgXcQ",
                "format_id": "140",
                "download_type": Download.VIDEO,
            },
        )

        self.assertEqual(response.status_code, 302)
        check_limits.assert_not_called()
        download.assert_not_called()

    @patch("LiteDL.views.HomeView._extract_video_info")
    @override_settings(ASYNC_DOWNLOADS=True)
    def test_async_mode_requires_authentication(self, extract_info):
        extract_info.return_value = {
            "id": "dQw4w9WgXcQ",
            "title": "Test",
            "video_formats": [{"format_id": "18"}],
            "audio_formats": [],
        }

        response = self.client.post(
            reverse("home"),
            {
                "action": "download",
                "url": "https://youtu.be/dQw4w9WgXcQ",
                "format_id": "18",
                "download_type": Download.VIDEO,
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    @patch.object(HomeView, "_release_download_limit")
    @patch.object(HomeView, "_download_with_ytdlp", side_effect=RuntimeError("network"))
    @patch.object(HomeView, "_check_download_limits", return_value=True)
    @patch.object(HomeView, "_extract_video_info")
    def test_failed_download_releases_quota(
        self, extract_info, check_limits, download, release_limit
    ):
        extract_info.return_value = {
            "id": "dQw4w9WgXcQ",
            "title": "Test",
            "video_formats": [{"format_id": "18"}],
            "audio_formats": [],
        }
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("home"),
            {
                "action": "download",
                "url": "https://youtu.be/dQw4w9WgXcQ",
                "format_id": "18",
                "download_type": Download.VIDEO,
            },
        )

        self.assertEqual(response.status_code, 302)
        check_limits.assert_called_once_with(self.user)
        download.assert_called_once()
        release_limit.assert_called_once_with(self.user)


class DownloadJobTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="worker-user", password="pass")

    @patch("LiteDL.views.HomeView._extract_video_info")
    @patch("LiteDL.views.HomeView._download_with_ytdlp")
    def test_worker_completes_job_and_creates_download(self, download, extract_info):
        extract_info.return_value = {
            "id": "dQw4w9WgXcQ",
            "title": "Worker test",
            "video_formats": [{"format_id": "18"}],
            "audio_formats": [],
        }
        with TemporaryDirectory() as temp_dir, override_settings(MEDIA_ROOT=temp_dir):
            output_dir = Path(temp_dir) / "downloads"
            output_dir.mkdir()
            output = output_dir / "worker-test.mp4"
            output.write_bytes(b"video")
            download.return_value = output
            job = DownloadJob.objects.create(
                user=self.user,
                url="https://youtu.be/dQw4w9WgXcQ",
                format_id="18",
                download_type=Download.VIDEO,
                quota_reserved=False,
            )

            call_command("process_downloads", once=True)

            job.refresh_from_db()
            self.assertEqual(job.status, DownloadJob.SUCCEEDED)
            self.assertIsNotNone(job.download_id)
            self.assertTrue(Download.objects.filter(pk=job.download_id).exists())

    @patch("LiteDL.views.HomeView._extract_video_info")
    @patch(
        "LiteDL.views.HomeView._download_with_ytdlp", side_effect=RuntimeError("failed")
    )
    def test_worker_releases_quota_on_failure(self, download, extract_info):
        extract_info.return_value = {
            "id": "dQw4w9WgXcQ",
            "title": "Worker failure",
            "video_formats": [{"format_id": "18"}],
            "audio_formats": [],
        }
        limit = DownloadLimit.objects.create(
            user=self.user, daily_limit=2, monthly_limit=10
        )
        self.assertTrue(limit.reserve_download())
        job = DownloadJob.objects.create(
            user=self.user,
            url="https://youtu.be/dQw4w9WgXcQ",
            format_id="18",
            download_type=Download.VIDEO,
            quota_reserved=True,
        )

        call_command("process_downloads", once=True)

        job.refresh_from_db()
        limit.refresh_from_db()
        self.assertEqual(job.status, DownloadJob.FAILED)
        self.assertFalse(job.quota_reserved)
        self.assertEqual(limit.current_daily_count, 0)
        self.assertEqual(limit.current_monthly_count, 0)


class ViewAndFileSafetyTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username="tester", password="pass")

    def test_home_is_renderable(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Télécharger une vidéo")

    def test_history_requires_login(self):
        response = self.client.get(reverse("download_history"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_delete_download_cannot_escape_media_root(self):
        with TemporaryDirectory() as temp_dir:
            outside = Path(temp_dir).parent / "litedl-outside-test.txt"
            outside.write_text("must remain", encoding="utf-8")
            with override_settings(MEDIA_ROOT=temp_dir):
                download = Download.objects.create(
                    user=self.user,
                    video_id="dQw4w9WgXcQ",
                    title="Test",
                    file_path="../litedl-outside-test.txt",
                )
                self.client.force_login(self.user)
                response = self.client.post(
                    reverse("delete_download", args=[download.pk])
                )

            self.assertEqual(response.status_code, 400)
            self.assertTrue(outside.exists())
            self.assertTrue(Download.objects.filter(pk=download.pk).exists())
            outside.unlink()
