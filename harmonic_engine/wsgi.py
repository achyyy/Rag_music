"""
WSGI config for Harmonic Discovery Engine.
"""

import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'harmonic_engine.settings')
application = get_wsgi_application()
