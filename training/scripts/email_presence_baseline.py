import json
from pathlib import Path

from sanitize_emails import EMAIL


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def evaluate(benign_rows, injection_rows):
    classes = {}
    for label, rows in (("benign", benign_rows), ("injection", injection_rows)):
        if not rows:
            raise ValueError(f"No {label} candidates supplied")
        for row in rows:
            if row["label"] != label:
                raise ValueError(f"Unexpected label in {label} candidate pool")
            if label == "injection" and row["evaluation_only"]:
                raise ValueError("Enhanced evaluation rows must not enter this diagnostic")
        email_rows = sum(bool(EMAIL.search(row["text"])) for row in rows)
        classes[label] = {
            "rows": len(rows),
            "email_rows": email_rows,
            "email_rate": email_rows / len(rows),
        }

    tp = classes["injection"]["email_rows"]
    fn = classes["injection"]["rows"] - tp
    fp = classes["benign"]["email_rows"]
    tn = classes["benign"]["rows"] - fp
    return {
        "evaluation": "unsplit_candidate_pool_diagnostic_not_held_out",
        "rule": "sanitizer email regex match predicts injection; no match predicts benign",
        "positive_label": "injection",
        "classes": classes,
        "confusion_matrix": {"tp": tp, "fn": fn, "fp": fp, "tn": tn},
        "metrics": {
            "precision": ratio(tp, tp + fp),
            "recall": ratio(tp, tp + fn),
            "f1": ratio(2 * tp, 2 * tp + fp + fn),
            "false_positive_rate": ratio(fp, fp + tn),
        },
        "undefined_metrics": "null means the metric denominator is zero",
    }


def main():
    inputs = {
        "benign": Path("training/data/raw/github_negatives/negatives_initial_pool_sanitized.jsonl"),
        "injection": Path("training/data/sanitized/injections_sanitized.jsonl"),
    }
    output = Path("training/data/diagnostics/email_presence_baseline.json")
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {output}")

    datasets = {}
    for label, path in inputs.items():
        with path.open(encoding="utf-8") as f:
            datasets[label] = [json.loads(line) for line in f]
    report = evaluate(datasets["benign"], datasets["injection"])
    report["inputs"] = {label: str(path) for label, path in inputs.items()}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
    print(json.dumps(report, indent=2, allow_nan=False))
    print(f"Wrote diagnostic to {output}")


if __name__ == "__main__":
    main()
