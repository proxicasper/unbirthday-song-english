"""Where every project file lives. Scripts call path_of("name") so they work from any folder.

Layout (project root = parent of tools/):
  tools/         python scripts            tests/    unit tests (python3 -m unittest discover -s tests)
  data/          extracted script data     translations/  English drafts and your edits
  game/          original sn.bin + its decompressed copy (never overwrite)
  builds/        patched sn.bin outputs    reports/  generated reports/logs
  docs/          changelog, old log        archive/  unused old files
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FOLDERS = {
    "data": [
        "translation_input.tsv", "occurrences.json", "opcode_lengths_partial.json",
        "names_glossary.tsv", "names_glossary.tsv.bak", "junk_ids.txt",
        "sn_script_japanese.tsv", "needs_translation.tsv", "ui_strings.tsv",
    ],
    "translations": [
        "translations.tsv", "polished.tsv", "my_edits.tsv",
        "translations_additions.tsv", "translations_editor_version.tsv", "ui_translations.tsv",
    ],
    "game": ["sn_installed.bin", "sn_decompressed.bin"],
    "reports": [
        "patch_report.tsv", "subfile_build_status.tsv", "review.tsv", "failures.tsv",
        "polish_changes.tsv", "polish_review.tsv", "polish_failures.tsv",
        "audit.tsv", "audit_ids.txt", "review_table.tsv", "too_long_lines.tsv",
    ],
}
_WHERE = {name: folder for folder, names in FOLDERS.items() for name in names}


def path_of(name):
    """Absolute path of a known project file (unknown names resolve to the project root)."""
    return os.path.join(ROOT, _WHERE.get(name, ""), name)
