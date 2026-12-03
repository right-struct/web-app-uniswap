from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('main', '0005_item_image_item_listing_type_item_price')]
    operations = [
        migrations.AddField(model_name='item', name='subcategory', field=models.CharField(blank=True, max_length=50, null=True)),
        migrations.AddField(model_name='item', name='condition', field=models.CharField(blank=True, choices=[('new', 'New'), ('used', 'Used')], max_length=10, null=True)),
    ]
