from django import forms

class VideoDownloadForm(forms.Form):
    video_url = forms.URLField(
        label="URL de la vidéo",
        widget=forms.URLInput(attrs={
            'placeholder': 'https://www.youtube.com/watch?v=...',
            'class': 'form-control-lg'
        })
    )
    quality = forms.ChoiceField(
        label="Qualité",
        choices=[
            ('highest', 'Meilleure qualité'),
            ('720p', '720p'),
            ('480p', '480p'),
            ('360p', '360p'),
        ],
        initial='highest',
        required=False
    )
    format = forms.ChoiceField(
        label="Format",
        choices=[
            ('mp4', 'Vidéo (MP4)'),
            ('mp3', 'Audio (MP3)'),
        ],
        initial='mp4',
        required=False
    )
