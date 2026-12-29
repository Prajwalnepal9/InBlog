import base64
import hashlib
import hmac

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model


def _fernet_key():
    if settings.EMAIL_DATA_KEY:
        return settings.EMAIL_DATA_KEY.encode("ascii")
    digest = hashlib.sha256(
        f"InBlog email encryption:{settings.SECRET_KEY}".encode("utf-8")
    ).digest()
    return base64.urlsafe_b64encode(digest)


def _fernet():
    return Fernet(_fernet_key())


def _lookup_key():
    raw_key = base64.urlsafe_b64decode(_fernet_key())
    return hmac.new(raw_key, b"inblog-email-lookup-v1", hashlib.sha256).digest()


def normalize_email(email):
    return email.strip().casefold()


def email_lookup_hash(email):
    normalized = normalize_email(email).encode("utf-8")
    return hmac.new(_lookup_key(), normalized, hashlib.sha256).hexdigest()


def encrypt_email(email):
    return _fernet().encrypt(email.strip().encode("utf-8")).decode("ascii")


def decrypt_email(encrypted_email):
    return _fernet().decrypt(encrypted_email.encode("ascii")).decode("utf-8")


def find_user_by_email(email):
    from .models import AccountEmail

    user_ids = list(
        AccountEmail.objects.filter(email_hash=email_lookup_hash(email))
        .values_list("user_id", flat=True)[:2]
    )
    if len(user_ids) != 1:
        return None
    return get_user_model().objects.get(pk=user_ids[0])


def get_account_email(user):
    from .models import AccountEmail

    protected_email = AccountEmail.objects.get(user=user)
    return decrypt_email(protected_email.encrypted_email)
