from django.contrib import admin
from .models import Category, Product


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = [
        'name',
        'category_list',
        'slug',
        'price',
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

    list_editable = ['price', 'available']

    prepopulated_fields = {'slug': ('name',)}

    filter_horizontal = ['categories']

    @admin.display(description='Categories')
    def category_list(self, obj):
        return ', '.join(
            category.name for category in obj.categories.all()
        )