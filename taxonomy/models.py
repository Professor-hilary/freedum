from django.db import models


class EditorialDivision(models.Model):
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=160, unique=True)
    description = models.TextField(blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "name"]
        indexes = [
            models.Index(
                fields=["is_active", "display_order"],
                name="tax_div_active_order_idx",
            ),
        ]

    def __str__(self):
        return self.name


class Category(models.Model):
    division = models.ForeignKey(
        EditorialDivision,
        on_delete=models.PROTECT,
        related_name="categories",
    )
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=160)
    description = models.TextField(blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["division__display_order", "display_order", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["division", "slug"],
                name="uniq_tax_cat_div_slug",
            ),
        ]
        indexes = [
            models.Index(
                fields=["division", "is_active", "display_order"],
                name="tax_cat_div_active_order_idx",
            ),
        ]

    def __str__(self):
        return f"{self.division.name} / {self.name}"


class Tag(models.Model):
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name



class NotebookFaculty(models.Model):
    name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=170, unique=True)
    description = models.TextField(blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "name"]
        indexes = [
            models.Index(
                fields=["is_active", "display_order"],
                name="nb_fac_active_order_idx",
            ),
        ]

    def __str__(self):
        return self.name

