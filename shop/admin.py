from django.contrib import admin
from parler.admin import TranslatableAdmin
from .models import Category, Product


@admin.register(Category)
class CategoryAdmin(TranslatableAdmin):
    list_display = ['name', 'slug']

    def get_prepopulated_fields(self, request, obj = None):
        return {'slug': ('name',)}

@admin.register(Product)
class ProductAdmin(TranslatableAdmin):
    list_display = [
        'name',
        'category_list',
        'slug',
        'price',
        'stock',
        'available',
        'created',
        'updated',
    ]

    list_filter = [
        'available',
        'created',
        'updated',
        'categories',
    ]

    list_editable = ['price', 'stock', 'available']

    filter_horizontal = ['categories']

    def get_prepopulated_fields(self, request, obj = None):
        return {'slug': ('name',)}

    @admin.display(description='Categories')
    def category_list(self, obj):
        return ', '.join(
            category.name for category in obj.categories.all()
        )