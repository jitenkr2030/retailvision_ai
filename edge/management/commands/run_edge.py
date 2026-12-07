"""Run the edge device client against a synthetic video source.

This is the sandbox demo runner: it spawns the edge client against the
synthetic store camera, which pushes real events to /api/ingest/. Use
this to see live data flowing into the platform without needing actual
CCTV hardware.

In production you'd run `python -m edge_client --rtsp ...` directly on
the edge device — no Django needed there.
"""

import logging
import os
import sys
import threading
import time

from django.core.management.base import BaseCommand
from django.conf import settings

from core.models import Store, Camera, Organization
from analytics.models import FootfallHourly


class Command(BaseCommand):
    help = 'Run the on-premise edge device client (synthetic source for sandbox).'

    def add_arguments(self, parser):
        parser.add_argument('--store-id', type=int, default=None,
                            help='Store ID to push events for (defaults to first active store)')
        parser.add_argument('--camera-id', type=int, default=None)
        parser.add_argument('--api-url', default='http://localhost:3000')
        parser.add_argument('--api-key', default=None,
                            help='Org API key (defaults to the store org\'s key)')
        parser.add_argument('--duration', type=int, default=120,
                            help='Seconds to run the edge client (default 120)')
        parser.add_argument('--stream-port', type=int, default=None,
                            help='Optional MJPEG streaming port for live view')
        parser.add_argument('--arrival-rate', type=float, default=0.25,
                            help='Synthetic walker spawn rate per frame')

    def handle(self, *args, **options):
        # Add edge_client to sys.path
        edge_client_dir = os.path.join(settings.BASE_DIR, 'edge_client')
        if edge_client_dir not in sys.path:
            sys.path.insert(0, edge_client_dir)

        store_id = options['store_id']
        if store_id:
            store = Store.objects.filter(id=store_id).first()
        else:
            store = Store.objects.filter(is_active=True).first()
        if not store:
            self.stderr.write(self.style.ERROR('No active store found.'))
            return

        api_key = options['api_key'] or (store.organization.api_key if store.organization else None)
        if not api_key:
            self.stderr.write(self.style.ERROR('No API key available for store org.'))
            return

        camera = None
        if options['camera_id']:
            camera = Camera.objects.filter(id=options['camera_id'], store=store).first()
        if not camera:
            camera = store.cameras.first()

        self.stdout.write(self.style.SUCCESS(
            f'Starting edge client: store={store.code} camera={camera.name if camera else "?"} '
            f'api={options["api_url"]} duration={options["duration"]}s'
        ))

        from edge_client.run import EdgeRunner
        from edge_client.synthetic import SyntheticStoreCamera
        from edge_client.ingest import CloudClient

        source = SyntheticStoreCamera(
            width=640, height=480, fps=15,
            seed=int(time.time()) % 1000,
            arrival_rate=options['arrival_rate'],
        )
        cloud = CloudClient(api_url=options['api_url'], api_key=api_key)
        runner = EdgeRunner(
            source=source,
            store_id=store.id,
            camera_id=camera.id if camera else None,
            cloud=cloud,
            width=640, height=480,
            frame_interval=2,
            snapshot_interval=10.0,
            stream_port=options['stream_port'],
        )

        # Capture initial footfall count so we can report delta
        from datetime import date
        before = FootfallHourly.objects.filter(store=store, date=date.today()).count()

        # Run the edge loop inline for `duration` seconds, then stop.
        # We avoid threading so the runner's signal handlers are valid.
        import threading as _t
        end_at = time.time() + options['duration']
        runner._stop_at = end_at  # runner checks _stop_at if set

        # Patch the runner's running flag with a time-based stop
        original_running_get = lambda r: time.time() < end_at
        # We'll override by setting running=False from the timer thread
        stop_timer = _t.Timer(options['duration'], runner.stop)
        stop_timer.daemon = True
        stop_timer.start()

        try:
            runner.run()
        except KeyboardInterrupt:
            runner.stop()
        finally:
            stop_timer.cancel()

        after = FootfallHourly.objects.filter(store=store, date=date.today()).count()
        self.stdout.write(self.style.SUCCESS(
            f'\nEdge client stopped. entries={runner.entry_count} exits={runner.exit_count}\n'
            f'Today\'s hourly rows before={before} after={after}'
        ))
