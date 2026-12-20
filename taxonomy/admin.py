from django.contrib import admin

from .models import Category, EditorialDivision, Tag


@admin.register(EditorialDivision)
class EditorialDivisionAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "display_order", "is_active")
    list_editable = ("display_order", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    ordering = ("display_order", "name")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "division", "slug", "display_order", "is_active")
    list_editable = ("display_order", "is_active")
    list_filter = ("division", "is_active")
    search_fields = ("name", "slug", "division__name")
    prepopulated_fields = {"slug": ("name",)}
    ordering = ("division__display_order", "display_order", "name")


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_active")
    list_editable = ("is_active",)
    list_filter = ("is_active",)
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
