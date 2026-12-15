from django.core.management.base import BaseCommand

from fartemis.users import stalwart


class Command(BaseCommand):
    help = "List Stalwart principals (read-only) to diagnose mail provisioning."

    def handle(self, *args, **options):
        try:
            status, text, items = stalwart.list_principals()
        except stalwart.StalwartError as exc:
            self.stderr.write(f"error: {exc}")
            return

        self.stdout.write(f"status={status} count={len(items)}")
        if not items:
            self.stdout.write("raw response:")
            self.stdout.write(text[:1000])
            return
        for item in items:
            self.stdout.write(
                f"id={item.get('id')} name={item.get('name')} "
                f"type={item.get('type')} emails={item.get('emails')}",
            )
