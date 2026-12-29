"""Select the smallest schema coefficient maximizing reviewed development accuracy."""
import json
from pathlib import Path


def fit():
    # AI review of the original hybrid development run. Bind to that candidate set.
    rows = json.loads((Path(__file__).with_name("schema_calibration.json")).read_text())
    scores = {}
    for weight in range(9):
        correct = 0
        for pool in rows:
            winner = max(pool, key=lambda c: c["base"] + round(weight * (c["similarity"] - 0.5)))
            correct += winner["faithful"]
        scores[weight] = correct
    print("Development correct counts", scores)
    print("Selected schema weight", max(scores, key=scores.get))


if __name__ == "__main__":
    fit()
