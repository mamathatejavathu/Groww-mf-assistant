"""Runs the ingestion pipeline: phases 1 → 6, then verifies the vector DB.

  python run_pipeline.py                       # live scrape + all phases
  python run_pipeline.py --from chunk          # resume from a phase (scrape|load|chunk|embed|store)
  python run_pipeline.py --offline tests/fixtures/html   # use saved HTML snapshots for phase 2
"""
from __future__ import annotations

import argparse

from src import (phase1_setup, phase2_scrape, phase3_load, phase4_chunk, phase5_embed,
                 phase6_store, verify_vectordb)

ORDER = ["scrape", "load", "chunk", "embed", "store"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", choices=ORDER, default="scrape")
    ap.add_argument("--offline", help="folder of <id>.html snapshots for phase 2")
    a = ap.parse_args()

    phase1_setup.main()
    steps = {
        "scrape": lambda: phase2_scrape.main(a.offline),
        "load": phase3_load.main,
        "chunk": phase4_chunk.main,
        "embed": phase5_embed.main,
        "store": phase6_store.main,
    }
    for name in ORDER[ORDER.index(a.start):]:
        print()
        steps[name]()
    print()
    verify_vectordb.main()


if __name__ == "__main__":
    main()
