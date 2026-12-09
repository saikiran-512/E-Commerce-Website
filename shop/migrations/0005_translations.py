
import django.db.models.deletion
import parler.fields
import parler.models
from django.db import migrations, models


def copy_existing_data_to_english(apps, schema_editor):
    db_alias = schema_editor.connection.alias

    Category = apps.get_model('shop', 'Category')
    Product = apps.get_model('shop', 'Product')
    CategoryTranslation = apps.get_model('shop', 'CategoryTranslation')
    ProductTranslation = apps.get_model('shop', 'ProductTranslation')

    category_translations = [
        CategoryTranslation(
            language_code='en',
            master_id=category.pk,
            name=category.name,
            slug=category.slug,
        )
        for category in Category.objects.using(db_alias).all().iterator()
    ]

    product_translations = [
        ProductTranslation(
            language_code='en',
            master_id=product.pk,
            name=product.name,
            slug=product.slug,
            description=product.description,
        )
        for product in Product.objects.using(db_alias).all().iterator()
    ]

    CategoryTranslation.objects.using(db_alias).bulk_create(
        category_translations,
        batch_size=500,
    )

    ProductTranslation.objects.using(db_alias).bulk_create(
        product_translations,
        batch_size=500,
    )


def restore_existing_data(apps, schema_editor):
    db_alias = schema_editor.connection.alias

    Category = apps.get_model('shop', 'Category')
    Product = apps.get_model('shop', 'Product')
    CategoryTranslation = apps.get_model('shop', 'CategoryTranslation')
    ProductTranslation = apps.get_model('shop', 'ProductTranslation')

    # Prevent rollback from silently deleting Telugu translations.
    if CategoryTranslation.objects.using(db_alias).exclude(language_code='en').exists():
        raise RuntimeError('Cannot reverse: non-English category translations exist.')

    if ProductTranslation.objects.using(db_alias).exclude(language_code='en').exists():
        raise RuntimeError('Cannot reverse: non-English product translations exist.')

    for category in Category.objects.using(db_alias).all().iterator():
        translation = CategoryTranslation.objects.using(db_alias).get(
            master_id=category.pk,
            language_code='en',
        )
        category.name = translation.name
        category.slug = translation.slug
        category.save(using=db_alias, update_fields=['name', 'slug'])

    for product in Product.objects.using(db_alias).all().iterator():
        translation = ProductTranslation.objects.using(db_alias).get(
            master_id=product.pk,
            language_code='en',
        )
        product.name = translation.name
        product.slug = translation.slug
        product.description = translation.description
        product.save(
            using=db_alias,
            update_fields=['name', 'slug', 'description'],
        )


class Migration(migrations.Migration):

    dependencies = [
        ('shop', '0004_remove_product_category_alter_product_categories'),
    ]

    operations = [
        migrations.CreateModel(
            name='CategoryTranslation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('language_code', models.CharField(db_index=True, max_length=15, verbose_name='Language')),
                ('name', models.CharField(max_length=200)),
                ('slug', models.SlugField(max_length=200, unique=True)),
            ],
            options={
                'verbose_name': 'category Translation',
                'db_table': 'shop_category_translation',
                'db_tablespace': '',
                'managed': True,
                'default_permissions': (),
            },
            bases=(parler.models.TranslatedFieldsModelMixin, models.Model),
        ),
        migrations.CreateModel(
            name='ProductTranslation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('language_code', models.CharField(db_index=True, max_length=15, verbose_name='Language')),
                ('name', models.CharField(max_length=200)),
                ('slug', models.SlugField(max_length=200)),
                ('description', models.TextField(blank=True)),
            ],
            options={
                'verbose_name': 'product Translation',
                'db_table': 'shop_product_translation',
                'db_tablespace': '',
                'managed': True,
                'default_permissions': (),
            },
            bases=(parler.models.TranslatedFieldsModelMixin, models.Model),
        ),
        migrations.AlterModelOptions(
            name='category',
            options={'verbose_name': 'category', 'verbose_name_plural': 'categories'},
        ),
        migrations.AlterModelOptions(
            name='product',
            options={},
        ),
        migrations.RemoveIndex(
            model_name='category',
            name='shop_catego_name_289c7e_idx',
        ),
        migrations.RemoveIndex(
            model_name='product',
            name='shop_produc_id_f21274_idx',
        ),
        migrations.RemoveIndex(
            model_name='product',
            name='shop_produc_name_a2070e_idx',
        ),
        migrations.AddField(
            model_name='categorytranslation',
            name='master',
            field=models.ForeignKey(
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='translations',
                to='shop.category',
            ),
        ),
        migrations.AddField(
            model_name='producttranslation',
            name='master',
            field=models.ForeignKey(
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='translations',
                to='shop.product',
            ),
        ),
        migrations.AddConstraint(
            model_name='categorytranslation',
            constraint=models.UniqueConstraint(
                fields=('language_code', 'master'),
                name='shop_category_translation_uniq_lang',
            ),
        ),
        migrations.AddConstraint(
            model_name='producttranslation',
            constraint=models.UniqueConstraint(
                fields=('language_code', 'master'),
                name='shop_product_translation_uniq_lang',
            ),
        ),
        migrations.RunPython(
            copy_existing_data_to_english,
            restore_existing_data,
        ),
        migrations.RemoveField(
            model_name='category',
            name='name',
        ),
        migrations.RemoveField(
            model_name='category',
            name='slug',
        ),
        migrations.RemoveField(
            model_name='product',
            name='description',
        ),
        migrations.RemoveField(
            model_name='product',
            name='name',
        ),
        migrations.RemoveField(
            model_name='product',
            name='slug',
        ),
        migrations.AlterField(
            model_name='categorytranslation',
            name='master',
            field=parler.fields.TranslationsForeignKey(
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='translations',
                to='shop.category',
            ),
        ),
        migrations.AlterField(
            model_name='producttranslation',
            name='master',
            field=parler.fields.TranslationsForeignKey(
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='translations',
                to='shop.product',
            ),
        ),
    ]
