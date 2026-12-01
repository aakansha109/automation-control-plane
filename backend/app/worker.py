import signal
import time

from .config import validate_config
from .db import init_db
from .service import run_once


running = True


def stop(*_):
    global running
    running = False


def main():
    validate_config()
    init_db()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while running:
        if not run_once():
            time.sleep(1)


if __name__ == "__main__":
    main()
