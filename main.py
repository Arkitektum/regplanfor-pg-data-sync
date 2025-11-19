import sys
import asyncio
from pg_data_sync import sync
from pg_data_sync.models import ExitCode
from view import create_materialized_views


async def main() -> ExitCode:
    exit_code = await sync.start()

    if exit_code == ExitCode.FAILURE:
        return exit_code

    if exit_code == ExitCode.CANCELLED:
        return ExitCode.SUCCESS

    exit_code = await create_materialized_views()

    if exit_code == ExitCode.FAILURE:
        return exit_code

    return await sync.create_indexes()


if __name__ == '__main__':
    exit_code = asyncio.run(main())
    sys.exit(exit_code.value)
