from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from hashlib import sha256


def prepare_published_photos(place_id, using, *, gallery_id=None):
    """Read committed files, never the candidate payload or an obsolete gallery row."""
    from catalog.models import Place, PlacePhoto
    from catalog.services.content_quality import published_place_queryset
    from catalog.services.responsive_images import generate_variants

    def prepare():
        places = published_place_queryset(Place.objects.using(using).filter(pk=place_id))
        gallery = PlacePhoto.objects.using(using).filter(place__in=places).only('image')
        if gallery_id is not None:
            gallery = gallery.filter(pk=gallery_id)
        else:
            # Moderation uses queryset updates, bypassing photo save signals.
            for place in places.only('photo', 'cover_photo'):
                for image in (place.photo, place.cover_photo):
                    if image:
                        generate_variants(image)
        for item in gallery:
            generate_variants(item.image)

    transaction.on_commit(prepare, using=using, robust=True)


def gallery_key(row):
    return f"saved:{row['id']}" if row['id'] is not None else 'candidate:' + sha256(row['image'].encode()).hexdigest()


def validate_gallery_order(order, saved_ids, deleted_ids, new_count, candidate_keys=()):
    if order is None:
        return
    expected = {f'saved:{pk}' for pk in saved_ids if str(pk) not in set(map(str, deleted_ids))}
    expected.update(key for key in candidate_keys if key not in deleted_ids)
    expected.update(f'new:{index}' for index in range(new_count))
    if not isinstance(order, list) or any(not isinstance(key, str) for key in order) or len(order) != len(expected) or set(order) != expected:
        raise ValidationError(_('Порядок фотографий изменился. Проверьте галерею и повторите сохранение.'))


def apply_gallery_order(place, form):
    order = form.cleaned_data.get('gallery_order')
    if order is None:
        return
    photos = list(place.gallery.order_by('pk'))
    previous = set(form.photo_gallery_ids)
    new = [photo for photo in photos if photo.pk not in previous]
    mapping = {f'saved:{photo.pk}': photo for photo in photos if photo.pk in previous}
    mapping.update({f'new:{index}': photo for index, photo in enumerate(new)})
    for index, key in enumerate(order):
        photo = mapping[key]
        photo.order = index
    if photos:
        type(photos[0]).objects.bulk_update(photos, ['order'])
