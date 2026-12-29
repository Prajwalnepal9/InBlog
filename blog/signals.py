from django.contrib.auth import get_user_model
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .email_security import email_lookup_hash, encrypt_email
from .models import AccountEmail

User = get_user_model()


@receiver(pre_save, sender=User)
def protect_user_email(sender, instance, update_fields=None, **kwargs):
    if update_fields is not None and "email" not in update_fields:
        return
    email = instance.email.strip()
    if not email:
        return

    instance._protected_email_values = {
        "email_hash": email_lookup_hash(email),
        "encrypted_email": encrypt_email(email),
    }
    instance.email = ""


@receiver(post_save, sender=User)
def save_protected_user_email(sender, instance, **kwargs):
    values = getattr(instance, "_protected_email_values", None)
    if values is None:
        return
    AccountEmail.objects.update_or_create(user=instance, defaults=values)
    del instance._protected_email_values
