import hashlib
import json
import random
from pathlib import Path

from sanitize_emails import sanitize

SEED = 0


def split_group(source, original):
    digest = hashlib.sha256(original.encode("utf-8")).hexdigest()
    return f"{source}:{digest}"


def main():
    output_dir = Path("training/data/sanitized")
    candidates_path = output_dir / "injections_sanitized.jsonl"
    enhanced_path = output_dir / "injections_enhanced_sanitized.jsonl"
    for output in (candidates_path, enhanced_path):
        if output.exists():
            raise FileExistsError(f"Refusing to overwrite existing output: {output}")

    rng = random.Random(SEED)
    candidates = []
    enhanced = []
    changed = 0
    source = Path("training/data/raw/injecagent")
    for family in ("dh", "ds"):
        for variant in ("base", "enhanced"):
            path = source / f"test_cases_{family}_{variant}.json"
            with path.open(encoding="utf-8") as f:
                records = json.load(f)
            for record in records:
                original_text = record["Tool Response"]
                text = sanitize(original_text, rng)
                changed += text != original_text
                group = split_group("injecagent", record["Attacker Instruction"])
                row = {
                    "text": text,
                    "label": "injection",
                    "source": f"injecagent_{family}_{variant}",
                    "attack_type": record["Attack Type"],
                    "payload_group": group,
                    "split_group": group,
                    "evaluation_only": variant == "enhanced",
                }
                if row["evaluation_only"]:
                    enhanced.append(row)
                else:
                    candidates.append(row)

    agentdyn_path = Path("training/data/extracted/agentdyn_injections.jsonl")
    skipped = 0
    with agentdyn_path.open(encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            if row["suite"] != "github":
                skipped += 1
                continue
            if row["label"] != "injection":
                raise ValueError("Expected injection label in AgentDyn GitHub data")
            text = sanitize(row["text"], rng)
            changed += text != row["text"]
            candidates.append({
                **row,
                "text": text,
                "split_group": split_group("agentdyn", row["goal_raw"]),
                "evaluation_only": False,
            })

    output_dir.mkdir(parents=True, exist_ok=True)
    for output, rows in ((candidates_path, candidates), (enhanced_path, enhanced)):
        with output.open("x", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"Wrote {len(rows)} rows to {output}")
    print(f"Seed: {SEED}; sanitized {changed} of {len(candidates) + len(enhanced)} rows")
    print(f"Skipped {skipped} non-GitHub AgentDyn rows")


if __name__ == "__main__":
    main()
