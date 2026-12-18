"""The reference project's adapter: the 11 CSVs are already canonical, so this one copies
each file unchanged into staging.<file name>. It is the identity case of the contract."""

from pathlib import Path

from sqlalchemy.orm import Session

from delivery_assurance.adapters.contract import CANONICAL, Staged, add_source_file, write_staging
from delivery_assurance.staging import REPO_ROOT, read_csv

DATA_DIR = REPO_ROOT / "Capstone4_AI_Delivery_Assurance_Test_Engineering_Dataset" / "data"


class ReferenceAdapter:
    key = "REFERENCE"
    name = "Reference CSVs"
    kind = "reference_csv"

    def __init__(self, data_dir: Path = DATA_DIR):
        self.data_dir = data_dir

    def stage(self, session: Session, run_id: int) -> Staged:
        staged = Staged()
        for path in sorted(self.data_dir.glob("*.csv")):
            header, rows = read_csv(path)
            if header != CANONICAL.get(path.stem):
                raise ValueError(f"{path.name}: header is not the canonical one for {path.stem}")
            file_id = add_source_file(session, run_id, path, len(rows))
            write_staging(session, path.stem, [
                {"source_file_id": file_id, "source_row": i, **row}
                for i, row in enumerate(rows, start=1)])
            staged.supplied.append(path.stem)
        return staged
