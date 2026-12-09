"""设计选择协议和自定义字段的校验与合并。"""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ALLOWED_OVERRIDES = {
    "Canvas": {"safe_area"},
    "Colors": {"background", "primary", "text", "muted"},
    "Typography": {"title", "body", "emphasis"},
    "Motion": {"transition", "allowed_shapes", "subtitle"},
}
FIXED_CANVAS_FIELDS = {"aspect_ratio": "9:16", "fps": "30"}
FIELD_PATTERN = re.compile(r"-\s+([a-z_]+):\s*(.+)")
COLOR_PATTERN = re.compile(r"#[0-9a-fA-F]{6}")


class DesignChoiceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    design_source: Literal["default", "custom"]
    design_markdown: str | None = Field(default=None, max_length=4_000)

    @model_validator(mode="after")
    def validate_markdown(self):
        markdown = (self.design_markdown or "").strip()
        if self.design_source == "default":
            if markdown:
                raise ValueError("默认设计不接受自定义 Markdown")
            self.design_markdown = None
            return self

        if not markdown:
            raise ValueError("请填写自定义设计 Markdown")
        parse_design_markdown(markdown, custom=True)
        self.design_markdown = markdown
        return self


def parse_design_markdown(markdown: str, *, custom: bool) -> dict[str, dict[str, str]]:
    sections: dict[str, dict[str, str]] = {}
    section = ""
    for line_number, raw_line in enumerate(markdown.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("# "):
            continue
        if line.startswith("## "):
            section = line[3:].strip()
            if section not in ALLOWED_OVERRIDES:
                raise ValueError(f"第 {line_number} 行包含未知分组：{section}")
            if section in sections:
                raise ValueError(f"分组重复：{section}")
            sections[section] = {}
            continue

        match = FIELD_PATTERN.fullmatch(line)
        if not section or not match:
            raise ValueError(f"第 {line_number} 行格式错误，应为 - field: value")
        field, value = match.groups()
        allowed = ALLOWED_OVERRIDES[section]
        if section == "Canvas" and not custom:
            allowed = allowed | FIXED_CANVAS_FIELDS.keys()
        if field not in allowed:
            raise ValueError(f"不允许配置字段：{section}.{field}")
        if field in sections[section]:
            raise ValueError(f"字段重复：{section}.{field}")
        if len(value) > 200:
            raise ValueError(f"字段过长：{section}.{field}")
        if section == "Colors" and not COLOR_PATTERN.fullmatch(value):
            raise ValueError(f"颜色必须是 6 位十六进制值：{field}")
        sections[section][field] = value

    if custom and not any(sections.values()):
        raise ValueError("自定义设计至少要覆盖一个允许的字段")
    return sections


def resolve_design(default_markdown: str, choice: DesignChoiceResponse) -> str:
    """把自定义字段合并到完整默认设计中，并生成稳定的 Markdown。"""
    sections = parse_design_markdown(default_markdown, custom=False)
    for section, fields in ALLOWED_OVERRIDES.items():
        if not fields <= sections.get(section, {}).keys():
            raise ValueError(f"默认设计缺少 {section} 的必填字段")
    if any(sections["Canvas"].get(field) != value for field, value in FIXED_CANVAS_FIELDS.items()):
        raise ValueError("默认设计必须使用 9:16 画布和 30 fps")
    if choice.design_markdown is not None:
        overrides = parse_design_markdown(choice.design_markdown, custom=True)
        for section, fields in overrides.items():
            sections[section].update(fields)

    lines = ["# Video Design", ""]
    for section, fields in sections.items():
        lines.append(f"## {section}")
        lines.extend(f"- {field}: {value}" for field, value in fields.items())
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
