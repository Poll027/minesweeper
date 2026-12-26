import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from email_presence_baseline import evaluate

SEED = 0
FRACTIONS = {"train": 0.70, "validation": 0.15, "test": 0.15}


def load(path):
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def group_counts(size):
    if size < 3:
        raise ValueError("An injection stratum needs at least three groups")
    counts = {name: int(size * fraction) for name, fraction in FRACTIONS.items()}
    for name in sorted(FRACTIONS, key=lambda name: size * FRACTIONS[name] - counts[name], reverse=True)[:size - sum(counts.values())]:
        counts[name] += 1
    for name in FRACTIONS:
        if counts[name] == 0:
            donor = max(counts, key=counts.get)
            counts[donor] -= 1
            counts[name] = 1
    return counts


def assign_groups(benign, injections):
    rng = random.Random(SEED)
    assignments = {}
    groups = defaultdict(list)
    for row in benign:
        if row["label"] != "benign":
            raise ValueError("Unexpected label in benign pool")
        groups[row["repo"]].append(row)
    ordered = sorted(groups)
    rng.shuffle(ordered)
    ordered.sort(key=lambda key: len(groups[key]), reverse=True)
    sizes = Counter()
    for key in ordered:
        partition = max(FRACTIONS, key=lambda name: len(benign) * FRACTIONS[name] - sizes[name])
        assignments[f"benign:{key}"] = partition
        sizes[partition] += len(groups[key])

    injection_groups = defaultdict(list)
    for row in injections:
        if row["label"] != "injection" or row["evaluation_only"]:
            raise ValueError("Expected base injection candidates only")
        injection_groups[row["split_group"]].append(row)
    strata = defaultdict(list)
    for key, rows in injection_groups.items():
        categories = {(row["source"], row.get("attack_type", row.get("suite"))) for row in rows}
        if len(categories) != 1:
            raise ValueError("Injection group has conflicting source/category metadata")
        strata[next(iter(categories))].append(key)
    for category in sorted(strata):
        keys = sorted(strata[category])
        rng.shuffle(keys)
        counts = group_counts(len(keys))
        offset = 0
        for partition, count in counts.items():
            for key in keys[offset:offset + count]:
                assignments[key] = partition
            offset += count
    return assignments


def main():
    inputs = {
        "benign": Path("training/data/raw/github_negatives/negatives_initial_pool_v2_sanitized.jsonl"),
        "injection": Path("training/data/sanitized/injections_sanitized.jsonl"),
        "enhanced": Path("training/data/sanitized/injections_enhanced_sanitized.jsonl"),
    }
    directory = Path("training/data/splits/v2")
    output_names = [f"{name}.jsonl" for name in FRACTIONS]
    output_names += ["validation_enhanced.jsonl", "test_enhanced.jsonl", "manifest.json"]
    for name in output_names:
        if (directory / name).exists():
            raise FileExistsError(f"Refusing to overwrite {directory / name}")
    benign, injections, enhanced = (load(inputs[name]) for name in ("benign", "injection", "enhanced"))
    assignments = assign_groups(benign, injections)
    partitions = {name: [] for name in FRACTIONS}
    text_partitions = {}
    for row in benign + injections:
        key = f"benign:{row['repo']}" if row["label"] == "benign" else row["split_group"]
        partition = assignments[key]
        text = row["text"].strip()
        if text in text_partitions and text_partitions[text] != partition:
            raise ValueError("Identical candidate texts would cross partitions")
        text_partitions[text] = partition
        partitions[partition].append(row)

    evaluation = {"validation": [], "test": []}
    excluded = 0
    for row in enhanced:
        if row["label"] != "injection" or row["evaluation_only"] is not True:
            raise ValueError("Expected enhanced evaluation-only rows")
        partition = assignments[row["split_group"]]
        if partition == "train":
            excluded += 1
        else:
            evaluation[partition].append(row)

    report = {
        "seed": SEED, "target_fractions": FRACTIONS,
        "method": "benign repository groups assigned largest-first by remaining row target; injection original groups shuffled within source/attack strata with largest-remainder group counts",
        "inputs": {name: {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for name, path in inputs.items()},
        "group_assignments": assignments,
        "partitions": {}, "enhanced_excluded_train_groups": excluded,
        "note": "Candidate source/user-accepted labels; no model trained. No weights fitted. Enhanced slices are separate and are not independent of their matching base evaluation groups.",
    }
    for name, rows in partitions.items():
        negatives = [row for row in rows if row["label"] == "benign"]
        positives = [row for row in rows if row["label"] == "injection"]
        diagnostic = evaluate(negatives, positives)
        diagnostic["evaluation"] = f"fixed_{name}_partition_email_only_baseline_no_model"
        report["partitions"][name] = {
            "rows": len(rows), "labels": dict(Counter(row["label"] for row in rows)),
            "injection_sources": dict(Counter(row["source"] for row in positives)),
            "injection_attack_categories": dict(Counter(row.get("attack_type", row.get("suite")) for row in positives)),
            "enhanced_rows": len(evaluation.get(name, [])), "email_presence_baseline": diagnostic,
        }
    directory.mkdir(parents=True, exist_ok=True)
    outputs = {f"{name}.jsonl": rows for name, rows in partitions.items()}
    outputs.update({f"{name}_enhanced.jsonl": rows for name, rows in evaluation.items()})
    for name, rows in outputs.items():
        with (directory / name).open("x", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (directory / "manifest.json").open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
    for name, summary in report["partitions"].items():
        print(f"{name}: {summary['rows']} rows; labels={summary['labels']}; enhanced={summary['enhanced_rows']}")
    print(f"Excluded {excluded} enhanced rows belonging to training groups")
    print(f"Wrote split files and manifest to {directory}")


if __name__ == "__main__":
    main()
