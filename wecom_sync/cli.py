from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

from wecom_sync.config import AppConfig
from wecom_sync.db import Database
from wecom_sync.repository import Repository
from wecom_sync.services import ManagementService, SyncService
from wecom_sync.wecom_client import WeComClient
from wecom_sync.webapp import create_server
from wecom_sync.worker import SyncWorker


def _load_env_file(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _build_services() -> tuple[AppConfig, Repository, ManagementService, SyncService]:
    _load_env_file(Path(".env"))
    config = AppConfig.from_env()
    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    db = Database(config.db_path)
    db.initialize()
    repo = Repository(db)
    client = WeComClient(config)
    management_service = ManagementService(repo, client, config)
    sync_service = SyncService(repo, client, config)
    return config, repo, management_service, sync_service


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WeCom A/B smart sheet sync service")
    subparsers = parser.add_subparsers(dest="command")

    serve_parser = subparsers.add_parser("serve", help="run admin server")
    serve_parser.add_argument("--no-worker", action="store_true", help="disable background sync worker")

    subparsers.add_parser("sync-once", help="run one sync cycle")

    args = parser.parse_args(argv)
    command = args.command or "serve"
    config, repo, management_service, sync_service = _build_services()

    if command == "sync-once":
        result = sync_service.run_cycle()
        print(result)
        return 0

    worker = None if getattr(args, "no_worker", False) else SyncWorker(sync_service, config.poll_interval_seconds)
    if worker is not None:
        worker.start()
    server = create_server(
        host=config.admin_host,
        port=config.admin_port,
        management_service=management_service,
        sync_service=sync_service,
        repo=repo,
    )
    try:
        print(f"Admin UI: http://{config.admin_host}:{config.admin_port}/")
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
        if worker is not None:
            worker.stop()


if __name__ == "__main__":
    raise SystemExit(main())
