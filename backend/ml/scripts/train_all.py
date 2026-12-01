"""One command to build the dataset and train all CPU models.

    python -m ml.scripts.train_all

1. generate the synthetic dataset (if missing)
2. train the category classifier
3. train the priority classifier
4. train the CRF NER tagger
5. run the full evaluation (reports in ml/reports/)
"""
from __future__ import annotations

import subprocess
import sys

from ml.scripts.common import DATA_DIR

STEPS = [
    (["-m", "ml.scripts.generate_synthetic", "--n", "4000"], not (DATA_DIR / "synthetic_complaints.csv").exists()),
    (["-m", "ml.scripts.train_classifier", "--task", "category"], True),
    (["-m", "ml.scripts.train_classifier", "--task", "priority"], True),
    (["-m", "ml.scripts.train_ner"], True),
    (["-m", "ml.scripts.evaluate", "--task", "all"], True),
]

if __name__ == "__main__":
    for args, run in STEPS:
        if not run:
            continue
        print(f"\n>>> python {' '.join(args)}", flush=True)
        subprocess.run([sys.executable, *args], check=True)
    print("\nAll models trained. Restart the backend so it loads the new models.")
