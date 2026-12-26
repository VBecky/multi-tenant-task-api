from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = "Grant task_api_app to the runtime login role (run as migration user)"

    def add_arguments(self, parser):
        parser.add_argument("--role", default="app_user")

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            self.stdout.write("Not PostgreSQL; nothing to do.")
            return
        role = options["role"]
        if not role.replace("_", "").isalnum():
            raise SystemExit("Invalid role name")
        with connection.cursor() as cur:
            cur.execute(f'GRANT task_api_app TO "{role}"')
        self.stdout.write(self.style.SUCCESS(f"Granted task_api_app to {role}"))
