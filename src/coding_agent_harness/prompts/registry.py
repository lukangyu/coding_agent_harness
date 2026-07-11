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
        self._templates: dict[tuple[str, str], PromptTemplate] = {}

    def load_directory(self, root: str | Path) -> "PromptRegistry":
        for path in sorted(Path(root).rglob("*.md")):
            template = self._load_file(path)
            key = (template.template_id, template.version)
            if key in self._templates:
                raise ValueError(f"duplicate prompt template: {template.template_id}@{template.version}")
            self._templates[key] = template
        return self

    def load_builtin(self) -> "PromptRegistry":
        return self.load_directory(Path(__file__).parent / "templates")

    def get(self, template_id: str, version: str | None = None) -> PromptTemplate:
        if version is not None:
            return self._templates[(template_id, version)]
        candidates = [template for template in self._templates.values() if template.template_id == template_id]
        if not candidates:
            raise KeyError(template_id)
        return max(candidates, key=lambda template: self._version_sort_key(template.version))

    def resolve_ref(self, prompt_ref: str) -> PromptTemplate:
        if not isinstance(prompt_ref, str) or "@" not in prompt_ref:
            raise ValueError("invalid prompt reference")
        template_id, version = prompt_ref.rsplit("@", 1)
        if not template_id.strip() or not version.strip():
            raise ValueError("invalid prompt reference")
        return self.get(template_id, version=version)

    def list(self, kind: str | None = None) -> list[PromptTemplate]:
        values = self._templates.values()
        if kind is not None:
            values = [template for template in values if template.kind == kind]
        return sorted(values, key=lambda template: (template.template_id, self._version_sort_key(template.version)))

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

    def _version_sort_key(self, version: str) -> tuple[int, int | str]:
        if version.isdigit():
            return (0, int(version))
        return (1, version)
