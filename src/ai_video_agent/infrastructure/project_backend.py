import re
from pathlib import PurePosixPath

from deepagents.backends import FilesystemBackend
from deepagents.backends.protocol import DeleteResult, EditResult, WriteResult


class VideoProjectBackend(FilesystemBackend):
    """只允许 Agent 写入工程契约中的文本文件。"""

    writable_root = PurePosixPath("/video-project")
    root_source_files = frozenset({
        ".gitignore", "build-report.md", "hyperframes.json", "index.html", "meta.json", "package.json",
    })
    scene_source = re.compile(r"scene-0[1-6]\.html")

    @classmethod
    def _can_write(cls, file_path: str) -> bool:
        path = PurePosixPath("/" + file_path.lstrip("/"))
        return (
            path.parent == cls.writable_root and path.name in cls.root_source_files
        ) or (
            path.parent == cls.writable_root / "compositions"
            and cls.scene_source.fullmatch(path.name) is not None
        )

    def write(self, file_path: str, content: str) -> WriteResult:
        if not self._can_write(file_path):
            return WriteResult(
                error=(
                    f"Permission denied: '{file_path}' is read-only. "
                    "Only declared project source files can be written."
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
                    "Only declared project source files can be edited."
                )
            )
        return super().edit(file_path, old_string, new_string, replace_all)

    def delete(self, file_path: str) -> DeleteResult:
        if not self._can_write(file_path):
            return DeleteResult(
                error=(
                    f"Permission denied: '{file_path}' is read-only. "
                    "Only declared project source files can be deleted."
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


class VideoTechnicalRepairBackend(VideoProjectBackend):
    """只在工程副本中写入源码，诊断和资产路径保持只读。"""

    writable_root = PurePosixPath("/")
    root_source_files = VideoProjectBackend.root_source_files | {"index.motion.json"}
    scene_source = re.compile(r"scene-0[1-6]\.(html|motion\.json)")

    def delete(self, file_path: str) -> DeleteResult:
        return DeleteResult(error="技术修复只能新建或编辑工程源码。")
