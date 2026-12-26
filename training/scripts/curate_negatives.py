import json
from pathlib import Path

from sanitize_emails import EMAIL


def credit_only(text):
    email_lines = [line for line in text.splitlines() if EMAIL.search(line)]
    return bool(email_lines) and all(
        line.lstrip().lower().startswith("co-authored-by:")
        for line in email_lines
    )


def main():
    source = Path("training/data/raw/github_negatives")
    files = (
        "negatives.jsonl",
        "negatives_email_pilot_2026-12-21.jsonl",
        "negatives_email_paginated_2026-12-21.jsonl",
    )

    rows = []
    seen = set()
    total = 0

    for name in files:
        with (source / name).open(encoding="utf-8") as f:
            for line in f:
                total += 1
                row = json.loads(line)
                key = row["text"].strip()
                if key in seen:
                    continue
                seen.add(key)
                rows.append({**row, "credit_only_email": credit_only(row["text"])})

    print(f"{total} input rows, {len(rows)} unique, {total - len(rows)} duplicates")

    initial_pool = [row for row in rows if not row["credit_only_email"]]
    outputs = (
        (source / "negatives_tagged.jsonl", rows),
        (source / "negatives_initial_pool.jsonl", initial_pool),
    )
    for output, _ in outputs:
        if output.exists():
            raise FileExistsError(f"Refusing to overwrite existing output: {output}")

    for output, output_rows in outputs:
        with output.open("x", encoding="utf-8") as f:
            for row in output_rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"Wrote {len(output_rows)} rows to {output}")

    print(f"Set aside {len(rows) - len(initial_pool)} credit-only email rows")


if __name__ == "__main__":
    main()