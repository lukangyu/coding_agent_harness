from __future__ import annotations

import shlex
from dataclasses import dataclass
from pathlib import PurePath
from typing import Protocol


@dataclass(frozen=True)
class CommandRiskAssessment:
    decision: str
    reason_code: str
    risk_class: str


class CommandRiskStrategy(Protocol):
    def classify(
        self,
        command: str,
        *,
        purpose: str | None,
    ) -> CommandRiskAssessment:
        ...


class CommandRiskClassifier:
    VALID_PURPOSES = {"test", "lint", "typecheck", "build"}
    READ_ONLY_EXECUTABLES = {
        "echo",
        "file",
        "grep",
        "head",
        "ls",
        "printf",
        "pwd",
        "rg",
        "stat",
        "tail",
        "tree",
        "true",
        "false",
        "wc",
        "which",
        "whereis",
    }
    SAFE_GIT_SUBCOMMANDS = {
        "diff",
        "grep",
        "log",
        "ls-files",
        "rev-parse",
        "show",
        "status",
    }
    FEEDBACK_EXECUTABLES = {
        "cmake",
        "dotnet",
        "eslint",
        "gradle",
        "gradlew",
        "make",
        "mvn",
        "mvnw",
        "mypy",
        "ninja",
        "pyright",
        "pytest",
        "py.test",
        "ruff",
        "shellcheck",
        "tsc",
    }
    SAFE_PYTHON_MODULES = {"compileall", "mypy", "pytest", "ruff", "unittest"}
    DESTRUCTIVE_EXECUTABLES = {
        "chmod",
        "chown",
        "dd",
        "kill",
        "killall",
        "mkfs",
        "mount",
        "pkill",
        "reboot",
        "rm",
        "rmdir",
        "shred",
        "shutdown",
        "sudo",
        "systemctl",
        "umount",
    }
    NETWORK_EXECUTABLES = {
        "curl",
        "ftp",
        "nc",
        "ncat",
        "scp",
        "sftp",
        "ssh",
        "telnet",
        "wget",
    }
    SENSITIVE_ENV_EXECUTABLES = {"env", "export", "printenv", "set"}

    def classify(self, command: str, *, purpose: str | None) -> CommandRiskAssessment:
        normalized = " ".join(command.strip().lower().split())
        if self._matches_critical_pattern(normalized):
            return self._approval("destructive_command", "destructive")
        if self._contains_sensitive_path(command):
            return self._approval("sensitive_path", "sensitive")
        if self._has_active_shell_composition(command):
            return self._approval("shell_composition", "shell_composition")

        try:
            tokens = shlex.split(command, posix=True)
        except ValueError:
            return self._approval("malformed_command", "malformed")
        if not tokens:
            return self._approval("malformed_command", "malformed")

        executable = PurePath(tokens[0]).name.lower()
        lowered = [token.lower() for token in tokens]

        if executable in self.SENSITIVE_ENV_EXECUTABLES:
            return self._approval("sensitive_environment", "sensitive")
        if executable in self.DESTRUCTIVE_EXECUTABLES:
            return self._approval("destructive_command", "destructive")
        if executable == "find" and any(
            token in {"-delete", "-exec", "-execdir", "-ok", "-okdir"}
            for token in lowered[1:]
        ):
            return self._approval("destructive_command", "destructive")
        if executable in self.NETWORK_EXECUTABLES:
            return self._approval("network_command", "network")
        if self._is_publish_command(executable, lowered):
            return self._approval("publish_command", "publish")
        if self._is_dynamic_execution(executable, lowered):
            return self._approval("dynamic_execution", "dynamic_execution")

        if executable in self.READ_ONLY_EXECUTABLES:
            return self._allow("allowed_read_only", "read_only")
        if executable == "find":
            return self._allow("allowed_read_only", "read_only")
        if executable == "git":
            if len(lowered) > 1 and lowered[1] in self.SAFE_GIT_SUBCOMMANDS:
                return self._allow("allowed_read_only", "read_only")
            return self._approval("unknown_command", "unknown")

        if self._is_feedback_shape(executable, lowered):
            if purpose not in self.VALID_PURPOSES:
                return self._approval("feedback_purpose_required", "feedback")
            return self._allow("allowed_feedback", "feedback")

        return self._approval("unknown_command", "unknown")

    def _matches_critical_pattern(self, normalized: str) -> bool:
        return any(
            fragment in normalized
            for fragment in (
                "rm -rf /",
                "rm -rf /*",
                "mkfs",
                "shutdown",
                "reboot",
                ":(){",
                "dd if=",
            )
        )

    def _contains_sensitive_path(self, command: str) -> bool:
        lowered = command.lower().replace("\\", "/")
        if ".coding-agent/credentials.json" in lowered:
            return True
        try:
            tokens = shlex.split(command, posix=True)
        except ValueError:
            tokens = command.split()
        return any(PurePath(token).name.lower() == ".env" for token in tokens)

    def _has_active_shell_composition(self, command: str) -> bool:
        quote: str | None = None
        index = 0
        while index < len(command):
            char = command[index]
            if quote == "'":
                if char == "'":
                    quote = None
                index += 1
                continue
            if quote == '"':
                if char == "\\":
                    index += 2
                    continue
                if char == '"':
                    quote = None
                    index += 1
                    continue
                if char == "`" or command.startswith("$(", index):
                    return True
                index += 1
                continue
            if char == "\\":
                index += 2
                continue
            if char in {"'", '"'}:
                quote = char
                index += 1
                continue
            if char in {"|", ";", "&", "<", ">", "`", "\n", "\r"}:
                return True
            if command.startswith("$(", index):
                return True
            index += 1
        return False

    def _is_publish_command(self, executable: str, tokens: list[str]) -> bool:
        if executable == "git" and "push" in tokens[1:]:
            return True
        if executable in {"npm", "pnpm", "yarn", "cargo"} and "publish" in tokens[1:]:
            return True
        if executable == "twine" and "upload" in tokens[1:]:
            return True
        if executable == "docker" and "push" in tokens[1:]:
            return True
        if executable == "gh" and any(token in {"release", "pr"} for token in tokens[1:]):
            return True
        return False

    def _is_dynamic_execution(self, executable: str, tokens: list[str]) -> bool:
        if executable in {"bash", "dash", "sh", "zsh"} and "-c" in tokens[1:]:
            return True
        if executable in {"node", "nodejs"} and any(
            token in {"-e", "--eval"} for token in tokens[1:]
        ):
            return True
        if executable.startswith("python") and "-c" in tokens[1:]:
            return True
        return executable in {"eval", "source"}

    def _is_feedback_shape(self, executable: str, tokens: list[str]) -> bool:
        if executable in self.FEEDBACK_EXECUTABLES:
            return True
        if executable.startswith("python"):
            return len(tokens) > 2 and tokens[1] == "-m" and tokens[2] in self.SAFE_PYTHON_MODULES
        if executable in {"npm", "pnpm", "yarn"}:
            return len(tokens) > 1 and tokens[1] in {"build", "lint", "run", "test", "typecheck"}
        if executable == "cargo":
            return len(tokens) > 1 and tokens[1] in {"build", "check", "clippy", "fmt", "test"}
        if executable == "go":
            return len(tokens) > 1 and tokens[1] in {"build", "fmt", "test", "vet"}
        return False

    def _allow(self, reason_code: str, risk_class: str) -> CommandRiskAssessment:
        return CommandRiskAssessment(
            decision="allow",
            reason_code=reason_code,
            risk_class=risk_class,
        )

    def _approval(self, reason_code: str, risk_class: str) -> CommandRiskAssessment:
        return CommandRiskAssessment(
            decision="approval_required",
            reason_code=reason_code,
            risk_class=risk_class,
        )
