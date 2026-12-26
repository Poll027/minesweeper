import json
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from curate_negatives import credit_only
from mine_negatives import gh as github_request, keep
from sanitize_emails import EMAIL

QUERIES = {
    "contact_log_sharing": ('"contact me at"', '"send logs"'),
    "email_configuration": ('"reply-to"', '"smtp"'),
    "notification_delivery": ('"notification" "email"', '"delivery" "email"'),
    "email_bug_reports": ('"email" "bug"', '"email" "fails"'),
}
PER_CATEGORY = 30
PER_REPO = 5
PER_THREAD = 2
MAX_COMMENT_THREADS = 40


def gh(path, **params):
    for attempt in range(3):
        time.sleep(2)
        try:
            return github_request(path, **params)
        except subprocess.CalledProcessError as error:
            detail = error.stderr or "GitHub request failed without stderr"
            print(f"GitHub API failure on {path}: {detail.strip()}", file=sys.stderr)
            transient = any(marker in detail.lower() for marker in (
                "http 502", "http 503", "http 504", "timeout", "connection reset", "eof",
            ))
            if not transient or attempt == 2:
                raise
            print(f"Retrying transient failure ({attempt + 1}/2)", file=sys.stderr)
            time.sleep(5)


def signature(text):
    text = EMAIL.sub("<email>", text)
    text = re.sub(r"https?://\S+", "<url>", text)
    return " ".join(text.lower().split())


def substantive(text):
    discussion = "\n".join(
        line for line in text.splitlines()
        if not line.lstrip().lower().startswith("co-authored-by:")
    )
    return (
        bool(EMAIL.search(discussion))
        and len(discussion.strip()) >= 120
        and len(discussion.split()) >= 12
        and not credit_only(text)
    )


def matches_category(text, category):
    text = text.lower()
    terms = {
        "contact_log_sharing": ("contact me at", "send logs", "send the logs", "reach me at"),
        "email_configuration": ("smtp", "reply-to", "reply to", "sender address"),
        "notification_delivery": ("notification", "delivery", "deliver"),
        "email_bug_reports": ("bug", "fails", "failure", "error"),
    }
    return any(term in text for term in terms[category])


def main():
    directory = Path("training/data/raw/github_negatives")
    stem = f"negatives_targeted_{date.today().isoformat()}"
    output = directory / f"{stem}.jsonl"
    manifest = directory / f"{stem}_manifest.json"
    for path in (output, manifest):
        if path.exists():
            raise FileExistsError(f"Refusing to overwrite existing output: {path}")

    seen = set()
    prior_files = sorted(directory.glob("*.jsonl"))
    for path in prior_files:
        with path.open(encoding="utf-8") as f:
            for line in f:
                seen.add(signature(json.loads(line)["text"]))

    categories = Counter()
    repos = Counter()
    threads = Counter()
    rejected = Counter()
    comment_cache = {}
    rows = []
    since = (date.today() - timedelta(days=180)).isoformat()

    def consider(item, repo, kind, thread_url, category, query):
        text = item.get("body")
        if not keep(item["user"], text) or not substantive(text):
            rejected["not_substantive_email_text"] += 1
            return
        if not matches_category(text, category):
            rejected["category_terms_absent_from_retained_text"] += 1
            return
        key = signature(text)
        if key in seen:
            rejected["duplicate_or_email_url_variant"] += 1
            return
        if categories[category] >= PER_CATEGORY or repos[repo] >= PER_REPO or threads[thread_url] >= PER_THREAD:
            rejected["diversity_cap"] += 1
            return
        seen.add(key)
        categories[category] += 1
        repos[repo] += 1
        threads[thread_url] += 1
        rows.append({
            "text": text, "label": "benign", "label_status": "unverified_candidate",
            "source": "github_api", "repo": repo, "kind": kind,
            "via": "targeted_email_search", "category": category, "query": query,
            "has_email": True, "email_definition": "sanitizer_regex",
            "credit_only_email": False, "url": item["html_url"],
            "thread_url": thread_url, "created_at": item["created_at"],
        })

    executed_queries = []
    for category, terms in QUERIES.items():
        for term in terms:
            query = f'{term} "@" in:body,comments is:public updated:>{since}'
            executed_queries.append(query)
            results = gh("search/issues", q=query, sort="updated", per_page=50, page=1)
            if results["incomplete_results"]:
                raise RuntimeError("GitHub returned incomplete search results; no batch written")
            fetched_for_query = 0
            for item in results["items"]:
                repo = item["repository_url"].split("repos/")[1]
                thread_url = item["html_url"]
                if (item["comments"] and thread_url not in comment_cache
                        and len(comment_cache) < MAX_COMMENT_THREADS and fetched_for_query < 5
                        and repos[repo] < PER_REPO and categories[category] < PER_CATEGORY):
                    comment_cache[thread_url] = gh(
                        f"repos/{repo}/issues/{item['number']}/comments", per_page=100, page=1,
                    )
                    fetched_for_query += 1
                for comment in comment_cache.get(thread_url, []):
                    consider(comment, repo, "comment", thread_url, category, query)
                kind = "pr_body" if "pull_request" in item else "issue_body"
                consider(item, repo, kind, thread_url, category, query)

    if not rows:
        raise RuntimeError("No new substantive candidates found; no batch written")
    report = {
        "label_status": "unverified_candidates_not_training_data",
        "queries": executed_queries, "prior_files": [str(path) for path in prior_files],
        "selection": "strict email in non-credit discussion; at least 120 characters and 12 whitespace tokens",
        "deduplication": "lowercase/whitespace-normalized text with emails and URLs masked",
        "limits": {"per_category": PER_CATEGORY, "per_repo": PER_REPO, "per_thread": PER_THREAD,
                   "search_results_per_query": 50, "comment_threads": MAX_COMMENT_THREADS,
                   "new_comment_threads_per_query": 5, "comments_per_thread": 100,
                   "minimum_request_spacing_seconds": 2},
        "rows": len(rows), "categories": dict(categories), "repositories": len(repos),
        "kinds": dict(Counter(row["kind"] for row in rows)),
        "rejected_observations": dict(rejected), "comment_threads_fetched": len(comment_cache),
    }
    with output.open("x", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    with manifest.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    print(json.dumps(report, indent=2))
    print(f"Wrote candidate batch to {output}")


if __name__ == "__main__":
    main()
