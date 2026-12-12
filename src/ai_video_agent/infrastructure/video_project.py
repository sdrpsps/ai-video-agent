"""视频工程的本地管理与确定性验收。

这个模块不负责让模型“设计”视频，也不负责调用 DeepAgent。
它专门处理普通 Python 更擅长的两类事情：

1. 在生成前安全地准备固定输出目录；
2. 在生成后按照 VideoSpec 和音频清单精确检查真实文件。
"""

import json
import re
import shutil
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from math import isclose, isfinite
from pathlib import Path

from ai_video_agent.domain.audio_manifest import AudioManifest
from ai_video_agent.domain.schemas import VideoSpec
from ai_video_agent.domain.video_spec_artifact import parse_video_spec_markdown
from ai_video_agent.infrastructure.audio_assets import (
    load_audio_manifest,
    project_audio_directory,
    validate_manifest_against_spec,
)
from ai_video_agent.infrastructure.run_workspace import RunPaths


@dataclass(frozen=True)
class VideoProjectSummary:
    """验收通过后返回给命令入口的精简摘要。

    frozen=True 表示创建后不允许再改字段，避免“已验收结果”被意外篡改。
    """

    project_path: str
    scene_ids: tuple[str, ...]
    duration_seconds: float


class VideoProjectValidationError(ValueError):
    """标记当前错误是否能通过编辑工程源码修复。"""

    def __init__(self, message: str, *, repairable: bool) -> None:
        super().__init__(message)
        self.repairable = repairable


class _TagCollector(HTMLParser):
    """收集标签、父节点和字幕文本，用于静态检查工程结构。"""

    _void_tags = frozenset(
        "area base br col embed hr img input link meta param source track wbr".split()
    )

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[dict[str, str]] = []
        self.parents: dict[int, dict[str, str]] = {}
        self.subtitle_text: dict[int, list[str]] = {}
        self._open_tags: list[dict[str, str]] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        # HTMLParser 把属性交给我们时是二元组列表，先转成字典方便后续按名字查找。
        # 属性可能没有值，这里统一转成空字符串，避免后续处理 None。
        values = {name: value or "" for name, value in attrs}
        # 标签名原本不在 attrs 中，用一个内部键一起保存，便于区分 main、section 等元素。
        values["__tag__"] = tag
        self.tags.append(values)
        if self._open_tags:
            self.parents[id(values)] = self._open_tags[-1]
        if values.get("data-role") == "subtitle":
            self.subtitle_text[id(values)] = []
        if tag not in self._void_tags:
            self._open_tags.append(values)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self._open_tags) - 1, -1, -1):
            if self._open_tags[index]["__tag__"] == tag:
                del self._open_tags[index:]
                break

    def handle_data(self, data: str) -> None:
        for tag in reversed(self._open_tags):
            if tag["__tag__"] in {"style", "script"}:
                break
            text = self.subtitle_text.get(id(tag))
            if text is not None:
                text.append(data)


def reset_video_project_directory(paths: RunPaths) -> None:
    """清空当前任务的输出目录，避免旧场景残留。"""

    project_path = paths.video_project
    # 只清理当前运行目录下的直接子目录。
    if project_path.parent != paths.root or project_path.is_symlink():
        raise RuntimeError("拒绝清理非预期的视频工程目录")

    # 必须整体清理，而不是覆盖同名文件。
    # 例如上一轮有 scene-04，这一轮只有三幕，仅覆盖会让旧 scene-04 继续留在工程中。
    if project_path.exists():
        shutil.rmtree(project_path)

    # 清理后立即重建空目录，让 Agent 后续可以直接在其中写文件。
    project_path.mkdir()


def load_video_spec(paths: RunPaths) -> VideoSpec:
    """读取 Markdown VideoSpec，并转换为稳定的业务对象。"""

    try:
        if paths.video_spec.is_symlink():
            raise ValueError("video-spec.md 必须位于当前任务内")
        markdown = paths.video_spec.read_text(encoding="utf-8")
    except OSError as error:
        # 把底层读取错误转成课程领域中更容易理解的错误，同时保留原始异常链。
        raise ValueError(f"无法读取 video-spec.md：{error}") from error

    # 后续校验统一使用 VideoSpec/场景对象，不在每个函数里重复解析 Markdown。
    return parse_video_spec_markdown(markdown)


def _require_files(spec: VideoSpec, project_path: Path) -> None:
    """确认顶层固定文件和每幕场景文件都已落盘。"""

    # 这些是每个 HyperFrames 工程都必须拥有的固定文件。
    required = {
        project_path / "index.html",
        project_path / "package.json",
        project_path / "hyperframes.json",
        project_path / "meta.json",
        project_path / ".gitignore",
        project_path / "build-report.md",
    }

    scenes = {
        project_path / "compositions" / f"{scene.scene_id}.html"
        for scene in spec.scenes
    }
    if any(path.is_symlink() for path in (*required, *scenes)):
        raise VideoProjectValidationError("工程源码不能是符号链接", repairable=False)

    # 错误信息只显示相对于 video-project 的路径，学生更容易在工程树中定位。
    missing = sorted(
        path.relative_to(project_path).as_posix()
        for path in required | scenes
        if not path.is_file()
    )
    if missing:
        raise VideoProjectValidationError(
            "视频工程缺少文件：" + "、".join(missing),
            repairable=all(path.is_file() for path in scenes),
        )


def _load_json(project_path: Path, filename: str, required: str) -> dict[str, object]:
    """读取一个顶层 JSON 配置，并确保其根结构是对象。"""

    path = project_path / filename
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        # 同时捕获“文件读不到”和“JSON 语法错误”，对上层都表示配置不可用。
        raise ValueError(f"{filename} 不是可读取的 JSON：{error}。{required}") from error

    # package.json 等配置的顶层应该是 { ... }，不接受数组、字符串或数字。
    if not isinstance(value, dict):
        raise ValueError(f"{filename} 顶层必须是对象。{required}")
    return value


def _validate_configuration(project_path: Path) -> None:
    """检查工程配置是否遵守本课锁定的 HyperFrames 契约。"""

    package = _load_json(
        project_path, "package.json", "scripts 须包含锁定 HyperFrames 0.9.19 的 dev、timeline、snapshot 和 render。"
    )
    scripts = package.get("scripts")
    if not isinstance(scripts, dict):
        raise ValueError("package.json 缺少 scripts")

    # 工程入口命令都必须显式锁定课程指定版本，
    # 避免不同时间运行时拉取到不同 CLI 版本，导致行为不可复现。
    for name in ("dev", "timeline", "snapshot", "render"):
        command = scripts.get(name)
        if not isinstance(command, str) or "hyperframes@0.9.19" not in command:
            raise ValueError(f"package.json 的 {name} 没有锁定 HyperFrames 0.9.19")

    config = _load_json(project_path, "hyperframes.json", "authoringSkill 须为 general-video。")
    # authoringSkill 记录这个工程采用哪套创作规范，不是 Python 导入路径。
    if config.get("authoringSkill") != "general-video":
        raise ValueError("hyperframes.json 缺少 general-video authoringSkill")

    meta = _load_json(project_path, "meta.json", "必须包含字符串 id 和 name。")
    # id 和 name 是工程的最小身份信息，不只检查键存在，还要检查值的类型。
    if not isinstance(meta.get("id"), str) or not isinstance(meta.get("name"), str):
        raise ValueError("meta.json 必须包含字符串 id 和 name")


def _float_attr(tag: dict[str, str], name: str, label: str) -> float:
    """取出 HTML 数值属性，统一处理缺失值和非法数字。"""

    try:
        value = float(tag[name])
    except (KeyError, ValueError) as error:
        raise ValueError(f"{label} 缺少有效的 {name}") from error
    if not isfinite(value):
        raise ValueError(f"{label} 缺少有效的 {name}")
    return value


def _validate_time_attr(
    tag: dict[str, str], name: str, expected: float, label: str
) -> None:
    # 音频清单以毫秒为单位取整，容差仅用于浮点数表示。
    if not isclose(_float_attr(tag, name, label), expected, rel_tol=0, abs_tol=1e-6):
        raise ValueError(f"{label} 的 {name} 应为 {expected:g} 秒")


def _validate_audio_assets(manifest: AudioManifest, paths: RunPaths) -> None:
    target_root = project_audio_directory(paths)
    expected = {f"{scene.scene_id}.wav" for scene in manifest.scenes}
    if not target_root.is_dir() or {path.name for path in target_root.iterdir()} != expected:
        raise ValueError("视频工程的音频资产集合与清单不一致")
    for scene in manifest.scenes:
        source = paths.root / scene.audio_path
        target = target_root / source.name
        if target.is_symlink() or not target.is_file() or target.read_bytes() != source.read_bytes():
            raise ValueError(f"{scene.scene_id} 的工程音频与原始 WAV 不一致")


def _validate_index(manifest: AudioManifest, project_path: Path) -> None:
    """检查顶层 Composition、场景挂载关系和全局时间窗口。"""

    source = (project_path / "index.html").read_text(encoding="utf-8")
    if re.search(r"https?://", source, flags=re.IGNORECASE):
        raise ValueError("index.html 不得依赖网络资源")

    # 先解析标签属性，后面的检查就不需要用正则表达式猜测 HTML 结构。
    collector = _TagCollector()
    collector.feed(source)
    if not any(
        tag["__tag__"] == "script" and tag.get("src") == "vendor/gsap.min.js"
        for tag in collector.tags
    ):
        raise ValueError("index.html 必须从 vendor/gsap.min.js 加载 GSAP")

    # 顶层必须只有一个 video-root；没有它无法渲染，多个则会让入口不明确。
    roots = [
        tag
        for tag in collector.tags
        if tag.get("data-composition-id") == "video-root"
        and tag.get("__tag__") == "main"
    ]
    if len(roots) != 1:
        raise ValueError("index.html 必须有且只有一个 video-root")
    root = roots[0]

    # 本课统一使用 1080×1920 竖屏，顶层时长使用实测配音总时长。
    if root.get("data-width") != "1080" or root.get("data-height") != "1920":
        raise ValueError("video-root 必须使用 1080×1920 画布")
    _validate_time_attr(root, "data-duration", manifest.total_duration_seconds, "video-root")

    hosts = [tag for tag in collector.tags if tag.get("data-composition-src")]
    voices = [tag for tag in collector.tags if tag["__tag__"] == "audio"]

    if len(hosts) != len(manifest.scenes):
        raise ValueError("index.html 的场景挂载数量与音频清单不一致")
    if len(voices) != len(manifest.scenes):
        raise ValueError("index.html 的配音数量与音频清单不一致")

    start = 0.0
    for scene in manifest.scenes:
        expected_src = f"compositions/{scene.scene_id}.html"

        # 场景 ID 和源文件必须同时匹配，防止 scene-01 错挂到 scene-02.html。
        matches = [
            tag
            for tag in hosts
            if tag.get("data-composition-id") == scene.scene_id
            and tag.get("data-composition-src") == expected_src
        ]
        if len(matches) != 1:
            raise ValueError(f"index.html 没有正确挂载 {scene.scene_id}")
        host = matches[0]

        # clip 类是 HyperFrames 识别时间轴片段的工程契约之一。
        classes = set(host.get("class", "").split())
        if "clip" not in classes:
            raise ValueError(f"{scene.scene_id} 的挂载点缺少 clip 类")
        if host.get("data-track-index") != "1":
            raise ValueError(f"{scene.scene_id} 必须位于视觉轨道 1")
        if host.get("data-width") != "1080" or host.get("data-height") != "1920":
            raise ValueError(f"{scene.scene_id} 的挂载画布必须是 1080×1920")

        voice_id = f"voice-{scene.scene_id}"
        matches = [tag for tag in voices if tag.get("id") == voice_id]
        if len(matches) != 1:
            raise ValueError(f"index.html 必须有且只有一个配音 {voice_id}")
        voice = matches[0]
        if collector.parents.get(id(voice)) is not root:
            raise ValueError(f"{voice_id} 必须直接挂载在 video-root 下")
        if voice.get("src") != f"assets/audio/{scene.scene_id}.wav" or "crossorigin" in voice:
            raise ValueError(f"{voice_id} 必须引用工程中的本地 WAV")
        if voice.get("data-track-index") != "2" or _float_attr(voice, "data-volume", voice_id) != 1:
            raise ValueError(f"{voice_id} 必须位于音频轨道 2，音量为 1")

        for tag, label in ((host, scene.scene_id), (voice, voice_id)):
            _validate_time_attr(tag, "data-start", start, label)
            _validate_time_attr(tag, "data-duration", scene.duration_seconds, label)
        start = round(start + scene.duration_seconds, 3)
    _validate_time_attr(root, "data-duration", start, "video-root")

    # 标签解析器只能检查 HTML 结构，时间轴创建和注册位于 JavaScript 中，
    # 因此这两条使用文本/正则检查。时间轴必须 paused，才能由 HyperFrames 外部驱动。
    if not re.search(r'window\.__timelines\[["\']video-root["\']\]', source):
        raise ValueError("index.html 没有注册 video-root 时间轴")
    if "gsap.timeline({ paused: true })" not in source:
        raise ValueError("index.html 没有创建暂停时间轴")


def _visible_text(source: str) -> str:
    """提取用户在画面上真正可见的文字，并忽略样式和脚本。"""

    # 先整块移除 style/script。
    # 否则模型可能把 narration 只写在 JavaScript 字符串或 CSS 注释中，
    # 简单的“全文搜索”仍会误判为画面已经展示了这段文字。
    without_code = re.sub(
        r"<(style|script)\b[^>]*>.*?</\1>",
        " ",
        source,
        flags=re.IGNORECASE | re.DOTALL,
    )

    # 再移除其他 HTML 标签，只留元素之间的文本内容。
    without_tags = re.sub(r"<[^>]+>", " ", without_code)

    # 忽略换行、缩进和普通空格，避免同一句话因 HTML 排版换行而匹配失败。
    return re.sub(r"\s+", "", unescape(without_tags))


def _validate_subtitle(
    collector: _TagCollector, root: dict[str, str], narration: str, label: str
) -> None:
    subtitles = [tag for tag in collector.tags if tag.get("data-role") == "subtitle"]
    if len(subtitles) != 1:
        raise ValueError(f"{label} 必须有且只有一个整幕字幕")
    subtitle = subtitles[0]
    text = "".join(collector.subtitle_text[id(subtitle)])
    if re.sub(r"\s+", "", text) != re.sub(r"\s+", "", narration):
        raise ValueError(f"{label} 的整幕字幕与原始口播不一致")
    element = subtitle
    while element is not root:
        if {"data-start", "data-duration", "data-hidden", "hidden"} & element.keys():
            raise ValueError(f"{label} 的整幕字幕必须贯穿整幕")
        parent = collector.parents.get(id(element))
        if parent is None:
            raise ValueError(f"{label} 的整幕字幕必须位于场景根节点内")
        element = parent


def _validate_scenes(spec: VideoSpec, manifest: AudioManifest, project_path: Path) -> None:
    """逐幕检查 Sub-composition 文件的结构、文字和局部时间轴。"""

    compositions = project_path / "compositions"
    expected = {f"{scene.scene_id}.html" for scene in spec.scenes}
    actual = {path.name for path in compositions.glob("*.html")}

    # 这里不只检查“必需文件是否存在”，而是要求实际集合与期望集合完全相等。
    # 因此既能发现缺少场景，也能发现上一轮残留的多余场景。
    if actual != expected:
        raise ValueError("compositions 中的场景文件与 VideoSpec 不完全一致")

    for scene, audio in zip(spec.scenes, manifest.scenes, strict=True):
        path = compositions / f"{scene.scene_id}.html"
        source = path.read_text(encoding="utf-8")
        if re.search(r"https?://", source, flags=re.IGNORECASE):
            raise ValueError(f"{path.name} 不得依赖网络资源")

        # Sub-composition 必须用 template 封装，让顶层工程可以加载它而不直接污染外层 DOM。
        template_match = re.search(
            r"<template(?:\s[^>]*)?>(.*?)</template>",
            source,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if not template_match:
            raise ValueError(f"{path.name} 缺少 template 包装")
        template = template_match.group(1)

        # 样式和场景脚本也要位于 template 内，保持每幕的封装边界。
        if "<style" not in template or "<script" not in template:
            raise ValueError(f"{path.name} 的 style 和 script 必须位于 template 内")

        collector = _TagCollector()
        collector.feed(template)

        # 每幕只能有一个 id=root，而且 data-composition-id 必须与 VideoSpec 场景 ID 一致。
        roots = [
            tag
            for tag in collector.tags
            if tag.get("data-composition-id") == scene.scene_id
            and tag.get("id") == "root"
        ]
        if len(roots) != 1:
            raise ValueError(f"{path.name} 的场景根节点不正确")
        root = roots[0]

        # 局部场景与顶层画布一致，时长与该幕配音一致。
        if root.get("data-width") != "1080" or root.get("data-height") != "1920":
            raise ValueError(f"{path.name} 必须使用 1080×1920 画布")
        _validate_time_attr(root, "data-duration", audio.duration_seconds, path.name)
        if any(tag["__tag__"] == "audio" for tag in collector.tags):
            raise ValueError(f"{path.name} 的配音必须挂载在 index.html")
        _validate_subtitle(collector, root, scene.narration, path.name)

        # 业务文字是否真正进入画面，不能只靠模型在最终消息中声称“已完成”。
        # 本课要求 narration 和所有 text_elements 都出现在 template 的可见文本中。
        visible = _visible_text(template)
        required_text = [scene.narration, *scene.text_elements]
        missing_text = [
            text for text in required_text if re.sub(r"\s+", "", text) not in visible
        ]
        if missing_text:
            raise ValueError(f"{path.name} 缺少业务文字：" + "、".join(missing_text))

        # 每幕的注册键必须就是它自己的 scene_id，否则顶层无法找到正确的局部时间轴。
        if not re.search(
            rf'window\.__timelines\[["\']{re.escape(scene.scene_id)}["\']\]',
            source,
        ):
            raise ValueError(f"{path.name} 没有注册匹配的时间轴")

        # “刚好一个”同时防止没有时间轴，以及多个时间轴造成驱动歧义。
        if source.count("gsap.timeline({ paused: true })") != 1:
            raise ValueError(f"{path.name} 必须创建且只创建一个暂停时间轴")


def _validate_report(spec: VideoSpec, project_path: Path) -> None:
    """检查生成报告是否如实记录场景和本课未执行的操作。"""

    report = (project_path / "build-report.md").read_text(encoding="utf-8")

    # 报告应该覆盖 VideoSpec 中的每个场景，方便人工回看生成结果。
    missing = [scene.scene_id for scene in spec.scenes if scene.scene_id not in report]
    if missing:
        raise ValueError("build-report.md 缺少场景：" + "、".join(missing))
    if "audio-manifest.json" not in report:
        raise ValueError("build-report.md 没有记录音频清单输入")

    # 本课禁止 Agent 执行 CLI 和渲染，因此报告必须明确留下“未执行”的边界，
    # 而不能让学生误以为工程已经通过 HyperFrames check 或已经渲染。
    if any(command not in report for command in ("snapshot", "preview", "render")):
        raise ValueError("build-report.md 没有记录未执行的截图、预览和渲染")


def validate_video_project(paths: RunPaths) -> VideoProjectSummary:
    """用确定性 Python 检查 Agent 是否真的生成了完整工程。"""

    # 验收顺序从“输入契约”到“文件存在”，再到“文件内容正确”。
    # 前一步不通过就立即抛错，避免后面出现更难理解的连锁错误。
    project_path = paths.video_project
    try:
        if project_path.is_symlink() or (project_path / "compositions").is_symlink():
            raise ValueError("工程和场景目录必须位于当前任务内")
        spec = load_video_spec(paths)
        manifest = load_audio_manifest(paths)
        validate_manifest_against_spec(manifest, spec)
        _validate_audio_assets(manifest, paths)
    except (OSError, ValueError) as error:
        raise VideoProjectValidationError(str(error), repairable=False) from error

    _require_files(spec, project_path)
    try:
        _validate_configuration(project_path)
        _validate_index(manifest, project_path)
        _validate_scenes(spec, manifest, project_path)
        _validate_report(spec, project_path)
    except (OSError, ValueError) as error:
        raise VideoProjectValidationError(str(error), repairable=True) from error

    # 只有上面所有检查都没有抛出异常，才会返回这份摘要。
    # 命令入口用它向学生输出工程路径、场景列表和总时长。
    return VideoProjectSummary(
        project_path=str(project_path),
        scene_ids=tuple(scene.scene_id for scene in spec.scenes),
        duration_seconds=manifest.total_duration_seconds,
    )
