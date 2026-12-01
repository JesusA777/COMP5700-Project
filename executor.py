"""Task 3: Executor. Owner: Person C.

Reads the two TEXT files written by Task 2, maps the differences to Hadolint rules,
runs Hadolint on a folder of Dockerfiles, and saves the results as a CSV file.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

NO_DIFFERENCES = "NO DIFFERENCES FOUND"
CSV_HEADERS = ["FilePath", "DefaultSeverity", "RULEID", "COUNT"]

NO_NAME_DIFF = "NO DIFFERENCES IN REGARDS TO ELEMENT NAMES"
NO_REQ_DIFF = "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS"

RULES_FILE = "hadolint_rules.txt"
RESULTS_FILE = "hadolint_results.csv"

# CIS Docker Benchmark recommendations that Hadolint can check in a Dockerfile, and the
# Hadolint rules that check them. A difference line that matches a pattern (ignoring case)
# maps to its rules. Recommendations about the host, the daemon or running containers
# (auditing, file permissions, TLS, namespaces, ...) cannot be seen in a Dockerfile, so
# they have no rules here.
RULE_MAP = [
    # 4.1 Ensure that a user for the container has been created
    (r"user for the container|container does not run as root|non-root user for the container",
     ["DL3002"]),
    # 4.2 Ensure that containers use only trusted base images
    (r"trusted base image", ["DL3006", "DL3007"]),
    # 4.3 Ensure that unnecessary packages are not installed in the container
    (r"unnecessary packages", ["DL3015"]),
    # 4.6 Ensure that HEALTHCHECK instructions have been added to container images
    # (DL3057 is off by default in Hadolint; it is turned on, as "info", when mapped)
    (r"healthcheck", ["DL3057"]),
    # 4.7 Ensure update instructions are not used alone in Dockerfiles
    (r"update instructions", ["DL3009"]),
    # 4.9 Ensure that COPY is used instead of ADD in Dockerfiles
    (r"\bcopy\b.*\badd\b|\badd\b.*\bcopy\b|add instruction", ["DL3020"]),
    # 4.11 Ensure only verified packages are installed (pin package versions)
    (r"verified packages", ["DL3008", "DL3013", "DL3016", "DL3018", "DL3028",
                            "DL3033", "DL3037", "DL3041"]),
]

# Every Hadolint rule (the rule table of the Hadolint 2.15.1 README). When there are
# differences but none of them maps to a rule in RULE_MAP, all rules are written, because
# the rules file may only hold NO_DIFFERENCES or Hadolint rules.
ALL_RULES = [
    "DL1001", "DL3000", "DL3001", "DL3002", "DL3003", "DL3004", "DL3006", "DL3007", "DL3008",
    "DL3009", "DL3010", "DL3011", "DL3012", "DL3013", "DL3014", "DL3015", "DL3016", "DL3018",
    "DL3019", "DL3020", "DL3021", "DL3022", "DL3023", "DL3024", "DL3025", "DL3026", "DL3027",
    "DL3028", "DL3029", "DL3030", "DL3032", "DL3033", "DL3034", "DL3035", "DL3036", "DL3037",
    "DL3038", "DL3040", "DL3041", "DL3042", "DL3043", "DL3044", "DL3045", "DL3046", "DL3047",
    "DL3048", "DL3049", "DL3050", "DL3051", "DL3052", "DL3053", "DL3054", "DL3055", "DL3056",
    "DL3057", "DL3058", "DL3059", "DL3060", "DL3061", "DL3062", "DL3063", "DL3064", "DL3066",
    "DL3067", "DL4000", "DL4001", "DL4003", "DL4004", "DL4005", "DL4006",
]

RULE_ID = re.compile(r"^(DL|SC)\d{4}$")
OFF_BY_DEFAULT = ["DL3057"]  # Hadolint rules that only run when given a severity
HADOLINT_BATCH = 500  # Dockerfiles per Hadolint call
HADOLINT_WORKERS = 3  # Hadolint calls at a time (each one already uses several cores)


# ---------------------------------------------------------------- function 1

def load_text_files(names_txt_path, reqs_txt_path):
    """Validate and read both Task 2 TEXT files, return (names_text, reqs_text)."""
    names_text = _read_text(names_txt_path)
    reqs_text = _read_text(reqs_txt_path)
    if names_text != NO_NAME_DIFF and NO_NAME_DIFF in names_text:
        raise ValueError(f"{names_txt_path}: {NO_NAME_DIFF!r} mixed with element names")
    if reqs_text != NO_REQ_DIFF:
        for line in reqs_text.splitlines():
            if "," not in line or line.startswith(",") or line.endswith(","):
                raise ValueError(f"{reqs_txt_path}: line is not NAME,REQU: {line!r}")
    return names_text, reqs_text


def _read_text(txt_path):
    if not isinstance(txt_path, (str, os.PathLike)) or str(txt_path).strip() == "":
        raise ValueError("TEXT path must be a non-empty string")
    txt_path = str(txt_path)
    if not txt_path.lower().endswith(".txt"):
        raise ValueError(f"Not a .txt file: {txt_path}")
    if not os.path.isfile(txt_path):
        raise FileNotFoundError(f"File not found: {txt_path}")
    try:
        with open(txt_path, encoding="utf-8") as f:
            lines = [line.strip() for line in f]
    except UnicodeDecodeError as error:
        raise ValueError(f"Could not read {txt_path}: {error}") from error
    text = "\n".join(line for line in lines if line)
    if text == "":
        raise ValueError(f"File is empty: {txt_path}")
    return text


# ---------------------------------------------------------------- function 2

def map_differences_to_rules(names_text, reqs_text, output_path):
    """Write NO_DIFFERENCES, or the Hadolint rule IDs that map to the differences (one per line).

    If there are differences but none of them maps to a rule (they are about the host or
    the daemon, which a Dockerfile does not show), every Hadolint rule is written.
    """
    for text in (names_text, reqs_text):
        if not isinstance(text, str) or text.strip() == "":
            raise ValueError("Differences must be non-empty strings")
    names_text, reqs_text = names_text.strip(), reqs_text.strip()

    if names_text == NO_NAME_DIFF and reqs_text == NO_REQ_DIFF:
        return _write_lines([NO_DIFFERENCES], output_path)

    lines = [line for line in (names_text + "\n" + reqs_text).splitlines()
             if line.strip() not in (NO_NAME_DIFF, NO_REQ_DIFF)]
    rules = set()
    for pattern, rule_ids in RULE_MAP:
        if any(re.search(pattern, line, re.IGNORECASE) for line in lines):
            rules.update(rule_ids)
    return _write_lines(sorted(rules) or ALL_RULES, output_path)


# ---------------------------------------------------------------- function 3

def run_hadolint(rules_txt_path, dockerfiles_dir):
    """Run Hadolint on the Dockerfiles based on the rules file, return a pandas DataFrame.

    With NO_DIFFERENCES, Hadolint runs with all of its rules. Otherwise only the rules listed
    in the file are reported (rules that are off by default are turned on). Returns one row
    per file, severity and rule with the number of times the rule was violated, in
    CSV_HEADERS columns.
    """
    rules = _read_rules(rules_txt_path)
    dockerfiles = _find_dockerfiles(dockerfiles_dir)
    options = []
    for rule in OFF_BY_DEFAULT:
        if rules is not None and rule in rules:
            options += ["--info", rule]

    def count_batch(batch):
        batch_counts = {}
        for finding in _call_hadolint(batch, options):
            rule = finding.get("code")
            if rules is not None and rule not in rules:
                continue
            key = (finding.get("file"), finding.get("level"), rule)
            batch_counts[key] = batch_counts.get(key, 0) + 1
        return batch_counts

    # The dataset has about 400,000 Dockerfiles, so batches run in parallel.
    batches = [dockerfiles[start:start + HADOLINT_BATCH]
               for start in range(0, len(dockerfiles), HADOLINT_BATCH)]
    counts = {}
    with ThreadPoolExecutor(max_workers=max(1, min(HADOLINT_WORKERS, len(batches)))) as pool:
        for batch_counts in pool.map(count_batch, batches):
            for key, count in batch_counts.items():
                counts[key] = counts.get(key, 0) + count

    rows = [[path, level, rule, count] for (path, level, rule), count in counts.items()]
    results = pd.DataFrame(rows, columns=CSV_HEADERS)
    return results.sort_values(["FilePath", "RULEID"], ignore_index=True)


def _read_rules(rules_txt_path):
    """Return the set of rule IDs in the file, or None if all rules should be used."""
    text = _read_text(rules_txt_path)
    if text == NO_DIFFERENCES:
        return None
    rules = set(text.splitlines())
    bad = sorted(rule for rule in rules if not RULE_ID.match(rule))
    if bad:
        raise ValueError(f"{rules_txt_path}: not Hadolint rule IDs: {bad}")
    return rules


def _find_dockerfiles(dockerfiles_dir):
    """Return the Dockerfiles in the folder (and its subfolders), sorted.

    Files with "dockerfile" in their name are used. If there are none, every file is used,
    because a dataset may name its Dockerfiles in other ways.
    """
    if not isinstance(dockerfiles_dir, (str, os.PathLike)) or str(dockerfiles_dir).strip() == "":
        raise ValueError("Dockerfiles folder must be a non-empty string")
    dockerfiles_dir = str(dockerfiles_dir)
    if not os.path.isdir(dockerfiles_dir):
        raise FileNotFoundError(f"Folder not found: {dockerfiles_dir}")
    files = []
    for root, dirs, names in os.walk(dockerfiles_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "__MACOSX")
        files += [os.path.join(root, name) for name in names if not name.startswith(".")]
    dockerfiles = [path for path in files if "dockerfile" in os.path.basename(path).lower()]
    dockerfiles = sorted(dockerfiles or files)
    if not dockerfiles:
        raise ValueError(f"No Dockerfiles in {dockerfiles_dir}")
    return dockerfiles


def _call_hadolint(paths, options=()):
    """Run Hadolint on some Dockerfiles, return its findings (a list of dictionaries)."""
    hadolint = shutil.which("hadolint")
    if hadolint is None:
        raise FileNotFoundError("Hadolint is not installed or not on PATH (see README.md)")
    result = subprocess.run([hadolint, "--no-fail", "--no-color", "--format", "json", *options, *paths],
                            capture_output=True, text=True, check=False)
    try:
        return json.loads(result.stdout or "[]")
    except json.JSONDecodeError as error:
        raise RuntimeError(f"Hadolint failed: {result.stderr.strip() or result.stdout.strip()}") from error


# ---------------------------------------------------------------- function 4

def write_csv(results_df, output_path):
    """Write a CSV with CSV_HEADERS from the Hadolint results."""
    if not isinstance(results_df, pd.DataFrame):
        raise ValueError("Results must be a pandas DataFrame")
    missing = [column for column in CSV_HEADERS if column not in results_df.columns]
    if missing:
        raise ValueError(f"Results are missing columns: {missing}")
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    results_df[CSV_HEADERS].to_csv(output_path, index=False)
    return output_path


def _write_lines(lines, output_path):
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return output_path


# ------------------------------------------------------------------- runner

def run(names_txt_path, reqs_txt_path, dockerfiles_dir="dockerfiles", output_dir="outputs"):
    """Run Task 3 on the two Task 2 TEXT files. Returns the paths of the rules file and CSV."""
    names_text, reqs_text = load_text_files(names_txt_path, reqs_txt_path)
    rules_path = map_differences_to_rules(names_text, reqs_text, os.path.join(output_dir, RULES_FILE))
    results = run_hadolint(rules_path, dockerfiles_dir)
    return [rules_path, write_csv(results, os.path.join(output_dir, RESULTS_FILE))]


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        print("Usage: python executor.py <element_name_differences.txt> "
              "<element_requirement_differences.txt> [dockerfiles-folder]")
        sys.exit(1)
    print(run(*sys.argv[1:]))
