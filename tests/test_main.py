"""Integration test for main: Tasks 1 -> 2 -> 3 with Gemma and Hadolint replaced by fakes."""

import os
import shutil

import pandas as pd

import executor
import extractor
import main
from tests.test_extractor import make_pdf


def test_main(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    make_pdf("doc-a.pdf", "4.1 Ensure that a user for the container has been created (Automated)")
    make_pdf("doc-b.pdf", "4.9 Ensure that COPY is used instead of ADD in Dockerfiles (Automated)")
    os.makedirs("dockerfiles/app")
    dockerfile = os.path.join("dockerfiles", "app", "Dockerfile")
    with open(dockerfile, "w") as f:
        f.write("FROM ubuntu\nADD . /app\n")

    gemma_calls = []

    def fake_extract(text, name, output_dir="outputs", prompt_types=None, generator=None):
        gemma_calls.append(name)
        requirement = "Ensure that COPY is used instead of ADD in Dockerfiles" if "COPY" in text \
            else "Ensure that a user for the container has been created"
        os.makedirs(output_dir, exist_ok=True)
        with open(os.path.join(output_dir, f"{name}-kdes.yaml"), "w") as f:
            f.write(f"element1:\n  name: {name} element\n  requirements:\n    - {requirement}\n")
        return {}, []

    def fake_hadolint(paths, options=()):
        return [{"file": path, "code": code, "level": level}
                for path in paths for code, level in [("DL3020", "error"), ("DL3006", "warning")]]

    monkeypatch.setattr(extractor, "extract_kdes", fake_extract)
    monkeypatch.setattr(executor, "_call_hadolint", fake_hadolint)
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/" + name)

    # Two different PDFs: both requirements differ, so their rules are kept.
    assert main.main(["doc-a.pdf", "doc-b.pdf"]) == 0
    assert gemma_calls == ["doc-a", "doc-b"]
    assert open("outputs/hadolint_rules.txt").read().splitlines() == ["DL3002", "DL3020"]
    results = pd.read_csv("outputs/hadolint_results.csv")
    assert list(results.columns) == executor.CSV_HEADERS
    assert results.values.tolist() == [[dockerfile, "error", "DL3020", 1]]
    assert os.path.isfile("outputs/doc-a-doc-b-llm-outputs.txt")

    # The same PDF twice: Task 1 runs once, nothing differs, every rule is reported.
    gemma_calls.clear()
    assert main.main(["doc-a.pdf", "./doc-a.pdf"]) == 0
    assert gemma_calls == ["doc-a"]
    assert open("outputs/hadolint_rules.txt").read() == executor.NO_DIFFERENCES + "\n"
    assert len(pd.read_csv("outputs/hadolint_results.csv")) == 2

    # Bad inputs fail before Task 1 starts.
    gemma_calls.clear()
    assert main.main(["doc-a.pdf"]) == 1
    assert main.main(["doc-a.pdf", "missing.pdf"]) == 1
    assert main.main(["doc-a.pdf", "doc-b.pdf", "no-such-folder"]) == 1
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert main.main(["doc-a.pdf", "doc-b.pdf"]) == 1
    assert gemma_calls == []
