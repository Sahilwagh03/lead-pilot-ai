"""Entrypoint script to launch the background worker process."""

import asyncio
import os
import signal
import sys

# Ensure backend root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.logging import setup_logging
from app.workers.worker import BackgroundWorker


def main():
    setup_logging()
    worker = BackgroundWorker()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    # Register termination signals if supported
    try:
        loop.add_signal_handler(signal.SIGINT, worker.stop)
        loop.add_signal_handler(signal.SIGTERM, worker.stop)
    except (NotImplementedError, AttributeError):
        pass  # Windows signal handling fallback

    try:
        loop.run_until_complete(worker.start())
    except KeyboardInterrupt:
        worker.stop()
    finally:
        loop.close()


if __name__ == "__main__":
    main()
