"""Runs Task 1 -> 2 -> 3 for two PDFs. Owner: Person C (integration).

Usage: main <first.pdf> <second.pdf> [dockerfiles-folder]

Everything Task 3 needs (Hadolint, the Dockerfiles) is checked before Task 1 starts,
because Task 1 takes about an hour per PDF on a laptop CPU.
"""

import os
import shutil
import sys

import comparator
import executor
import extractor

OUTPUT_DIR = "outputs"
DOCKERFILES_DIR = "dockerfiles"


def run_task1(pdf_path_1, pdf_path_2, output_dir=OUTPUT_DIR):
    """Run Task 1, return the paths of the two KDE YAML files.

    If both paths are the same PDF, its KDEs are extracted only once, so the comparison
    finds no differences and Gemma is not run twice on the same document.
    """
    if os.path.realpath(pdf_path_1) != os.path.realpath(pdf_path_2):
        return extractor.run(pdf_path_1, pdf_path_2, output_dir)
    text, _ = extractor.load_documents(pdf_path_1, pdf_path_2)
    name = os.path.splitext(os.path.basename(pdf_path_1))[0]
    _, records = extractor.extract_kdes(text, name, output_dir)
    extractor.dump_llm_outputs(records, os.path.join(output_dir, f"{name}-{name}-llm-outputs.txt"))
    yaml_path = os.path.join(output_dir, f"{name}-kdes.yaml")
    return [yaml_path, yaml_path]


def check_inputs(pdf_path_1, pdf_path_2, dockerfiles_dir):
    """Raise an error now if any input of Tasks 1-3 is missing or invalid."""
    extractor.load_documents(pdf_path_1, pdf_path_2)
    executor._find_dockerfiles(dockerfiles_dir)
    if shutil.which("hadolint") is None:
        raise FileNotFoundError("Hadolint is not installed or not on PATH (see README.md)")


def main(argv):
    if len(argv) not in (2, 3):
        print("Usage: main <first.pdf> <second.pdf> [dockerfiles-folder]")
        return 1
    pdf_path_1, pdf_path_2 = argv[0], argv[1]
    dockerfiles_dir = argv[2] if len(argv) == 3 else DOCKERFILES_DIR
    try:
        check_inputs(pdf_path_1, pdf_path_2, dockerfiles_dir)
        print("Task 1: extracting key data elements with Gemma (this can take a while)...")
        yaml_paths = run_task1(pdf_path_1, pdf_path_2)
        print("Task 2: comparing", *yaml_paths)
        text_paths = comparator.run(*yaml_paths, output_dir=OUTPUT_DIR)
        print("Task 3: running Hadolint on", dockerfiles_dir)
        result_paths = executor.run(*text_paths, dockerfiles_dir=dockerfiles_dir, output_dir=OUTPUT_DIR)
    except (ValueError, OSError, RuntimeError) as error:
        print(f"Error: {error}")
        if "gated repo" in str(error):
            print("Gemma-3 needs a Hugging Face account that accepted its license: open "
                  "https://huggingface.co/google/gemma-3-1b-it, accept it, then run `hf auth login`.")
        return 1
    print("Done. Outputs:", *yaml_paths, *text_paths, *result_paths, sep="\n  ")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
