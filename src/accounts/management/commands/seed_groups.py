from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create default role groups."

    def handle(self, *args, **options):
        for name in ("owner", "floor_staff", "cast"):
            Group.objects.get_or_create(name=name)
        self.stdout.write(self.style.SUCCESS("Default groups created."))

