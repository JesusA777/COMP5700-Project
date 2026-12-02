"""Task 3 tests: one test per executor function. Hadolint is replaced by a fake."""

import os

import pandas as pd
import pytest

import executor

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
NAMES_TXT = os.path.join(FIXTURES, "element_name_differences.txt")
REQS_TXT = os.path.join(FIXTURES, "element_requirement_differences.txt")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return str(path)


def test_load_text_files(tmp_path):
    names_text, reqs_text = executor.load_text_files(NAMES_TXT, REQS_TXT)
    assert names_text.splitlines() == ["add instruction", "healthcheck"]
    assert reqs_text.splitlines()[0] == "container user,Ensure the container does not run as root"

    no_names = write(tmp_path / "names.txt", executor.NO_NAME_DIFF + "\n\n")
    no_reqs = write(tmp_path / "reqs.txt", executor.NO_REQ_DIFF + "\n")
    assert executor.load_text_files(no_names, no_reqs) == (executor.NO_NAME_DIFF, executor.NO_REQ_DIFF)

    with pytest.raises(FileNotFoundError):
        executor.load_text_files(NAMES_TXT, str(tmp_path / "missing.txt"))
    with pytest.raises(ValueError):
        executor.load_text_files("", REQS_TXT)
    with pytest.raises(ValueError):
        executor.load_text_files(write(tmp_path / "names.yaml", "a\n"), REQS_TXT)
    with pytest.raises(ValueError):
        executor.load_text_files(write(tmp_path / "empty.txt", "\n\n"), REQS_TXT)
    with pytest.raises(ValueError):  # a requirement line without NAME,
        executor.load_text_files(NAMES_TXT, write(tmp_path / "bad-reqs.txt", "just a requirement\n"))
    with pytest.raises(ValueError):  # the "no differences" line mixed with names
        executor.load_text_files(write(tmp_path / "bad-names.txt", f"a\n{executor.NO_NAME_DIFF}\n"), REQS_TXT)
    bad_bytes = tmp_path / "binary.txt"
    bad_bytes.write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(ValueError):
        executor.load_text_files(str(bad_bytes), REQS_TXT)


def test_map_differences_to_rules(tmp_path):
    out_path = tmp_path / "new-folder" / "rules.txt"
    names_text, reqs_text = executor.load_text_files(NAMES_TXT, REQS_TXT)

    assert executor.map_differences_to_rules(names_text, reqs_text, str(out_path)) == str(out_path)
    assert out_path.read_text().splitlines() == ["DL3002", "DL3020", "DL3057"]

    # No differences in either file.
    executor.map_differences_to_rules(executor.NO_NAME_DIFF, executor.NO_REQ_DIFF, str(out_path))
    assert out_path.read_text() == executor.NO_DIFFERENCES + "\n"

    # Differences that no Hadolint rule checks.
    executor.map_differences_to_rules(
        "Docker sock auditing",
        "docker.sock,Ensure auditing is configured for Docker files and directories - docker.sock",
        str(out_path))
    assert out_path.read_text() == executor.NO_MAPPING + "\n"

    # Only one file has differences; case does not matter; rules are not repeated.
    executor.map_differences_to_rules(
        executor.NO_NAME_DIFF,
        "Base Image,Ensure that containers use only TRUSTED base images\n"
        "Packages,Ensure only verified packages are installed\n"
        "image,Ensure that containers use only trusted base images",
        str(out_path))
    assert out_path.read_text().splitlines() == [
        "DL3006", "DL3007", "DL3008", "DL3013", "DL3016", "DL3018", "DL3028", "DL3033", "DL3037", "DL3041"]

    with pytest.raises(ValueError):
        executor.map_differences_to_rules(None, reqs_text, str(out_path))


def test_run_hadolint(tmp_path, monkeypatch):
    dockerfiles = tmp_path / "dockerfiles"
    a = write(dockerfiles / "a" / "Dockerfile", "FROM ubuntu\n")
    b = write(dockerfiles / "b.dockerfile", "FROM ubuntu\n")
    write(dockerfiles / "README.md", "not a Dockerfile\n")
    write(dockerfiles / ".hidden-Dockerfile", "FROM ubuntu\n")

    calls = []

    def fake_hadolint(paths, options=()):
        calls.append((list(paths), list(options)))
        return [
            {"file": a, "code": "DL3002", "level": "warning"},
            {"file": a, "code": "DL3002", "level": "warning"},
            {"file": a, "code": "DL3008", "level": "warning"},
            {"file": b, "code": "DL3020", "level": "error"},
            {"file": b, "code": "DL3057", "level": "info"},
        ]

    monkeypatch.setattr(executor, "_call_hadolint", fake_hadolint)

    # Only the rules in the file are reported, and DL3057 is turned on.
    rules = write(tmp_path / "rules.txt", "DL3002\nDL3020\nDL3057\n")
    results = executor.run_hadolint(rules, str(dockerfiles))
    assert calls == [([a, b], ["--info", "DL3057"])]
    assert list(results.columns) == executor.CSV_HEADERS
    assert results.values.tolist() == [[a, "warning", "DL3002", 2],
                                       [b, "error", "DL3020", 1],
                                       [b, "info", "DL3057", 1]]

    # With no differences, Hadolint runs with all of its rules and nothing is filtered.
    calls.clear()
    results = executor.run_hadolint(write(tmp_path / "none.txt", executor.NO_DIFFERENCES + "\n"),
                                    str(dockerfiles))
    assert calls == [([a, b], [])]
    assert len(results) == 4 and results["COUNT"].sum() == 5

    # With no mapping, Hadolint also runs with all of its rules.
    calls.clear()
    results = executor.run_hadolint(write(tmp_path / "no-mapping.txt", executor.NO_MAPPING + "\n"),
                                    str(dockerfiles))
    assert calls == [([a, b], [])]
    assert len(results) == 4 and results["COUNT"].sum() == 5

    # Hadolint crashes on some Dockerfiles and then reports nothing for the whole call:
    # only the crashing file is left out, the others in the batch are still linted.
    crash = write(dockerfiles / "c.dockerfile", "FROM ubuntu\n")

    def crashing_hadolint(paths, options=()):
        if crash in paths:
            raise RuntimeError("Hadolint failed: Index too large")
        return [{"file": path, "code": "DL3006", "level": "warning"} for path in paths]

    monkeypatch.setattr(executor, "_call_hadolint", crashing_hadolint)
    results = executor.run_hadolint(write(tmp_path / "none.txt", executor.NO_DIFFERENCES + "\n"),
                                    str(dockerfiles))
    assert results["FilePath"].tolist() == [a, b]
    monkeypatch.setattr(executor, "_call_hadolint", fake_hadolint)

    # Rule files that do not exist or do not list rules, and missing folders.
    with pytest.raises(FileNotFoundError):
        executor.run_hadolint(str(tmp_path / "missing.txt"), str(dockerfiles))
    with pytest.raises(ValueError):
        executor.run_hadolint(write(tmp_path / "bad.txt", "DL3002\nnot a rule\n"), str(dockerfiles))
    with pytest.raises(FileNotFoundError):
        executor.run_hadolint(rules, str(tmp_path / "no-folder"))
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError):
        executor.run_hadolint(rules, str(tmp_path / "empty"))


def test_write_csv(tmp_path):
    out_path = tmp_path / "new-folder" / "results.csv"
    results = pd.DataFrame([["dockerfiles/a/Dockerfile", "warning", "DL3002", 2]],
                           columns=executor.CSV_HEADERS)

    assert executor.write_csv(results, str(out_path)) == str(out_path)
    assert out_path.read_text().splitlines() == ["FilePath,DefaultSeverity,RULEID,COUNT",
                                                 "dockerfiles/a/Dockerfile,warning,DL3002,2"]

    # No findings still gives a CSV with the headers.
    executor.write_csv(pd.DataFrame(columns=executor.CSV_HEADERS), str(out_path))
    assert out_path.read_text() == "FilePath,DefaultSeverity,RULEID,COUNT\n"

    with pytest.raises(ValueError):
        executor.write_csv([["a", "warning", "DL3002", 2]], str(out_path))
    with pytest.raises(ValueError):
        executor.write_csv(results.drop(columns=["COUNT"]), str(out_path))
