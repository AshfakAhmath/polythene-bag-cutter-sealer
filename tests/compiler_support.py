"""Compiler paths for current firmware tests; no retired-project dependency."""
import os
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[1]
CODEBLOCKS=Path(r"C:\Program Files\CodeBlocks\MinGW\bin\g++.exe")
COMPILER=os.environ.get("BENCH_CXX") or (str(CODEBLOCKS) if CODEBLOCKS.exists() else shutil.which("g++"))
