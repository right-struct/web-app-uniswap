from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('main', '0006_item_subcategory_condition'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AddField(model_name='item', name='wishlisted_by', field=models.ManyToManyField(blank=True, related_name='wishlisted_items', to=settings.AUTH_USER_MODEL)),
        migrations.AddIndex(model_name='item', index=models.Index(fields=['is_available', '-created_at'], name='item_avail_created_idx')),
        migrations.AddIndex(model_name='item', index=models.Index(fields=['category', 'subcategory'], name='item_category_subcat_idx')),
        migrations.AddIndex(model_name='item', index=models.Index(fields=['condition'], name='item_condition_idx')),
    ]
