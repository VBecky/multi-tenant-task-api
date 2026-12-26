from django.core.management.base import BaseCommand

from apps.notifications.tasks import send_deadline_reminders


class Command(BaseCommand):
    help = "Send idempotent task deadline reminders"

    def handle(self, *args, **options):
        created = send_deadline_reminders()
        self.stdout.write(self.style.SUCCESS(f"Created {created} reminder deliveries"))
