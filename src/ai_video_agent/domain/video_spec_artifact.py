import re

from ai_video_agent.domain.schemas import VideoScene, VideoSpec

# 匹配 Markdown 中“- 字段名: 字段值”格式的行，
# 并分别提取字段名和字段值，便于后面转成字典。
BASIC_FIELD_PATTERN = re.compile(r"^- ([a-z_]+):\s*(.+)$", re.MULTILINE)

# 匹配每个完整的场景区块：提取“### scene-01”这样的标题，
# 以及它到下一个场景标题之间的全部内容。
SCENE_PATTERN = re.compile(
    r"^### (?P<heading>scene-\d{2})\s*$"
    r"(?P<body>.*?)(?=^### scene-\d{2}\s*$|\Z)",
    re.MULTILINE | re.DOTALL,
)


def _parse_seconds(value: str, *, field_name: str) -> int:
    # 检查并提取“4s”这样的整数秒格式。
    match = re.fullmatch(r"(\d+)s", value.strip())
    if not match:
        raise ValueError(f"{field_name} 必须使用 4s 这样的整数秒格式")
    return int(match.group(1))


def parse_video_spec_markdown(markdown: str) -> VideoSpec:
    """把课程生成的 Markdown VideoSpec 还原为 Pydantic 业务对象。"""

    # 找到 Basic 区块，取出它到 Scenes 标题之间的内容。
    basic_match = re.search(
        r"^## Basic\s*$\n(?P<body>.*?)(?=^## Scenes\s*$)",
        markdown,
        re.MULTILINE | re.DOTALL,
    )
    if not basic_match:
        raise ValueError("video-spec.md 缺少 Basic 区块")

    # 把 Basic 区块中的“字段名: 字段值”转成字典。
    basic = dict(BASIC_FIELD_PATTERN.findall(basic_match.group("body")))
    required_basic = {"title", "aspect_ratio", "estimated_duration", "fps"}
    # 集合差集 A - B 表示“应该存在，但实际没找到”的字段。
    missing_basic = sorted(required_basic - basic.keys())
    if missing_basic:
        raise ValueError("Basic 缺少字段：" + "、".join(missing_basic))

    scenes: list[VideoScene] = []
    # 按顺序遍历所有场景，分别取出场景标题和场景内容。
    for match in SCENE_PATTERN.finditer(markdown):
        fields = dict(BASIC_FIELD_PATTERN.findall(match.group("body")))
        required_scene = {
            "scene_id",
            "narration",
            "visual_intent",
            "text_elements",
            "animation",
            "duration",
        }
        missing_scene = sorted(required_scene - fields.keys())
        if missing_scene:
            raise ValueError(
                f"{match.group('heading')} 缺少字段：" + "、".join(missing_scene)
            )
        if fields["scene_id"] != match.group("heading"):
            raise ValueError(f"{match.group('heading')} 的标题与 scene_id 不一致")
        # 按顿号、中英文逗号或分号拆分画面文字。
        text_elements = [
            item.strip()
            for item in re.split(r"[、,，;；]", fields["text_elements"])
            if item.strip()
        ]
        scenes.append(
            VideoScene(
                scene_id=fields["scene_id"],
                narration=fields["narration"],
                visual_intent=fields["visual_intent"],
                text_elements=text_elements,
                animation=fields["animation"],
                duration_seconds=_parse_seconds(
                    fields["duration"],
                    field_name=f"{fields['scene_id']}.duration",
                ),
            )
        )

    if not scenes:
        raise ValueError("video-spec.md 没有场景")

    spec = VideoSpec(
        title=basic["title"],
        aspect_ratio=basic["aspect_ratio"],
        fps=int(basic["fps"]),
        scenes=scenes,
    )
    # Basic 中声明的总时长必须等于所有场景时长之和。
    # VideoSpec.estimated_duration_seconds 由业务对象计算，避免在解析器中
    # 再写一套累加逻辑。
    declared_duration = _parse_seconds(
        basic["estimated_duration"],
        field_name="estimated_duration",
    )
    if declared_duration != spec.estimated_duration_seconds:
        raise ValueError("estimated_duration 与各场景时长总和不一致")
    return spec
