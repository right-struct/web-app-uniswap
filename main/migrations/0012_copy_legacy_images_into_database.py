import mimetypes
from django.db import migrations


def copy_remaining_files(apps, schema_editor):
    Item = apps.get_model('main', 'Item')
    ItemImage = apps.get_model('main', 'ItemImage')
    db = schema_editor.connection.alias
    image_field = ItemImage._meta.get_field('image')
    item_field = Item._meta.get_field('image')

    for photo in ItemImage.objects.using(db).filter(image_data__isnull=True).exclude(image='').iterator():
        try:
            with image_field.storage.open(photo.image.name, 'rb') as stream:
                photo.image_data = stream.read()
            photo.image_mime_type = mimetypes.guess_type(photo.image.name)[0] or 'application/octet-stream'
            photo.save(using=db, update_fields=['image_data', 'image_mime_type'])
        except (OSError, ValueError):
            continue

    for item in Item.objects.using(db).exclude(image='').iterator():
        if ItemImage.objects.using(db).filter(item_id=item.pk, image_data__isnull=False).exists():
            continue
        try:
            with item_field.storage.open(item.image.name, 'rb') as stream:
                data = stream.read()
            mime = mimetypes.guess_type(item.image.name)[0] or 'application/octet-stream'
            ItemImage.objects.using(db).create(item_id=item.pk, image_data=data, image_mime_type=mime, position=0, is_primary=True)
            item.image = ''
            item.save(using=db, update_fields=['image'])
        except (OSError, ValueError):
            continue


class Migration(migrations.Migration):
    dependencies = [('main', '0011_itemimage_image_data_itemimage_image_mime_type_and_more')]
    operations = [migrations.RunPython(copy_remaining_files, migrations.RunPython.noop)]
