from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("downloader", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="download",
            name="file_path",
            field=models.CharField(
                blank=True,
                help_text="Chemin relatif au répertoire MEDIA_ROOT",
                max_length=512,
            ),
        ),
        migrations.AlterField(
            model_name="download",
            name="quality",
            field=models.CharField(
                blank=True,
                help_text="Qualité de la vidéo/audio",
                max_length=40,
            ),
        ),
        migrations.AddIndex(
            model_name="download",
            index=models.Index(
                fields=["user", "-created_at"], name="download_user_created_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="download",
            index=models.Index(fields=["video_id"], name="download_video_id_idx"),
        ),
        migrations.AddIndex(
            model_name="searchhistory",
            index=models.Index(
                fields=["user", "-created_at"], name="search_user_created_idx"
            ),
        ),
    ]
