"""Run the API: `uv run python -m api [--host 0.0.0.0] [--port 8000]`.

Database settings come from libpq variables.
"""

import argparse

import uvicorn

from api.app import create_app
from common import metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    metrics.serve_from_env()  # /metrics on its own port, never through the app
    uvicorn.run(create_app(), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
