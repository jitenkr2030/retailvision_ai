"""Management command to seed demo data."""

from django.core.management.base import BaseCommand

from analytics.seed import create_demo_organization


class Command(BaseCommand):
    help = 'Create demo organization, stores, cameras, alert rules and seed 30 days of analytics.'

    def handle(self, *args, **options):
        create_demo_organization()
        self.stdout.write(self.style.SUCCESS('Demo data seeded successfully.'))
