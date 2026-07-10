from __future__ import annotations

import hashlib
import json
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
        artifact_ref = ArtifactRef(
            artifact_id=artifact_id,
            kind=kind,
            path=str(path),
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            metadata=metadata or {},
        )
        (artifact_dir / "metadata.json").write_text(
            json.dumps(
                {
                    "artifact_id": artifact_ref.artifact_id,
                    "kind": artifact_ref.kind,
                    "path": artifact_ref.path,
                    "content_hash": artifact_ref.content_hash,
                    "metadata": artifact_ref.metadata,
                },
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        return artifact_ref

    def read_text(self, artifact_id: str, start: int | None = None, end: int | None = None) -> str:
        content_path = self.root / artifact_id / "content"
        if not content_path.exists():
            raise KeyError(f"unknown artifact: {artifact_id}")
        return content_path.read_text(encoding="utf-8")[start:end]

    def list_refs(self, kind: str | None = None) -> list[ArtifactRef]:
        refs = []
        for artifact_dir in sorted(self.root.iterdir()):
            metadata_path = artifact_dir / "metadata.json"
            if not metadata_path.exists():
                continue
            payload = json.loads(metadata_path.read_text(encoding="utf-8"))
            ref = ArtifactRef(
                artifact_id=str(payload["artifact_id"]),
                kind=str(payload["kind"]),
                path=str(payload["path"]),
                content_hash=str(payload["content_hash"]),
                metadata=dict(payload.get("metadata", {})),
            )
            if kind is None or ref.kind == kind:
                refs.append(ref)
        return refs

    def exists(self, artifact_id: str) -> bool:
        return (self.root / artifact_id / "content").exists()
