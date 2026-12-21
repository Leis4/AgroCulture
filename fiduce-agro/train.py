"""Совместимая обёртка: обучение перенесено в ml/training/train_advisor.py."""
import pathlib
import runpy

runpy.run_path(
    str(pathlib.Path(__file__).resolve().parent.parent / "ml" / "training" / "train_advisor.py"),
    run_name="__main__",
)
