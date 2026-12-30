# SPDX-License-Identifier: Apache-2.0
"""Entrypoint: ``python -m libreschedule.worker``."""

from libreschedule.worker.runner import run_worker


def main() -> None:
    run_worker()


if __name__ == "__main__":
    main()
