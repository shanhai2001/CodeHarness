"""Command-line entry point for the CodeHarness API service."""
from pathlib import Path

import click

from codeharness.api.server import ServiceConfig, start_server


@click.command()
@click.option("--host", default=None, help="Bind host. Defaults to CODEHARNESS_API_HOST or 127.0.0.1.")
@click.option("--port", type=click.IntRange(min=1, max=65535), default=None, help="Bind port. Defaults to CODEHARNESS_API_PORT or 8888.")
@click.option("--data-dir", type=click.Path(path_type=Path), default=None, help="CodeHarness data directory.")
@click.option("--database-path", type=click.Path(path_type=Path), default=None, help="SQLite database path.")
def main(
    host: str | None,
    port: int | None,
    data_dir: Path | None,
    database_path: Path | None,
) -> None:
    """Start the CodeHarness REST and SSE service."""
    values: dict[str, object] = {}
    if host is not None:
        values["host"] = host
    if port is not None:
        values["port"] = port
    if data_dir is not None:
        values["data_dir"] = str(data_dir)
    if database_path is not None:
        values["database_path"] = str(database_path)
    start_server(ServiceConfig(**values))


if __name__ == "__main__":
    main()
