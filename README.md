# COMP 5700 Project – Security Requirements Change Detector

## Team

| Name | BannerID | Auburn email |
|---|---|---|
| Jesus Valdivia | 904219065 | jav0039@auburn.edu |
| Miles Lagman | 904321734 | rsl0024@auburn.edu |
| Brian Venson | 904398689 | bdv0008@auburn.edu |

## LLM used

**Gemma-3-1B** (`google/gemma-3-1b-it`), via Hugging Face `transformers`.

## Project overview

The tool takes two Docker CIS benchmark PDFs, finds what changed between them, and runs Hadolint on a set of Dockerfiles based on those changes.

```
two PDFs ──► Task 1: Extractor ──► two KDE YAML files
                                         │
                                         ▼
                 Task 2: Comparator ──► two TEXT files (name / requirement differences)
                                         │
                                         ▼
                 Task 3: Executor ───► Hadolint rules TEXT file ──► Hadolint scan ──► CSV
```

| File | Task | What it does |
|---|---|---|
| `extractor.py` | Task 1 | Validates the PDFs, builds zero-shot / few-shot / chain-of-thought prompts, runs Gemma-3-1B to extract key data elements (KDEs), saves `<doc>-kdes.yaml` and an LLM output log |
| `comparator.py` | Task 2 | Compares the two YAML files by element name and by requirements, writes two TEXT files |
| `executor.py` | Task 3 | Maps the differences to Hadolint rules, runs Hadolint on the Dockerfiles, writes `hadolint_results.csv` |
| `main.py` | – | Runs Tasks 1 → 2 → 3 for two PDFs (entry point for the PyInstaller binary) |
| `PROMPT.md` | Task 1 | The zero-shot, few-shot and chain-of-thought prompts |
| `tests/` | – | One test per function (13) plus one end-to-end test of `main.py`, run by GitHub Actions |
| `outputs/` | – | Generated YAML, TEXT and CSV files; `outputs/input-1` … `input-5` hold the Task 2 and Task 3 outputs (TEXT files, rules file, CSV) for each grading input |

### Output formats

- **KDE YAML** (`outputs/<doc>-kdes.yaml`, e.g. `docker-cis-v0-kdes.yaml`):
  ```yaml
  element1:
    name: container user
    requirements:
      - Ensure that a user for the container has been created
  ```
- **Task 2:** `element_name_differences.txt` (one name per line, or `NO DIFFERENCES IN REGARDS TO ELEMENT NAMES`) and `element_requirement_differences.txt` (`NAME,REQU` per line, or `NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS`).
- **Task 3:** `hadolint_rules.txt` (`NO DIFFERENCES FOUND`, or one Hadolint rule ID per line such as `DL3002`) and `hadolint_results.csv` with headers `FilePath,DefaultSeverity,RULEID,COUNT`.

### Task 3: how differences map to Hadolint rules

Only CIS recommendations that can be checked in a Dockerfile map to Hadolint rules (`RULE_MAP` in `executor.py`). A difference line matching the recommendation maps to its rules:

| CIS recommendation | Hadolint rules |
|---|---|
| 4.1 A user for the container has been created / container does not run as root | DL3002 |
| 4.2 Only trusted base images are used | DL3006, DL3007 |
| 4.3 Unnecessary packages are not installed | DL3015 |
| 4.6 HEALTHCHECK instructions have been added | DL3057 (off by default in Hadolint, so it is turned on as `info` when mapped) |
| 4.7 Update instructions are not used alone | DL3009 |
| 4.9 COPY is used instead of ADD | DL3020 |
| 4.11 Only verified packages are installed (pinned versions) | DL3008, DL3013, DL3016, DL3018, DL3028, DL3033, DL3037, DL3041 |

Host, daemon and runtime recommendations (auditing, file permissions, TLS, namespaces, ...) have no Hadolint rule. The rules file has one of three contents, as the assignment requires: `NO DIFFERENCES FOUND`, `NO MAPPING FOUND` (there are differences but none of them maps to a rule), or the mapped Hadolint rules. Input-1 to Input-3 give `NO MAPPING FOUND`: the PDFs differ only in `docker.sock` auditing (v0 → v1) and the devicemapper storage driver (v1 → v2).

With `NO DIFFERENCES FOUND` or `NO MAPPING FOUND`, Hadolint runs with all of its rules (including ShellCheck `SC` rules). Otherwise only the rules in the file are kept in the results, and rules that are off by default (DL3057) are turned on. Task 3 can also be run on its own:

```bash
python executor.py outputs/element_name_differences.txt outputs/element_requirement_differences.txt dockerfiles
```

## Getting started on a new machine

### 1. Prerequisites

- Python 3.10 to 3.13 (`pyinstaller==6.12.0` in `requirements.txt` does not install on Python 3.14; on macOS, `brew install python@3.12` and create the virtual environment with `python3.12 -m venv comp5700-venv`)
- Git
- [Hadolint](https://github.com/hadolint/hadolint/releases) on your `PATH` (check with `hadolint --version`)
  - Windows: download `hadolint-Windows-x86_64.exe`, rename it to `hadolint.exe`, and put it in a folder on your `PATH`
  - macOS: `brew install hadolint`
  - Linux: download `hadolint-Linux-x86_64`, rename it to `hadolint`, `chmod +x` it, and move it to `/usr/local/bin`
- A Hugging Face account with access to Gemma-3: open https://huggingface.co/google/gemma-3-1b-it and accept the license

### 2. Clone and create a virtual environment

```bash
git clone <repo-url>
cd comp5700-project
python3 -m venv comp5700-venv
```

Activate it:

```bash
source comp5700-venv/bin/activate        # macOS / Linux / Git Bash
comp5700-venv\Scripts\activate           # Windows cmd / PowerShell
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Log in to Hugging Face (needed once, to download Gemma)

```bash
hf auth login
```

Paste an access token from https://huggingface.co/settings/tokens (read access is enough). The model downloads on the first run.

### 5. Get the input files

- Put `docker-cis-v0.pdf`, `docker-cis-v1.pdf`, `docker-cis-v2.pdf` in the project folder (they are not stored in the repo).
- Unzip the Dockerfile dataset (`dockerfiles.zip`) into a `dockerfiles/` folder in the project (not stored in the repo).

### 6. Run the tests

```bash
pytest
```

The tests do not download Gemma or need the Dockerfiles; they use small sample files in `tests/fixtures/`.

### 7. Run the project

```bash
python main.py docker-cis-v0.pdf docker-cis-v1.pdf
```

Results are written to `outputs/`. The Dockerfiles are read from `dockerfiles/`; another folder can be given as a third argument (`python main.py a.pdf b.pdf path/to/dockerfiles`).

Before Task 1 starts, `main.py` checks both PDFs, the Dockerfiles folder and that Hadolint is installed, so a missing input fails in seconds instead of after the Gemma run. When the same PDF is given twice (Input-4, Input-5), Task 1 runs only once.

**Run time:** Task 1 makes at least 54 Gemma calls per PDF. On a laptop CPU this takes about an hour per PDF (v0 took about 63 minutes), so one input pair can take around two hours. With an NVIDIA GPU it is much faster. Tasks 2 and 3 take seconds.

## Building and running the binary

**Pre-built binary (macOS, Apple Silicon):** [`main-macos-arm64.zip` in release v1.0](https://github.com/JesusA777/COMP5700-Project/releases/tag/v1.0). It is too large (188 MB) to keep in the repository. Unzip it and run `./main docker-cis-v0.pdf docker-cis-v1.pdf` from the project folder; it needs Hadolint and the Hugging Face login described above.

To build it yourself, inside the activated virtual environment (with `requirements.txt` installed):

```bash
pyinstaller main.spec
./dist/main docker-cis-v0.pdf docker-cis-v1.pdf          # macOS / Linux
dist\main.exe docker-cis-v0.pdf docker-cis-v1.pdf        # Windows
```

Use `main.spec`, not `pyinstaller --onefile main.py`: the plain command builds a binary that crashes on start (numpy 2 submodules are missing) or when Gemma loads (transformers needs its `.py` files). The spec fixes both. The binary is about 210 MB, and it only runs on the operating system it was built on.

The binary runs from the project folder: it reads the PDFs given as arguments and the Dockerfiles in `dockerfiles/` (or the folder given as a third argument), needs Hadolint on `PATH` and a Hugging Face login with access to Gemma-3 (step 4 above), and writes to `outputs/`.

Input pairs used for grading:

| Input | Documents |
|---|---|
| Input-1 | docker-cis-v0.pdf, docker-cis-v1.pdf |
| Input-2 | docker-cis-v0.pdf, docker-cis-v2.pdf |
| Input-3 | docker-cis-v1.pdf, docker-cis-v2.pdf |
| Input-4 | docker-cis-v1.pdf, docker-cis-v1.pdf |
| Input-5 | docker-cis-v2.pdf, docker-cis-v2.pdf |

## GitHub Actions

`.github/workflows/tests.yml` runs `pytest` on every push and pull request. GitHub Actions cannot detect a local `git pull`, so it runs on push and pull request instead: whatever a contributor pulls has already been tested.

## Team workflow

- Work on a feature branch (`feature/extractor`, `feature/comparator`, `feature/executor`) and open a pull request into `main`.
- Do not change the output formats above without telling the team: the other tasks depend on them.

## Results for the grading inputs

Tasks 2 and 3 were run on the five grading inputs from the Task 1 YAML files in `outputs/`, with Hadolint 2.15.1 on the full `dockerfiles.zip` dataset (397,567 Dockerfiles, unzipped into `dockerfiles/`). Each `outputs/input-N/` folder has `element_name_differences.txt`, `element_requirement_differences.txt`, `hadolint_rules.txt` and `hadolint_results.csv`.

| Input | Documents | Rules file | CSV rows | Findings | Files with findings |
|---|---|---|---|---|---|
| Input-1 | v0, v1 | `NO MAPPING FOUND` (no difference maps to a Dockerfile rule; all rules run) | 1,204,428 | 1,857,347 | 328,346 |
| Input-2 | v0, v2 | `NO MAPPING FOUND` | 1,204,428 | 1,857,347 | 328,346 |
| Input-3 | v1, v2 | `NO MAPPING FOUND` | 1,204,428 | 1,857,347 | 328,346 |
| Input-4 | v1, v1 | `NO DIFFERENCES FOUND` (all rules run) | 1,204,428 | 1,857,347 | 328,346 |
| Input-5 | v2, v2 | `NO DIFFERENCES FOUND` | 1,204,428 | 1,857,347 | 328,346 |

With `NO MAPPING FOUND` and `NO DIFFERENCES FOUND`, Task 3 makes the same Hadolint call (all rules, same Dockerfiles), so all five CSVs are the same. The CSVs for Inputs 1-3 were taken from the Input-4 scan instead of scanning again. Each full scan took about 11 minutes on an Apple Silicon laptop.
