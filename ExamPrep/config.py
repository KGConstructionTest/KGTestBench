"""Preparation paths using the source collector's shared runtime settings."""

from pathlib import Path

from ExamSource.config import SETTINGS


EXAM_PREP_FILE = SETTINGS.output_file.with_name("exam_prep.json")
NLTK_DATA_DIR = Path(__file__).resolve().parents[1] / ".nltk_data"
