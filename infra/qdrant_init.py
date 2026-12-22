"""Create the Qdrant collection once, by running qdrant_collections.py.

Draft by Claude, 2026-12-17. qdrant_collections.py creates the collection at
import time and fails if it already exists, so this wrapper checks first and
can be run any number of times. It talks to MI_QDRANT_URL (default
http://localhost:6333, which is right inside the qdrant-init service, as it shares
Qdrant's network). Run on your own machine with QDRANT_HTTP_PORT set to another port,
set MI_QDRANT_URL to that port first, or it reaches whatever else listens on 6333.
"""
import os
import pathlib
import runpy
import sys
import time

from qdrant_client import QdrantClient

URL = os.environ.get("MI_QDRANT_URL", "http://localhost:6333")
COLLECTION = "mi_chunks_v1"
ALIAS = "mi_chunks"
SCRIPT = pathlib.Path(__file__).resolve().parent / "qdrant_collections.py"


def wait_for_qdrant(client: QdrantClient, tries: int = 30) -> None:
    for i in range(tries):
        try:
            client.get_collections()
            return
        except Exception as exc:  # connection refused while Qdrant starts
            print(f"waiting for Qdrant ({i + 1}/{tries}): {exc.__class__.__name__}")
            time.sleep(2)
    sys.exit("Qdrant did not answer on " + URL)


def main() -> None:
    client = QdrantClient(url=URL)
    print(f"Qdrant: {URL}")
    wait_for_qdrant(client)
    if client.collection_exists(COLLECTION):
        print(f"collection {COLLECTION} exists, nothing to do")
    else:
        runpy.run_path(str(SCRIPT), run_name="qdrant_collections")
        print(f"collection {COLLECTION} created from {SCRIPT.name}")
    aliases = {a.alias_name: a.collection_name for a in client.get_aliases().aliases}
    if aliases.get(ALIAS) != COLLECTION:
        sys.exit(f"alias {ALIAS} does not point to {COLLECTION}: {aliases}")
    info = client.get_collection(COLLECTION)
    print(f"alias {ALIAS} -> {COLLECTION}; payload indexes: {len(info.payload_schema)}")


if __name__ == "__main__":
    main()
