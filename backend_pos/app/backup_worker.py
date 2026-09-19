"""Proceso dedicado para ejecutar la programación de respaldos en producción."""

import asyncio
import logging

from app.modules.config.router import backup_scheduler_loop


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(backup_scheduler_loop())


if __name__ == "__main__":
    main()
