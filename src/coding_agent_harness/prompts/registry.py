from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PromptTemplate:
    template_id: str
    version: str
    kind: str
    content: str
    path: str
    content_hash: str


class PromptRegistry:
    def __init__(self) -> None:
        self._templates: dict[str, PromptTemplate] = {}

    def load_directory(self, root: str | Path) -> "PromptRegistry":
        for path in sorted(Path(root).rglob("*.md")):
            template = self._load_file(path)
            self._templates[template.template_id] = template
        return self

    def get(self, template_id: str) -> PromptTemplate:
        return self._templates[template_id]

    def list(self, kind: str | None = None) -> list[PromptTemplate]:
        values = self._templates.values()
        if kind is not None:
            values = [template for template in values if template.kind == kind]
        return sorted(values, key=lambda template: template.template_id)

    def _load_file(self, path: Path) -> PromptTemplate:
        text = path.read_text(encoding="utf-8")
        metadata: dict[str, str] = {}
        content = text
        if text.startswith("---"):
            _, frontmatter, content = text.split("---", 2)
            for line in frontmatter.strip().splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    metadata[key.strip()] = value.strip()
        template_id = metadata.get("template_id", path.stem)
        version = metadata.get("version", "1")
        kind = metadata.get("kind", path.parent.name)
        return PromptTemplate(
            template_id=template_id,
            version=version,
            kind=kind,
            content=content.strip(),
            path=str(path),
            content_hash=hashlib.sha256(content.strip().encode("utf-8")).hexdigest(),
        )
