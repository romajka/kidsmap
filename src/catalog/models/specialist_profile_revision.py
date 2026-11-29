"""Private edits to a published specialist profile."""
from uuid import uuid4

from django.conf import settings
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from catalog.private_storage import specialist_private_storage


def revision_photo_path(instance, filename):
    return f'specialist-profile-revisions/{uuid4().hex}.webp'


class SpecialistProfileRevision(models.Model):
    specialist = models.OneToOneField(
        'catalog.Specialist', on_delete=models.CASCADE, related_name='profile_revision',
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    base_updated_at = models.DateTimeField()
    version = models.PositiveIntegerField(default=0)
    payload = models.JSONField(default=dict)
    photo = models.FileField(storage=specialist_private_storage, upload_to=revision_photo_path, blank=True)
    portrait_only = models.BooleanField(default=False)
    submitted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    moderation_note = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)


@receiver(post_delete, sender=SpecialistProfileRevision)
def delete_revision_portrait(sender, instance, using, **kwargs):
    if instance.photo:
        storage, name = instance.photo.storage, instance.photo.name
        transaction.on_commit(lambda: storage.delete(name), using=using, robust=True)
