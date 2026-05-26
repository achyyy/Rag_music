"""
ASGI config for Harmonic Discovery Engine.
"""

import os
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'harmonic_engine.settings')
application = get_asgi_application()
