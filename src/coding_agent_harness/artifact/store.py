from __future__ import annotations

import hashlib
from pathlib import Path

from coding_agent_harness.core.contracts import ArtifactRef


class FileArtifactStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def write_text(self, artifact_id: str, kind: str, content: str, metadata: dict[str, object] | None = None) -> ArtifactRef:
        artifact_dir = self.root / artifact_id
        artifact_dir.mkdir(parents=True, exist_ok=True)
        path = artifact_dir / "content"
        path.write_text(content, encoding="utf-8")
        return ArtifactRef(
            artifact_id=artifact_id,
            kind=kind,
            path=str(path),
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            metadata=metadata or {},
        )
