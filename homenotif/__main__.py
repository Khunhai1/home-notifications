import sys

from .cli import main
from .safelog import describe

try:
    main()
except Exception as e:
    sys.exit(f"failed: {describe(e)}")
