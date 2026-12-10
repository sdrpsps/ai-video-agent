from pathlib import PurePosixPath

from deepagents.backends import FilesystemBackend
from deepagents.backends.protocol import DeleteResult, EditResult, WriteResult


class VideoProjectBackend(FilesystemBackend):
    """只允许 Agent 改写 /video-project/，其余工作区文件保持只读。"""

    writable_root = PurePosixPath("/video-project")

    @classmethod
    def _can_write(cls, file_path: str) -> bool:
        normalized = PurePosixPath("/" + file_path.lstrip("/"))
        return normalized == cls.writable_root or cls.writable_root in normalized.parents

    def write(self, file_path: str, content: str) -> WriteResult:
        if not self._can_write(file_path):
            return WriteResult(
                error=(
                    f"Permission denied: '{file_path}' is read-only. "
                    "Only /video-project/ can be written."
                )
            )
        return super().write(file_path, content)

    def edit(
        self,
        file_path: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
    ) -> EditResult:
        if not self._can_write(file_path):
            return EditResult(
                error=(
                    f"Permission denied: '{file_path}' is read-only. "
                    "Only /video-project/ can be edited."
                )
            )
        return super().edit(file_path, old_string, new_string, replace_all)

    def delete(self, file_path: str) -> DeleteResult:
        if not self._can_write(file_path):
            return DeleteResult(
                error=(
                    f"Permission denied: '{file_path}' is read-only. "
                    "Only /video-project/ can be deleted."
                )
            )
        return super().delete(file_path)


class VideoRevisionBackend(VideoProjectBackend):
    """审核修改限于当前工程的入口和场景 HTML。"""

    @classmethod
    def _can_write(cls, file_path: str) -> bool:
        path = PurePosixPath("/" + file_path.lstrip("/"))
        return path == cls.writable_root / "index.html" or (
            path.parent == cls.writable_root / "compositions" and path.suffix == ".html"
        )

    def delete(self, file_path: str) -> DeleteResult:
        return DeleteResult(error="审核修改只能编辑现有画面 HTML。")
