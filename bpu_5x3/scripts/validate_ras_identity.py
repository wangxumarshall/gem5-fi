#!/usr/bin/env python3
"""validate_ras_identity.py (v5.2) — thin identity-validation entry point.
Delegates to rebuild_m004_ras_audit.py (the authoritative identity audit)."""
import sys
from rebuild_m004_ras_audit import main
if __name__ == "__main__":
    sys.argv[0] = "rebuild_m004_ras_audit.py"
    main()
