import os
import re
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile


class DocumentArchive:
    """Store immutable copies keyed by the SHA-256 of their exact bytes."""

    def __init__(self, root: str | Path):
        self.root = Path(root)

    def save(self, data: bytes) -> str:
        version = sha256(data).hexdigest()
        self.root.mkdir(parents=True, exist_ok=True)
        destination = self.root / version
        if destination.exists():
            if destination.read_bytes() != data:
                raise ValueError("archived document differs from its recorded version")
        else:
            with NamedTemporaryFile(dir=self.root, delete=False) as file:
                staged = Path(file.name)
                try:
                    file.write(data)
                    file.close()
                    os.replace(staged, destination)
                finally:
                    staged.unlink(missing_ok=True)
        return version

    def reopen(self, evidence: dict) -> tuple[bytes, str]:
        """Return original bytes and their line or JSON pointer locator."""
        version = evidence.get("attributes", {}).get("document_version")
        if not isinstance(version, str) or re.fullmatch(r"[0-9a-f]{64}", version) is None:
            raise ValueError("evidence has no archived document version")
        data = (self.root / version).read_bytes()
        if sha256(data).hexdigest() != version:
            raise ValueError("archived document differs from its recorded version")
        return data, evidence["source_ref"].rsplit("#", 1)[-1]
