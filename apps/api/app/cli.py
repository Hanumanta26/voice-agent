"""Admin commands.

uv run python -m app.cli create-admin --email admin@example.com --password 'a-long-password'
uv run python -m app.cli export-openapi > openapi.json
"""

import argparse
import asyncio
import json
import sys

from app.core.db import get_engine, get_sessionmaker
from app.modules.tenancy.service import create_platform_admin


async def _create_admin(email: str, password: str, full_name: str) -> None:
    async with get_sessionmaker()() as session:
        user = await create_platform_admin(session, email=email, password=password, full_name=full_name)
        print(f"Platform admin ready: {user.email}")
    await get_engine().dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    admin = sub.add_parser("create-admin", help="Create a platform admin, or promote an existing user")
    admin.add_argument("--email", required=True)
    admin.add_argument("--password", required=True)
    admin.add_argument("--name", default="Platform Admin")

    sub.add_parser("export-openapi", help="Print the OpenAPI spec as JSON (used to generate the web client)")

    args = parser.parse_args()
    if args.command == "create-admin":
        if len(args.password) < 8:
            sys.exit("Password must be at least 8 characters")
        asyncio.run(_create_admin(args.email, args.password, args.name))
    elif args.command == "export-openapi":
        from app.main import app

        json.dump(app.openapi(), sys.stdout, indent=2)
        sys.stdout.write("\n")


if __name__ == "__main__":
    main()
