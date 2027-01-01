from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

from ieum.generator import GeneratorError
from ieum.server.app import create_server


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ieum.server",
        description="Build an ieum site once and serve it over HTTP.",
    )
    parser.add_argument(
        "--source",
        default=".",
        help="source/project directory (default: current directory)",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="interface to bind (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="port to listen on (default: 8000)",
    )
    args = parser.parse_args(argv)

    try:
        server = create_server(
            args.source,
            host=args.host,
            port=args.port,
        )
    except (GeneratorError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    host, port = server.server_address[:2]
    print(f"Serving {server.source_root} at http://{host}:{port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
