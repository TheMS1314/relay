import asyncio

from .publisher import run as run_publisher
from .recovery import run as run_recovery
from .worker import run as run_worker


async def main() -> None:
    await asyncio.gather(run_publisher(), run_worker(), run_recovery())


if __name__ == "__main__":
    asyncio.run(main())
