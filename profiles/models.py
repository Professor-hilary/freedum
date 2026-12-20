from django.conf import settings
from django.db import models


class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )

    display_name = models.CharField(max_length=120)
    headline = models.CharField(max_length=180, blank=True)
    biography = models.TextField(blank=True)
    location = models.CharField(max_length=120, blank=True)
    website = models.URLField(max_length=300, blank=True)

    is_public = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_name"]
        verbose_name = "Contributor profile"
        verbose_name_plural = "Contributor profiles"

    def __str__(self):
        return self.display_name
