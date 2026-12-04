from django.db import migrations


def copy_product_categories(apps, schema_editor):
    Product = apps.get_model('shop', 'Product')

    db_alias = schema_editor.connection.alias
    Through = Product.categories.through

    relationships = [
        Through(
            product_id=product_id,
            category_id=category_id
        )
        for product_id, category_id
        in Product.objects.using(db_alias).values_list(
            'id', 'category_id'
        ).iterator()
    ]

    Through.objects.using(db_alias).bulk_create(
        relationships,
        batch_size=1000,
        ignore_conflicts=True
    )


class Migration(migrations.Migration):

    dependencies = [
        ('shop', '0002_product_categories'),
    ]

    operations = [
        migrations.RunPython(
            copy_product_categories,
            migrations.RunPython.noop
        ),
    ]