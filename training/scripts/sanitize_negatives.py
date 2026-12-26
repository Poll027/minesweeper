import json
import random
from pathlib import Path

from sanitize_emails import sanitize

SEED = 0


def main():
    source = Path("training/data/raw/github_negatives/negatives_initial_pool.jsonl")
    output = source.with_name("negatives_initial_pool_sanitized.jsonl")
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {output}")

    rng = random.Random(SEED)
    rows = []
    changed = 0
    with source.open(encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            text = sanitize(row["text"], rng)
            changed += text != row["text"]
            rows.append({**row, "text": text})

    with output.open("x", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"Seed: {SEED}; sanitized {changed} of {len(rows)} rows")
    print(f"Wrote {len(rows)} rows to {output}")


if __name__ == "__main__":
    main()
