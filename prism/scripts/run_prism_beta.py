"""Launch the private local beta without shadowing the prism_beta package."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from prism_beta.app import main
if __name__ == '__main__':
    raise SystemExit(main())
