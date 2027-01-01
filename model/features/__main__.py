"""``python -m model.features`` runs the core feature CLI (:func:`model.features.core.main`)."""

import sys

from model.features.core import main

if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
