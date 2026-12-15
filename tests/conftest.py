"""Make the copy's own modules importable regardless of where pytest is invoked from.

Without this, `python -m pytest` from the parent folder would import the
original repo's same-named modules instead of this copy's.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
