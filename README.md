# A Distilled Two-Tier Classifier for Prompt-Injection Detection in GitHub Coding-Agent Pipelines

Final-year thesis project (Covenant University, CIS). The repo folder is called "Minesweeper" but has nothing to do with the game.

The goal is to detect indirect prompt injection in text an AI coding agent reads (PR/issue/comment text, tool output) before the agent acts on it.

- **Tier 1:** deterministic regex rules.
- **Tier 2:** a distilled DistilBERT classifier.
- **Surfaces:** a GitHub Action gate and Claude Code PreToolUse/PostToolUse hooks.

## Status

Early. Data pipeline in progress; the detector, training, Action and hooks are not built yet. See `PROJECT_CONTEXT.md` for decisions and `WORK_LOG.md` for the full change history.

## Layout

| Path | What |
|---|---|
| `training/data/raw/injecagent/` | Raw InjecAgent benchmark files (injection examples) |
| `training/scripts/mine_negatives.py` | Mines benign GitHub text with the `gh` CLI |
| `training/scripts/sanitize_emails.py` | Replaces real emails with fake ones on reserved TLDs |
| `training/scripts/curate_negatives.py` | Deduplicates GitHub candidates, tags credit-only emails and writes an initial pool |
| `training/scripts/sanitize_negatives.py` | Sanitizes matched emails in the initial pool into a separate ignored output |
| `training/scripts/sanitize_injections.py` | Sanitizes InjecAgent and GitHub-only AgentDyn text, preserving original split identities |
| `training/scripts/email_presence_baseline.py` | Measures the email-only rule on unsplit sanitized candidates |
| `.github/workflows/` | Toy PR keyword gate (learning exercise) |
| `.claude/` | Toy Claude Code hook (learning exercise) |

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
```

The data-preparation scripts use only the standard library. For DistilBERT training,
install the pinned training dependencies in the activated virtual environment:

```bash
python -m pip install -r requirements-training.txt
python -m pip check
```

The pinned stack was verified on this project's Python 3.15 Apple Silicon environment,
including Trainer imports and an MPS tensor forward/backward check. This is environment
validation, not a complete model-training test. The fine-tuning script is being built
segment by segment; no trained model is available yet.

The miner also needs an authenticated [`gh`](https://cli.github.com/) CLI:

```bash
python3 training/scripts/mine_negatives.py --out <path>
```

From the repo root, curate the three mined negative files:

```bash
python3 training/scripts/curate_negatives.py
```

This keeps the first row per text after trimming surrounding whitespace, without
changing stored text. It writes `negatives_tagged.jsonl` (all unique candidates)
and `negatives_initial_pool.jsonl` (excluding `credit_only_email=true`) alongside
the ignored raw inputs. A credit-only row has at least one sanitizer-matching email,
and every email-bearing line starts with `Co-Authored-By:` ignoring case and leading
whitespace. Other credit formats are not covered. Existing inputs and the earlier
`negatives_deduplicated.jsonl` stay unchanged; existing output files cause an error
rather than being overwritten. Neither new output is sanitized or a train/test split.

Sanitize the initial candidate pool from the repo root:

```bash
python3 training/scripts/sanitize_negatives.py
```

This reuses `sanitize_emails.py` with seed `0` and the input row order to write
`negatives_initial_pool_sanitized.jsonl` alongside the ignored inputs. Only `text`
changes; labels, row order and other metadata are preserved. The original `has_email`
field remains the miner's flag, not a recomputed sanitizer-based metric. Repeated
addresses within one text share a replacement, ignoring case. Existing outputs
cause an error rather than being overwritten. This only replaces regex-matched
emails in text, not names, URLs or other personal information; keep the output local.
Train/test splitting remains a separate unfinished step.

Sanitize injection candidates from the repo root:

```bash
python3 training/scripts/sanitize_injections.py
```

This uses the same sanitizer with seed `0` for every matched email, superseding the
older plan to retain an original address in an augmentation pool. It reads assembled
InjecAgent `Tool Response` text directly, preserving enhanced prefixes and wrappers.
Only AgentDyn's GitHub suite is selected; its existing metadata is retained.
Two ignored outputs are created in `training/data/sanitized/`:

- `injections_sanitized.jsonl`: InjecAgent base rows and AgentDyn GitHub candidates.
- `injections_enhanced_sanitized.jsonl`: enhanced InjecAgent rows, marked
  `evaluation_only=true` and kept separate from training candidates.

`split_group` is a source-prefixed SHA-256 hash of the original InjecAgent attacker
instruction or AgentDyn `goal_raw`, never the sanitized text. Use it for the later
grouped split; base/enhanced twins must follow the same group partition. AgentDyn's
original `payload_group` is retained as metadata, not used as the split key.
Existing outputs are never overwritten. Raw inputs remain unchanged, and neither
output is a finalized train/test split. Metadata such as AgentDyn `goal_raw` can
still contain original addresses; keep these outputs local and unpublished.

Measure the email-presence shortcut:

```bash
python3 training/scripts/email_presence_baseline.py
```

The rule predicts injection when the sanitizer's email regex matches `text`, otherwise
benign; it does not use the miner's `has_email` flag. It reads the sanitized initial
negative pool and base/GitHub injection candidates, excluding enhanced variants.
The ignored `training/data/diagnostics/email_presence_baseline.json` report contains
class-specific email rates, TP/FN/FP/TN, precision, recall, F1 and false-positive rate.
Metric values are fractions; an undefined metric is explicitly `null`. Unexpected
labels, empty classes, enhanced rows and existing outputs cause errors. This is an
unsplit, source-labelled candidate-pool diagnostic, not held-out model performance.
Final baseline/model comparisons require the same leakage-safe held-out split.

## Data note

Create fixed grouped partitions from the version-two sanitized pool:

```bash
python3 training/scripts/split_candidates.py
```

The ignored `training/data/splits/v2/` outputs contain train, validation and test
JSONL files plus separate validation/test enhanced slices and a manifest with seed,
input hashes, group assignments, counts and per-partition email-only baselines.
Targets are 70/15/15 with seed 0: benign repository groups are assigned largest-first
by remaining row targets; injection original groups are shuffled within source/attack
strata and allocated using largest-remainder group counts, ensuring each stratum
appears in each partition. Tied rounding remainders follow train/validation/test order,
so small strata can favor validation over test. Actual row fractions are approximate.
Enhanced rows belonging to training groups are excluded entirely; other enhanced
rows follow their base group's validation/test assignment. They are correlated
evaluation variants, not independent test examples. Inputs and original row fields
stay unchanged; existing outputs cause errors. Sampling weights and model training
are not implemented. Validation is for tuning; reserve test for final evaluation.

For a bounded, diversity-capped batch of substantive email-bearing candidates:

```bash
python3 training/scripts/mine_targeted_negatives.py
```

This searches public issue/PR bodies and comments updated in the last 180 days,
targeting contact/log sharing, email configuration, notification delivery and email
bugs. It fetches up to 100 comments on at most 40 matching threads, prioritizing
comments over bodies, fetching at most five new threads per query, with caps of 30 retained rows per category, five per repository
and two per thread. Search categories are retrieval hints, not validated topic labels.
It requires a strict email match in non-credit discussion, at least 120 characters
and 12 whitespace tokens after removing credit lines. Email/URL-masked, case- and
whitespace-normalized signatures reject variants of existing local candidates.
Category-related terms must also occur in the retained text itself. These heuristics
do not establish semantic diversity or benignness. Requests are spaced by at least
two seconds; transient network/502/503/504 failures get at most two logged retries.
Rate-limit failures stop the run; honor GitHub's cooldown before trying again.
The dated JSONL batch and selection manifest are created alongside ignored raw
inputs without overwriting existing files. Labels explicitly remain unverified
candidates; review before merging or training. This does not update curated pools,
sanitized data or existing baseline measurements. API failures abort visibly.

The mined negatives (`training/data/raw/github_negatives/`) contain real people's text and emails. They are git-ignored and must not be published.
