"""
Contexte personnalisé pour l'application downloader.
"""
from django.conf import settings


def site_info(request):
    """
    Ajoute des informations sur le site dans le contexte de tous les modèles.
    """
    return {
        'SITE_NAME': getattr(settings, 'SITE_NAME', 'LiteDL'),
        'SITE_DESCRIPTION': getattr(settings, 'SITE_DESCRIPTION', ''),
        'SITE_URL': getattr(settings, 'SITE_URL', ''),
    }
