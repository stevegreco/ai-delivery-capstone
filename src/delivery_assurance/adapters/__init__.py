"""Source adapters (W7-02). Each one fills the canonical staging tables for one project.

ADAPTERS is the order rebuild-db loads projects in. REFERENCE stays first, so its rows keep
the same ids they had before other projects existed.
"""

from delivery_assurance.adapters.contract import Adapter
from delivery_assurance.adapters.reference import ReferenceAdapter

ADAPTERS: list[Adapter] = [ReferenceAdapter()]
