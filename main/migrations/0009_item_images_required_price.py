from decimal import Decimal
from django.db import migrations, models
import django.db.models.deletion
from django.conf import settings

def migrate_legacy(apps, schema_editor):
    Item = apps.get_model('main', 'Item')
    ItemImage = apps.get_model('main', 'ItemImage') if 'ItemImage' in apps.get_models() else None
    Item.objects.filter(price__isnull=True).update(price=Decimal('0.00'))

class Migration(migrations.Migration):
    dependencies = [('main', '0008_alter_item_category')]
    operations = [
        migrations.RunPython(migrate_legacy, migrations.RunPython.noop),
        migrations.AlterField(model_name='item', name='price', field=models.DecimalField(max_digits=12, decimal_places=2)),
        migrations.CreateModel(name='ItemImage', fields=[('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')), ('image', models.ImageField(upload_to='items/%Y/%m/')), ('position', models.PositiveSmallIntegerField(default=0)), ('is_primary', models.BooleanField(default=False)), ('item', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='images', to='main.item'))], options={'ordering': ['position', 'id']}),
    ]
