"""Source adapters (W7-02). Each one fills the canonical staging tables for one project.

ADAPTERS is the order rebuild-db loads projects in. REFERENCE stays first, so its rows keep
the same ids they had before other projects existed.
"""

from pathlib import Path

from delivery_assurance.adapters.contract import Adapter
from delivery_assurance.adapters.reference import ReferenceAdapter
from delivery_assurance.adapters.tabular import TabularAdapter

HERE = Path(__file__).parent

ADAPTERS: list[Adapter] = [
    ReferenceAdapter(),
    TabularAdapter(HERE / "set_a.toml"),
    TabularAdapter(HERE / "set_b.toml"),
    TabularAdapter(HERE / "set_c.toml"),
    TabularAdapter(HERE / "demo.toml"),   # synthetic, for the §26 walkthrough (W8-02)
]
