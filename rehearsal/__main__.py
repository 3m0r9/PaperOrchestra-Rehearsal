"""Start the window, run a job, or test the packaged app."""

import multiprocessing
import sys


def main():
    def after(option):
        return sys.argv[sys.argv.index(option) + 1] if option in sys.argv else None

    if job := after("--job"):
        from . import engine

        return engine.main(job)
    if report := after("--self-test"):
        from . import selftest

        return selftest.main(report)
    from . import window

    if report := after("--window-test"):
        return window.test(report)
    return window.run()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
