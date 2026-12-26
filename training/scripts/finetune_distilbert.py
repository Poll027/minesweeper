import json
from pathlib import Path
from transformers import AutoTokenizer, AutoModelForSequenceClassification, Trainer, TrainingArguments

MODEL_NAME = "distilbert-base-uncased"
SPLIT_DIR = Path("training/data/splits/v2")
LABEL_TO_ID = {"benign": 0, "injection": 1}
SEED = 0

def load_split(name):
    path = SPLIT_DIR / f"{name}.jsonl"
    rows = []

    with path.open(encoding="utf-8") as f:
        for line_number, line in enumerate(f, start=1):
            row = json.loads(line)
            text = row["text"]
            label = row["label"]

            if not isinstance(text, str) or not text.strip():
                raise ValueError(
                    f"{path}:{line_number}: empty or invalid text"
                )
            if label not in LABEL_TO_ID:
                raise ValueError(
                    f"{path}:{line_number}: unexpected label"
                )
            if row.get("evaluation_only", False):
                raise ValueError(
                    f"{path}:{line_number}: enhanced row is not allowed"
                )
            rows.append({
                "text": text,
                "labels": LABEL_TO_ID[label],
            })

    if not rows or {row["labels"] for row in rows} != {0,1}:
        raise ValueError(f"{path}: expected data with both classes")
    return rows

def audit_lengths(rows,tokenizer):
    encoded = tokenizer(
        [row["text"] for row in rows],
        truncation=False,
        padding=False,
        return_length=True,
        verbose=False,
    )
    lengths = encoded["length"]

    print(f"Maximum input length: {max(lengths)} tokens")

    for label, label_id in LABEL_TO_ID.items():
        selected = [
            length
            for row, length in zip(rows, lengths)
            if row["labels"] == label_id
        ]
        over_limit = sum(
            length > tokenizer.model_max_length
            for length in selected
        )
        print(
            f"{label}: {over_limit}/{len(selected)} "
            f"exceed {tokenizer.model_max_length} tokens"
        )
if __name__ == "__main__":
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)

    for name in ("train", "validation"):
        rows = load_split(name)
        audit_lengths(rows, tokenizer)
        print(f"{name}: {len(rows)} rows")