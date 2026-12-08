"""Explicit account-to-member assignments; never infer ownership from names."""
import json
from functools import lru_cache
from pathlib import Path
from django.conf import settings


@lru_cache(maxsize=1)
def assignments():
    return json.loads(Path(__file__).with_name('escala_usuarios.json').read_text(encoding='utf-8'))


def owner_id(user):
    if not user.is_authenticated:
        return None
    configured = getattr(settings, 'SCHEDULE_USER_LINKS', None)
    links = configured if configured is not None else (assignments() if getattr(settings, 'PORTAL_PREVIEW', False) else {})
    return links.get(str(user.pk))


def can_manage(user, shift):
    return user.is_authenticated and (user.is_superuser or (
        owner_id(user) is not None and shift.integrante_id == owner_id(user)))
