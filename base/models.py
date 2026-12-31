from django.db import models
from django.contrib.auth.models import AbstractUser
from cloudinary.models import CloudinaryField
from taxonomy.models import NotebookFaculty


class User(AbstractUser):
    name = models.CharField(max_length=50, null=True)
    email = models.EmailField(max_length=50, null=True, unique=True)
    bio = models.TextField(max_length=250, null=True)

    # avatar = models.ImageField(null=True, default='static/defaults/profile.png')
    avatar = CloudinaryField(
        "avatar", folder="profiles/", null=True, default="static/defaults/profile.png"
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]


def get_default_notebook_faculty():
    return NotebookFaculty.objects.only("pk").get(slug="interdisciplinary-studies").pk


class Topic(models.Model):
    faculty = models.ForeignKey(
        NotebookFaculty,
        on_delete=models.PROTECT,
        related_name="topics",
        default=get_default_notebook_faculty,
    )
    name = models.CharField(max_length=200)

    def __str__(self):
        return self.name


class Room(models.Model):
    host = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    topic = models.ForeignKey(Topic, on_delete=models.SET_NULL, null=True)
    name = models.CharField(max_length=200)
    description = models.TextField(null=True, blank=True)
    participants = models.ManyToManyField(User, related_name="participants", blank=True)
    updated = models.DateTimeField(auto_now=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-updated", "-created"]

    def __str__(self):
        return self.name


class Message(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    room = models.ForeignKey(Room, on_delete=models.CASCADE)
    body = models.TextField()
    updated = models.DateTimeField(auto_now=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-updated", "-created"]

    def __str__(self):
        return self.body[0:50]
