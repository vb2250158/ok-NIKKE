import html
import os
import re

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QGraphicsPathItem, QGraphicsPixmapItem, QGraphicsPolygonItem, QGraphicsRectItem, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsTextItem, QGraphicsView

from ok.gui.visual_flow.edge_renderer import EdgeRenderer, style_line_style, style_width
from ok.gui.visual_flow.flow_layout import FlowLayoutConfig, LayeredFlowLayout
from ok.gui.visual_flow.render_model import FlowChartRenderModel, merge_visual_style as _merge_visual_style
from ok.gui.visual_flow.template_preview import add_template_preview_items
from ok.gui.visual_flow.visual_style import (
    NodeVisualStyleCompiler,
    bool_style_value,
    markdown_enabled,
    markdown_label_enabled,
    parse_style_string,
    split_class_value,
)

FLOW_NODE_WIDTH = 210
FLOW_NODE_HEIGHT = 78
FLOW_NODE_RANK_GAP = 110
FLOW_NODE_ROW_GAP = 34
FLOW_PREVIEW_SIZE = 44
FLOW_NODE_SHAPE_ROLE = 0
FLOW_GROUP_LABEL_ROLE = 1
FLOW_EDGE_MARKER_ROLE = 2
FLOW_GROUP_STYLE_ROLE = 3
FLOW_EDGE_KEY_ROLE = 4
FLOW_EDGE_ANIMATION_ROLE = 5


def _style_color(style, keys, fallback):
    for key in keys:
        value = style.get(key)
        if value is None:
            continue
        color = QColor(str(value))
        if color.isValid():
            return color
    return QColor(fallback)


def _style_alpha(style, keys, fallback):
    for key in keys:
        if key not in style:
            continue
        try:
            value = float(style.get(key))
        except (TypeError, ValueError):
            continue
        if value <= 1:
            value *= 255
        return max(0, min(255, int(value)))
    return fallback


def _style_width(style, keys, fallback):
    return style_width(style, keys, fallback)


def _style_line_style(style, default="solid"):
    return style_line_style(style, default)


def _style_bool(style, keys, fallback=False):
    for key in keys:
        value = style.get(key)
        if value is None or value == "":
            continue
        return bool_style_value(value, fallback)
    return fallback


def _markdown_text_to_html(text):
    stripped = str(text or "")
    if len(stripped.strip()) >= 2 and stripped.strip()[0] == "`" and stripped.strip()[-1] == "`":
        stripped = stripped.strip()[1:-1]
    escaped = html.escape(stripped)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"__([^_]+)__", r"<b>\1</b>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", escaped)
    escaped = re.sub(r"(?<!_)_([^_]+)_(?!_)", r"<i>\1</i>", escaped)
    return escaped.replace("\n", "<br/>")


def _style_markdown_enabled(style, text, keys):
    return markdown_enabled(style, text, keys)


class FlowGroupItem(QGraphicsRectItem):
    def __init__(self, label, rect, style=None):
        super().__init__(rect)
        style = style or {}
        self.note_items = []
        self.setData(FLOW_GROUP_LABEL_ROLE, label)
        self.setData(FLOW_GROUP_STYLE_ROLE, style)
        fill = _style_color(
            style,
            ("fill", "background", "backgroundColor", "bgColor"),
            "#1e252c",
        )
        fill.setAlpha(_style_alpha(style, ("fillAlpha", "fillOpacity", "opacity", "alpha"), 170))
        self.setBrush(QBrush(fill))
        pen = QPen(
            _style_color(style, ("stroke", "borderColor", "lineColor", "color"), "#3f4a56"),
            _style_width(style, ("strokeWidth", "stroke-width", "borderWidth", "border-width"), 1.2),
        )
        pen.setStyle(_style_line_style(style, default="dashed"))
        self.setPen(pen)
        self.setZValue(-5)

        text_color = _style_color(style, ("textColor", "fontColor", "labelColor"), "#cfd6df")
        if _style_markdown_enabled(
                style,
                label,
                ("markdown", "markdownLabel", "labelMarkdown", "groupMarkdown", "markdownGroup", "htmlLabel", "htmlGroup"),
        ):
            title = QGraphicsTextItem()
            title.setParentItem(self)
            title.document().setDocumentMargin(0)
            title.setDefaultTextColor(text_color)
            title.setHtml(_markdown_text_to_html(label))
        else:
            title = QGraphicsSimpleTextItem(label, self)
            title.setBrush(QBrush(text_color))
        title.setPos(rect.left() + 12, rect.top() + 8)
        title.setZValue(1)
        note = self.group_note_text(style)
        tooltip = "\n".join(part for part in (str(label or ""), note) if part)
        self.setToolTip(tooltip)
        title.setToolTip(tooltip)
        if note and self.group_note_visible(style):
            self.add_group_note(note, rect, style)

    def add_group_note(self, note, rect, style):
        formatted = self.format_group_note(note, style)
        text_item = QGraphicsSimpleTextItem(formatted, self)
        text_item.setBrush(QBrush(_style_color(style, ("noteColor", "annotationColor", "commentColor"), "#d8dee9")))
        text_item.setToolTip(str(note or ""))
        bounds = text_item.boundingRect()
        x, y = self.group_note_position(rect, bounds, style)
        padding_x = 6
        padding_y = 3
        background = QGraphicsRectItem(
            x - padding_x,
            y - padding_y,
            bounds.width() + padding_x * 2,
            bounds.height() + padding_y * 2,
            self,
        )
        background.setBrush(QBrush(_style_color(style, ("noteBackground", "annotationBackground", "commentBackground"), "#2c3138")))
        background.setPen(QPen(_style_color(style, ("noteBorderColor", "annotationBorderColor", "commentBorderColor"), "#59636e"), 1))
        background.setToolTip(str(note or ""))
        background.setZValue(1)
        text_item.setPos(x, y)
        text_item.setZValue(2)
        self.note_items.extend([background, text_item])

    @staticmethod
    def group_note_text(style):
        for key in ("note", "comment", "description", "annotation"):
            value = style.get(key) if isinstance(style, dict) else None
            if value:
                return " ".join(str(value).split())
        return ""

    @staticmethod
    def group_note_visible(style):
        for key in (
            "groupNoteVisible",
            "noteVisible",
            "groupAnnotationVisible",
            "annotationVisible",
            "groupCommentVisible",
            "commentVisible",
        ):
            if key in style:
                return _style_bool(style, (key,), False)
        return any(key in style for key in ("notePosition", "annotationPosition", "commentPosition"))

    @classmethod
    def format_group_note(cls, note, style):
        max_chars = cls.int_style_option(style, ("noteMaxChars", "annotationMaxChars", "commentMaxChars"), 80)
        line_chars = cls.int_style_option(style, ("noteLineChars", "annotationLineChars", "commentLineChars"), 24)
        max_lines = cls.int_style_option(style, ("noteMaxLines", "annotationMaxLines", "commentMaxLines"), 3)
        text = str(note or "").replace("\r\n", "\n").replace("\r", "\n")
        if len(text.replace("\n", "")) > max_chars:
            text = text[:max(0, max_chars - 3)].rstrip() + "..."
        wrapped = []
        for raw_line in text.split("\n"):
            wrapped.extend(cls.wrap_note_line(raw_line, line_chars))
        if len(wrapped) > max_lines:
            wrapped = wrapped[:max_lines]
            wrapped[-1] = wrapped[-1].rstrip(". ") + "..."
        return "\n".join(wrapped)

    @staticmethod
    def wrap_note_line(text, line_chars):
        text = str(text or "").strip()
        if not text:
            return [""]
        lines = []
        current = ""
        for token in text.split(" "):
            if not token:
                continue
            while len(token) > line_chars:
                prefix = token[:line_chars]
                token = token[line_chars:]
                if current:
                    lines.append(current)
                    current = ""
                lines.append(prefix)
            candidate = f"{current} {token}".strip()
            if current and len(candidate) > line_chars:
                lines.append(current)
                current = token
            else:
                current = candidate
        if current:
            lines.append(current)
        return lines or [text]

    @staticmethod
    def int_style_option(style, keys, fallback):
        for key in keys:
            try:
                return max(1, int(style.get(key)))
            except (TypeError, ValueError):
                continue
        return fallback

    @staticmethod
    def group_note_position(rect, bounds, style):
        position = (
            style.get("notePosition")
            or style.get("annotationPosition")
            or style.get("commentPosition")
            or "bottom"
        )
        normalized = str(position or "bottom").strip().lower()
        if normalized in {"right", "side", "east"}:
            return rect.right() + 10, rect.top() + 34
        if normalized in {"left", "west"}:
            return rect.left() - bounds.width() - 22, rect.top() + 34
        if normalized in {"top", "north"}:
            return rect.left() + 12, rect.top() - bounds.height() - 12
        return rect.left() + 12, rect.bottom() + 8


class FlowDiagramNoteItem(QGraphicsRectItem):
    def __init__(self, content_rect, flow_data):
        style = self.note_style(flow_data)
        note = self.note_text(flow_data)
        title = self.note_title(flow_data)
        text = "\n".join(part for part in (title, note) if part)
        formatted = FlowGroupItem.format_group_note(text, style)
        text_item = QGraphicsSimpleTextItem(formatted)
        text_item.setBrush(QBrush(_style_color(style, ("noteColor", "annotationColor", "commentColor", "textColor"), "#d8dee9")))
        bounds = text_item.boundingRect()
        padding_x = 10
        padding_y = 7
        x, y = self.note_position(content_rect, bounds, style, padding_x, padding_y)
        super().__init__(
            x,
            y,
            bounds.width() + padding_x * 2,
            bounds.height() + padding_y * 2,
        )
        self.setData(FLOW_GROUP_STYLE_ROLE, style)
        self.setBrush(QBrush(_style_color(style, ("noteBackground", "annotationBackground", "commentBackground", "backgroundColor"), "#20252b")))
        self.setPen(QPen(_style_color(style, ("noteBorderColor", "annotationBorderColor", "commentBorderColor", "borderColor"), "#59636e"), 1))
        self.setZValue(4)
        tooltip = text or ""
        self.setToolTip(tooltip)
        text_item.setParentItem(self)
        text_item.setPos(x + padding_x, y + padding_y)
        text_item.setZValue(5)
        text_item.setToolTip(tooltip)

    @staticmethod
    def note_style(flow_data):
        data = flow_data if isinstance(flow_data, dict) else {}
        style = {}
        for key in ("diagramNoteStyle", "diagram_note_style", "flowNoteStyle", "flow_note_style"):
            _merge_visual_style(style, data.get(key))
        _merge_visual_style(style, data.get("visual") if isinstance(data.get("visual"), dict) else {})
        _merge_visual_style(style, data)
        return style

    @staticmethod
    def note_title(flow_data):
        data = flow_data if isinstance(flow_data, dict) else {}
        for key in ("diagramTitle", "diagram_title", "title"):
            value = data.get(key)
            if value:
                return " ".join(str(value).split())
        if data.get("name"):
            return " ".join(str(data.get("name")).split())
        return ""

    @staticmethod
    def note_text(flow_data):
        data = flow_data if isinstance(flow_data, dict) else {}
        for key in (
            "diagramNote",
            "diagram_note",
            "flowNote",
            "flow_note",
            "note",
            "annotation",
            "comment",
            "description",
        ):
            value = data.get(key)
            if value:
                return " ".join(str(value).split())
        return ""

    @staticmethod
    def note_visible(flow_data):
        data = flow_data if isinstance(flow_data, dict) else {}
        style = FlowDiagramNoteItem.note_style(data)
        for key in (
            "diagramNoteVisible",
            "diagram_note_visible",
            "flowNoteVisible",
            "flow_note_visible",
            "noteVisible",
            "annotationVisible",
            "commentVisible",
        ):
            if key in style:
                return _style_bool(style, (key,), False)
        return False

    @staticmethod
    def note_position(content_rect, bounds, style, padding_x, padding_y):
        position = (
            style.get("diagramNotePosition")
            or style.get("flowNotePosition")
            or style.get("notePosition")
            or "top-left"
        )
        normalized = str(position or "").strip().lower().replace("_", "-").replace(" ", "-")
        width = bounds.width() + padding_x * 2
        height = bounds.height() + padding_y * 2
        margin = 18
        if normalized in {"top-right", "right-top", "ne", "north-east"}:
            return content_rect.right() - width - margin, content_rect.top() + margin
        if normalized in {"bottom-left", "left-bottom", "sw", "south-west"}:
            return content_rect.left() + margin, content_rect.bottom() - height - margin
        if normalized in {"bottom-right", "right-bottom", "se", "south-east"}:
            return content_rect.right() - width - margin, content_rect.bottom() - height - margin
        return content_rect.left() + margin, content_rect.top() + margin


class FlowNodeItem(QGraphicsRectItem):
    def __init__(self, view, wrapper, index, x, y, extra_coco_paths=None):
        super().__init__(0, 0, FLOW_NODE_WIDTH, FLOW_NODE_HEIGHT)
        self.view = view
        self.wrapper = wrapper
        self.node = wrapper.node
        self.index = index
        self.uid = wrapper.uid
        self.flow_data = self.wrapper.flow_data.data if self.wrapper and hasattr(self.wrapper, "flow_data") else {}
        self.wrapper_item = None
        self.note_items = []
        self.warning_items = []
        self.jump_items = []
        self.badge_items = []
        self.shape_marker_item = None
        self.has_shape_marker = False
        self.status = ""
        self.selected = False
        self.node_style = self.style_for_node(self.node, self.wrapper.flow_data.data if self.wrapper and self.wrapper.flow_data else {})
        self.base_fill_color = self.style_color(
            self.node_style,
            ("fill", "background", "backgroundColor", "bgColor"),
            QColor("#262b31"),
        )
        self.base_stroke_color = self.style_color(
            self.node_style,
            ("stroke", "borderColor", "lineColor"),
            QColor("#5f6b7a"),
        )
        self.base_stroke_width = self.style_width(
            self.node_style,
            ("strokeWidth", "stroke-width", "borderWidth", "border-width"),
            1.5,
        )
        self.base_line_style = _style_line_style(self.node_style, default="solid")
        self.text_color = self.style_color(
            self.node_style,
            ("textColor", "fontColor", "color"),
            QColor("#f2f4f8"),
        )
        self.detail_color = self.style_color(
            self.node_style,
            ("detailColor", "secondaryColor", "subTextColor"),
            QColor("#aeb7c2"),
        )
        self.accent_color = self.style_color(
            self.node_style,
            ("accent", "accentColor", "stripColor"),
            self.type_color(self.node),
        )
        self.setPos(x, y)
        self.setAcceptHoverEvents(True)
        self.setBrush(QBrush(Qt.NoBrush))
        self.setPen(QPen(Qt.NoPen))
        self.wrapper_item = self.create_wrapper_item()
        raw_node = self.raw_node_data(self.node)
        has_preview = add_template_preview_items(
            self,
            self.node,
            FLOW_NODE_WIDTH - 34 - 10,
            30,
            30,
            extra_coco_paths,
            max_count=6,
        )
        if not has_preview:
            has_preview = self.add_explicit_image_preview(raw_node)

        self.has_missing_marker = self.node_has_missing_marker(raw_node)
        self.strip_item = QGraphicsRectItem(0, 0, 7, FLOW_NODE_HEIGHT, self)
        self.strip_item.setPen(QPen(Qt.NoPen))
        self.strip_item.setBrush(QBrush(QColor("#f2c94c") if self.has_missing_marker else self.accent_color))

        title = self.display_label_for_node(self.node, self.flow_data)
        title_text = self.format_node_text(
            title,
            raw_node,
            "label",
            18 if has_preview else 24,
            12 if has_preview else 16,
        )
        self.title_item = self.create_node_text_item(title_text, raw_node, "label", self.text_color)
        self.title_item.setPos(30 if self.has_shape_marker else 12, 8)
        self.title_item.setZValue(2)

        title_lines = max(1, title_text.count("\n") + 1)
        detail_text = self.format_node_text(
            self.detail_text(self.node),
            raw_node,
            "detail",
            18 if has_preview else 28,
            14 if has_preview else 20,
        )
        self.detail_item = self.create_node_text_item(detail_text, raw_node, "detail", self.detail_color)
        self.detail_item.setPos(12, 38 + max(0, title_lines - 1) * 12)
        self.detail_item.setZValue(2)

        if not self.node.enabled:
            disabled = QGraphicsSimpleTextItem("OFF", self)
            disabled.setBrush(QBrush(QColor("#f2994a")))
            disabled.setPos(FLOW_NODE_WIDTH - 44, 8)
            disabled.setZValue(2)

        self.status_item = QGraphicsSimpleTextItem("", self)
        self.status_item.setBrush(QBrush(QColor("#ffffff")))
        self.status_item.setPos(FLOW_NODE_WIDTH - 72, FLOW_NODE_HEIGHT - 24)
        self.status_item.setZValue(2)
        self.status_dot = QGraphicsRectItem(FLOW_NODE_WIDTH - 20, 10, 10, 10, self)
        self.status_dot.setPen(QPen(Qt.NoPen))
        self.status_dot.setBrush(QBrush(self.base_stroke_color))
        self.status_dot.setZValue(2)
        self.add_missing_badge(raw_node)
        self.add_child_reference_badge(raw_node)
        self.add_node_badges(raw_node)
        self.add_visible_note(raw_node)
        self.set_node_tooltip()

    def add_explicit_image_preview(self, raw_node):
        image_path = self.explicit_image_path(raw_node)
        if not image_path:
            return False
        pixmap = QPixmap(image_path)
        if pixmap.isNull():
            return False
        display_size = 36
        x = FLOW_NODE_WIDTH - display_size - 12
        y = 30
        border = QGraphicsRectItem(x, y, display_size, display_size, self)
        border.setPen(QPen(QColor("#5f6b7a"), 1))
        border.setBrush(QBrush(QColor("#1f2328")))
        border.setZValue(1)
        border.setToolTip(image_path)
        pixmap = pixmap.scaled(display_size, display_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pixmap_item = QGraphicsPixmapItem(pixmap, self)
        pixmap_item.setPos(x + (display_size - pixmap.width()) / 2, y + (display_size - pixmap.height()) / 2)
        pixmap_item.setZValue(2)
        pixmap_item.setToolTip(image_path)
        return True

    def explicit_image_path(self, raw_node):
        if not isinstance(raw_node, dict):
            return ""
        visual = raw_node.get("visual") if isinstance(raw_node.get("visual"), dict) else {}
        for source in (visual, raw_node):
            for key in ("image", "iconImage", "previewImage", "thumbnail", "sourceImage"):
                value = source.get(key) if isinstance(source, dict) else ""
                if value:
                    path = self.resolve_visual_image_path(str(value))
                    if path:
                        return path
        return ""

    def resolve_visual_image_path(self, path):
        path = os.path.normpath(str(path or ""))
        if not path:
            return ""
        candidates = [path] if os.path.isabs(path) else []
        if not candidates:
            flow_path = getattr(getattr(self.wrapper, "flow_data", None), "path", "")
            if flow_path:
                candidates.append(os.path.normpath(os.path.join(os.path.dirname(flow_path), path)))
            candidates.append(os.path.normpath(os.path.join(os.getcwd(), path)))
        for candidate in candidates:
            if os.path.exists(candidate):
                return candidate
        return candidates[0] if candidates else path

    def mousePressEvent(self, event):
        self.view.select_node(self.uid)
        event.accept()

    def mouseDoubleClickEvent(self, event):
        if self.view.open_child_visual_flow(self.uid):
            event.accept()
            return
        if hasattr(self.view.tab, "show_visual_flow_info"):
            self.view.tab.show_visual_flow_info()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def set_selected(self, selected):
        self.selected = bool(selected)
        self.apply_status_style()

    def set_status(self, status):
        self.status = status or ""
        self.apply_status_style()
        self.status_item.setText(self.status)
        self.status_dot.setBrush(QBrush(self.status_color(self.status) if self.status else self.base_stroke_color))
        self.set_node_tooltip()

    def apply_status_style(self):
        if self.wrapper_item:
            fill = self.status_fill_color(self.status) if self.status else self.base_fill_color
            pen_color = QColor("#4aa3ff") if self.selected else (self.status_color(self.status) if self.status else self.base_stroke_color)
            pen_width = 3 if self.selected else (2 if self.status else self.base_stroke_width)
            pen_style = Qt.SolidLine if (self.selected or self.status) else self.base_line_style
            if self.has_missing_marker and not self.status and not self.selected:
                pen_color = QColor("#f2c94c")
                pen_width = max(2, pen_width)
                pen_style = Qt.DashLine
            self.wrapper_item.setBrush(QBrush(fill))
            self.wrapper_item.setPen(QPen(pen_color, pen_width, pen_style))

    def create_node_text_item(self, text, raw_node, kind, color):
        if self.node_markdown_enabled(raw_node, kind, text):
            item = QGraphicsTextItem(self)
            item.document().setDocumentMargin(0)
            item.setDefaultTextColor(color)
            item.setHtml(self.markdown_text_to_html(text))
            return item
        item = QGraphicsSimpleTextItem(text, self)
        item.setBrush(QBrush(color))
        return item

    def create_wrapper_item(self):
        shape = self.shape_for_node(self.node, self.flow_data)
        item = QGraphicsRectItem(0, 0, FLOW_NODE_WIDTH, FLOW_NODE_HEIGHT, self)
        item.setData(FLOW_NODE_SHAPE_ROLE, shape)
        item.setBrush(QBrush(self.base_fill_color))
        item.setPen(QPen(self.base_stroke_color, self.base_stroke_width, self.base_line_style))
        item.setZValue(-1)
        self.shape_marker_item = self.create_shape_marker(shape)
        self.has_shape_marker = self.shape_marker_item is not None
        return item

    def create_shape_marker(self, shape):
        if shape in {"rectangle", "rect", ""}:
            return None
        item = self.create_shape_marker_item(shape)
        if item is None:
            return None
        item.setPen(QPen(QColor("#f2c94c"), 1.4))
        item.setBrush(QBrush(QColor("#3a3420")))
        item.setZValue(2)
        item.setToolTip(shape)
        return item

    def create_shape_marker_item(self, shape):
        x = 12
        y = 12
        w = 14
        h = 14
        if shape == "decision":
            return QGraphicsPolygonItem(QPolygonF([
                QPointF(x + w / 2, y),
                QPointF(x + w, y + h / 2),
                QPointF(x + w / 2, y + h),
                QPointF(x, y + h / 2),
            ]), self)
        if shape in {"input", "manual-input", "lean-left", "trapezoid-bottom", "trapezoid-top", "asymmetric", "card"}:
            return QGraphicsPolygonItem(QPolygonF([
                QPointF(x + 3, y),
                QPointF(x + w, y),
                QPointF(x + w - 3, y + h),
                QPointF(x, y + h),
            ]), self)
        if shape in {"hexagon", "subroutine"}:
            return QGraphicsPolygonItem(QPolygonF([
                QPointF(x + 4, y),
                QPointF(x + w - 4, y),
                QPointF(x + w, y + h / 2),
                QPointF(x + w - 4, y + h),
                QPointF(x + 4, y + h),
                QPointF(x, y + h / 2),
            ]), self)
        if shape in {"triangle", "flipped-triangle"}:
            points = [
                QPointF(x + w / 2, y),
                QPointF(x + w, y + h),
                QPointF(x, y + h),
            ]
            if shape == "flipped-triangle":
                points = [
                    QPointF(x, y),
                    QPointF(x + w, y),
                    QPointF(x + w / 2, y + h),
                ]
            return QGraphicsPolygonItem(QPolygonF(points), self)

        path = QPainterPath()
        if shape in {"circle", "small-circle", "filled-circle", "double-circle", "crossed-circle"}:
            path.addEllipse(x, y, w, h)
            if shape == "double-circle":
                path.addEllipse(x + 3, y + 3, w - 6, h - 6)
            elif shape == "crossed-circle":
                path.moveTo(x + 3, y + 3)
                path.lineTo(x + w - 3, y + h - 3)
                path.moveTo(x + w - 3, y + 3)
                path.lineTo(x + 3, y + h - 3)
        elif shape in {"database", "datastore", "lined-rectangle", "divided-rectangle", "window-pane", "stacked-rectangle", "stacked-document", "document"}:
            path.addRect(x, y, w, h)
            path.moveTo(x, y + 5)
            path.lineTo(x + w, y + 5)
            if shape in {"datastore", "divided-rectangle", "window-pane", "stacked-rectangle", "stacked-document"}:
                path.moveTo(x, y + h - 5)
                path.lineTo(x + w, y + h - 5)
        elif shape in {"rounded", "stadium"}:
            path.addRoundedRect(x, y, w, h, 5, 5)
        elif shape == "hourglass":
            path.moveTo(x, y)
            path.lineTo(x + w, y)
            path.lineTo(x + w * 0.58, y + h / 2)
            path.lineTo(x + w, y + h)
            path.lineTo(x, y + h)
            path.lineTo(x + w * 0.42, y + h / 2)
            path.closeSubpath()
        elif shape == "bolt":
            path.moveTo(x + w * 0.5, y)
            path.lineTo(x + w * 0.85, y)
            path.lineTo(x + w * 0.62, y + h * 0.45)
            path.lineTo(x + w * 0.84, y + h * 0.45)
            path.lineTo(x + w * 0.25, y + h)
            path.lineTo(x + w * 0.45, y + h * 0.55)
            path.lineTo(x + w * 0.18, y + h * 0.55)
            path.closeSubpath()
        elif shape == "cloud":
            path.addRoundedRect(x, y + 3, w, h - 6, 7, 7)
        elif shape == "fork":
            path.addRect(x, y + h / 2 - 2, w, 4)
        else:
            path.addRect(x, y, w, h)
        return QGraphicsPathItem(path, self)

    @classmethod
    def style_for_node(cls, node, flow_data=None):
        raw_node = cls.raw_node_data(node)
        if not isinstance(raw_node, dict):
            return {}

        style = {}
        cls.merge_default_styles(style, flow_data if isinstance(flow_data, dict) else {})
        cls.merge_class_styles(style, raw_node, flow_data if isinstance(flow_data, dict) else {})
        cls.merge_style_source(style, cls.assigned_node_style(raw_node, flow_data if isinstance(flow_data, dict) else {}))
        cls.merge_style_source(style, raw_node)
        raw_style = raw_node.get("style")
        cls.merge_style_source(style, raw_style)

        visual = raw_node.get("visual")
        if isinstance(visual, dict):
            cls.merge_style_source(style, visual)
            cls.merge_style_source(style, visual.get("style"))
        return style

    @classmethod
    def merge_default_styles(cls, target, flow_data):
        if not isinstance(flow_data, dict):
            return
        class_defs = flow_data.get("classDefs") or flow_data.get("class_defs") or flow_data.get("classes") or {}
        if isinstance(class_defs, dict):
            for class_name in ("default", "*"):
                class_style = class_defs.get(class_name)
                if class_style is None:
                    continue
                cls.merge_style_source(target, class_style)
                if isinstance(class_style, dict):
                    cls.merge_style_source(target, class_style.get("style"))

        for source in cls.default_style_sources(flow_data):
            cls.merge_style_source(target, source)
            if isinstance(source, dict):
                cls.merge_style_source(target, source.get("style"))

    @staticmethod
    def default_style_sources(flow_data):
        containers = [flow_data]
        for key in ("metadata", "visual"):
            value = flow_data.get(key)
            if isinstance(value, dict):
                containers.append(value)

        for container in containers:
            for key in ("nodeDefaults", "node_defaults", "defaultNodeStyle", "nodeStyle", "node_style"):
                value = container.get(key)
                if value is not None:
                    yield value

    @classmethod
    def merge_class_styles(cls, target, raw_node, flow_data):
        class_defs = flow_data.get("classDefs") or flow_data.get("class_defs") or flow_data.get("classes") or {}
        if not isinstance(class_defs, dict):
            return
        for class_name in cls.node_class_names(raw_node, flow_data):
            class_style = class_defs.get(class_name)
            if class_style is None:
                continue
            cls.merge_style_source(target, class_style)
            if isinstance(class_style, dict):
                cls.merge_style_source(target, class_style.get("style"))

    @classmethod
    def node_class_names(cls, raw_node, flow_data=None):
        values = []
        for key in ("class", "className", "class_name"):
            value = raw_node.get(key)
            if value:
                values.append(value)
        classes = raw_node.get("classes")
        if classes:
            values.append(classes)
        visual = raw_node.get("visual")
        if isinstance(visual, dict):
            for key in ("class", "className", "class_name", "classes"):
                value = visual.get(key)
                if value:
                    values.append(value)
        uid = raw_node.get("uid")
        if uid:
            values.extend(cls.assigned_node_classes(uid, flow_data if isinstance(flow_data, dict) else {}))

        names = []
        for value in values:
            names.extend(cls.split_class_value(value))
        return names

    @classmethod
    def assigned_node_classes(cls, uid, flow_data):
        if not isinstance(flow_data, dict):
            return []
        values = []
        for key in (
            "nodeClassAssignments",
            "node_class_assignments",
            "nodeClasses",
            "node_classes",
            "classAssignments",
            "class_assignments",
        ):
            assignments = flow_data.get(key)
            values.extend(cls.assigned_node_classes_from_value(uid, assignments))
        return values

    @classmethod
    def assigned_node_classes_from_value(cls, uid, assignments):
        if isinstance(assignments, dict):
            values = []
            if uid in assignments:
                values.append(assignments.get(uid))
            for class_name, targets in assignments.items():
                if class_name == uid:
                    continue
                if uid in cls.split_class_value(targets):
                    values.append(class_name)
            return values
        if isinstance(assignments, list):
            values = []
            for item in assignments:
                if isinstance(item, dict):
                    class_value = item.get("class") or item.get("className") or item.get("class_name") or item.get("classes")
                    target_value = item.get("nodes") or item.get("uids") or item.get("targets") or item.get("ids")
                    if uid in cls.split_class_value(target_value):
                        values.append(class_value)
                elif isinstance(item, str):
                    parts = item.replace(",", " ").split()
                    if len(parts) >= 2 and uid in parts[:-1]:
                        values.append(parts[-1])
            return values
        return []

    @staticmethod
    def split_class_value(value):
        return split_class_value(value)

    @classmethod
    def merge_style_source(cls, target, source):
        NodeVisualStyleCompiler.merge_style_source(target, source)

    @staticmethod
    def parse_style_string(style):
        return parse_style_string(style)

    @staticmethod
    def style_color(style, keys, fallback):
        for key in keys:
            value = style.get(key)
            if value is None:
                continue
            color = QColor(str(value))
            if color.isValid():
                return color
        return QColor(fallback)

    @staticmethod
    def style_width(style, keys, fallback):
        return _style_width(style, keys, fallback)

    @classmethod
    def shape_for_node(cls, node, flow_data=None):
        explicit_shape = cls.explicit_shape_for_node(node, flow_data)
        if explicit_shape:
            return explicit_shape
        node_type = node.node_type if hasattr(node, "node_type") else node.get("type")
        node_type = str(node_type or "").strip().lower().replace("_", "-")
        semantic_shapes = {
            "start": "stadium",
            "begin": "stadium",
            "entry": "stadium",
            "terminal": "stadium",
            "end": "double-circle",
            "finish": "double-circle",
            "final": "double-circle",
            "stop": "double-circle",
            "exit": "double-circle",
            "database": "database",
            "datastore": "datastore",
            "document": "document",
            "manual-input": "manual-input",
            "input": "input",
            "output": "input",
        }
        if node_type in semantic_shapes:
            return semantic_shapes[node_type]
        if node_type in {"condition", "flow-choice"}:
            return "decision"
        if node_type in {"subtree", "subflow", "run-behavior-tree", "run-flow-chart"}:
            return "subroutine"
        if node_type == "screenshot":
            return "input"
        if node_type == "wait":
            return "rounded"
        return "rectangle"

    @classmethod
    def explicit_shape_for_node(cls, node, flow_data=None):
        raw_node = cls.raw_node_data(node)
        if not isinstance(raw_node, dict):
            return ""
        visual = raw_node.get("visual") if isinstance(raw_node.get("visual"), dict) else {}
        shape = visual.get("shape") or raw_node.get("shape") or cls.assigned_node_shape(raw_node, flow_data)
        return cls.normalize_shape(shape)

    @staticmethod
    def raw_node_data(node):
        if hasattr(node, "to_dict"):
            return node.to_dict()
        return getattr(node, "data", node)

    @staticmethod
    def normalize_shape(shape):
        normalized = str(shape or "").strip().lower().replace("_", "-")
        aliases = {
            "rect": "rectangle",
            "rectangle": "rectangle",
            "process": "rectangle",
            "diamond": "decision",
            "rhombus": "decision",
            "decision": "decision",
            "parallelogram": "input",
            "input": "input",
            "output": "input",
            "subroutine": "subroutine",
            "subprocess": "subroutine",
            "rounded": "rounded",
            "round": "rounded",
            "terminal": "stadium",
            "stadium": "stadium",
            "circle": "circle",
            "dbl-circ": "double-circle",
            "double-circle": "double-circle",
            "doublecircle": "double-circle",
            "stop": "double-circle",
            "end": "double-circle",
            "hexagon": "hexagon",
            "hex": "hexagon",
            "prepare": "hexagon",
            "asym": "asymmetric",
            "asymmetric": "asymmetric",
            "lean-left": "lean-left",
            "leanleft": "lean-left",
            "trapezoid": "trapezoid-bottom",
            "trapezoid-bottom": "trapezoid-bottom",
            "trap-b": "trapezoid-bottom",
            "priority": "trapezoid-bottom",
            "trapezoid-top": "trapezoid-top",
            "trap-t": "trapezoid-top",
            "manual": "trapezoid-top",
            "triangle": "triangle",
            "tri": "triangle",
            "flipped-triangle": "flipped-triangle",
            "inv-triangle": "flipped-triangle",
            "inverted-triangle": "flipped-triangle",
            "hourglass": "hourglass",
            "collate": "hourglass",
            "bolt": "bolt",
            "com-link": "bolt",
            "lightning-bolt": "bolt",
            "fork": "fork",
            "join": "fork",
            "database": "database",
            "db": "database",
            "cylinder": "database",
            "cyl": "database",
            "stored-data": "database",
            "h-cyl": "datastore",
            "datastore": "datastore",
            "document": "document",
            "doc": "document",
            "paper": "document",
            "docs": "stacked-document",
            "documents": "stacked-document",
            "stacked-document": "stacked-document",
            "st-doc": "stacked-document",
            "manual-input": "manual-input",
            "manualinput": "manual-input",
            "lean-right": "manual-input",
            "card": "card",
            "notched-rectangle": "card",
            "notched": "card",
            "cloud": "cloud",
            "small-circle": "small-circle",
            "sm-circ": "small-circle",
            "filled-circle": "filled-circle",
            "f-circ": "filled-circle",
            "crossed-circle": "crossed-circle",
            "framed-circle": "double-circle",
            "fr-circ": "double-circle",
            "lined-rectangle": "lined-rectangle",
            "lin-rect": "lined-rectangle",
            "divided-rectangle": "divided-rectangle",
            "div-rect": "divided-rectangle",
            "window-pane": "window-pane",
            "win-pane": "window-pane",
            "stacked-rectangle": "stacked-rectangle",
            "st-rect": "stacked-rectangle",
        }
        return aliases.get(normalized, "")

    @staticmethod
    def is_decision_node(node):
        node_type = node.node_type if hasattr(node, "node_type") else node.get("type")
        return node_type in {"condition", "flow_choice"}

    @staticmethod
    def shorten(text, max_chars):
        text = str(text or "")
        if len(text) <= max_chars:
            return text
        return text[:max_chars - 3] + "..."

    @classmethod
    def format_node_text(cls, text, raw_node, kind, fallback_max_chars, fallback_line_chars):
        text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
        visual = raw_node.get("visual") if isinstance(raw_node, dict) and isinstance(raw_node.get("visual"), dict) else {}
        sources = (visual, raw_node if isinstance(raw_node, dict) else {})
        explicit_multiline = "\n" in text or cls.bool_visual_option(sources, f"wrap{kind.title()}", False)
        if kind == "label":
            explicit_multiline = explicit_multiline or cls.bool_visual_option(sources, "wrapLabel", False)
            max_chars = cls.int_visual_option(sources, ("labelMaxChars", "titleMaxChars", "maxChars"), fallback_max_chars)
            line_chars = cls.int_visual_option(sources, ("labelLineChars", "titleLineChars", "lineChars"), fallback_line_chars)
            max_lines = cls.int_visual_option(sources, ("labelMaxLines", "titleMaxLines", "maxLines"), 2 if explicit_multiline else 1)
        else:
            explicit_multiline = explicit_multiline or cls.bool_visual_option(sources, "wrapDetail", False)
            max_chars = cls.int_visual_option(sources, ("detailMaxChars", "subTextMaxChars"), fallback_max_chars)
            line_chars = cls.int_visual_option(sources, ("detailLineChars", "subTextLineChars"), fallback_line_chars)
            max_lines = cls.int_visual_option(sources, ("detailMaxLines", "subTextMaxLines"), 2 if explicit_multiline else 1)
        max_chars = max(6, max_chars)
        line_chars = max(4, line_chars)
        max_lines = max(1, max_lines)
        if max_lines <= 1 and "\n" not in text:
            return cls.shorten(text, max_chars)
        if len(text.replace("\n", "")) > max_chars:
            remaining = max(0, max_chars - 3)
            text = text[:remaining].rstrip() + "..."
        wrapped = []
        for raw_line in text.split("\n"):
            wrapped.extend(cls.wrap_text_line(raw_line, line_chars))
        if len(wrapped) > max_lines:
            wrapped = wrapped[:max_lines]
            wrapped[-1] = wrapped[-1].rstrip(". ") + "..."
        return "\n".join(wrapped)

    @staticmethod
    def int_visual_option(sources, keys, fallback):
        if isinstance(keys, str):
            keys = (keys,)
        for source in sources:
            if not isinstance(source, dict):
                continue
            for key in keys:
                if key not in source:
                    continue
                try:
                    return int(source.get(key))
                except (TypeError, ValueError):
                    continue
        return fallback

    @staticmethod
    def bool_visual_option(sources, key, fallback=False):
        for source in sources:
            if not isinstance(source, dict) or key not in source:
                continue
            value = source.get(key)
            if isinstance(value, bool):
                return value
            return str(value or "").strip().lower() in {"1", "true", "yes", "y", "on"}
        return fallback

    @staticmethod
    def wrap_text_line(text, line_chars):
        text = str(text or "").strip()
        if not text:
            return [""]
        words = text.split(" ")
        if len(words) == 1:
            return [text[index:index + line_chars] for index in range(0, len(text), line_chars)] or [text]
        lines = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if current and len(candidate) > line_chars:
                lines.append(current)
                current = word
            else:
                current = candidate
        if current:
            lines.append(current)
        return lines or [text]

    @classmethod
    def node_markdown_enabled(cls, raw_node, kind, text):
        if not isinstance(raw_node, dict):
            return False
        visual = raw_node.get("visual") if isinstance(raw_node.get("visual"), dict) else {}
        sources = (visual, raw_node)
        kind_prefix = "label" if kind == "label" else "detail"
        keys = (
            "markdown",
            f"{kind_prefix}Markdown",
            f"markdown{kind.title()}",
            "markdownLabel" if kind == "label" else "markdownDetail",
            "htmlLabel" if kind == "label" else "htmlDetail",
        )
        for source in sources:
            if not isinstance(source, dict):
                continue
            for key in keys:
                if key in source:
                    return cls.bool_visual_option(sources, key, False)
        stripped = str(text or "").strip()
        return len(stripped) >= 2 and stripped[0] == "`" and stripped[-1] == "`"

    @classmethod
    def markdown_text_to_html(cls, text):
        text = cls.strip_markdown_fence(str(text or ""))
        escaped = html.escape(text)
        escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
        escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
        escaped = re.sub(r"__([^_]+)__", r"<b>\1</b>", escaped)
        escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", escaped)
        escaped = re.sub(r"(?<!_)_([^_]+)_(?!_)", r"<i>\1</i>", escaped)
        return escaped.replace("\n", "<br/>")

    @staticmethod
    def strip_markdown_fence(text):
        stripped = str(text or "").strip()
        if len(stripped) >= 2 and stripped[0] == "`" and stripped[-1] == "`":
            return stripped[1:-1]
        return str(text or "")

    @classmethod
    def display_label_for_node(cls, node, flow_data=None):
        raw_node = cls.raw_node_data(node)
        if isinstance(raw_node, dict):
            visual = raw_node.get("visual") if isinstance(raw_node.get("visual"), dict) else {}
            for source in (visual, raw_node):
                for key in ("label", "title", "text", "displayName", "display_name"):
                    value = source.get(key)
                    if value not in (None, ""):
                        return str(value)
            assigned_label = cls.assigned_node_label(raw_node, flow_data)
            if assigned_label:
                return assigned_label
        node_name = node.name if hasattr(node, "name") else raw_node.get("name", "") if isinstance(raw_node, dict) else ""
        node_type = node.node_type if hasattr(node, "node_type") else raw_node.get("type", "") if isinstance(raw_node, dict) else ""
        return str(node_name or node_type or "")

    @staticmethod
    def type_color(node):
        node_type = node.node_type if hasattr(node, "node_type") else node.get("type")
        if node_type in {"subtree", "run_behavior_tree"}:
            return QColor("#00b894")
        if node_type in {"subflow", "run_flow_chart"}:
            return QColor("#bb6bd9")
        if node_type == "flow_choice":
            return QColor("#bb6bd9")
        if node_type in {"selector", "sequence"}:
            return QColor("#37b24d")
        if node_type == "condition":
            return QColor("#f2c94c")
        if node_type == "action":
            return QColor("#56ccf2")
        return QColor("#8a8a8a")

    @staticmethod
    def status_fill_color(status):
        return {
            "running": QColor("#5a4b16"),
            "success": QColor("#143d2a"),
            "failure": QColor("#4a1f24"),
            "error": QColor("#5a1820"),
            "skipped": QColor("#33363a"),
        }.get(status, QColor("#262b31"))

    @staticmethod
    def status_color(status):
        return {
            "running": QColor("#f2c94c"),
            "success": QColor("#27ae60"),
            "failure": QColor("#eb5757"),
            "error": QColor("#eb5757"),
            "skipped": QColor("#8a8a8a"),
        }.get(status, QColor("#5f6b7a"))

    @staticmethod
    def detail_text(node):
        params = node.params if hasattr(node, "params") else node.get("params") or {}
        node_type = node.node_type if hasattr(node, "node_type") else node.get("type") or ""
        if node_type in {"subtree", "run_behavior_tree"}:
            return f"子流程: {params.get('tree_path', '')}"
        if node_type in {"subflow", "run_flow_chart"}:
            return f"子流程图: {params.get('flow_path', '')}"
        if params.get("action"):
            return f"动作: {params.get('action')}"
        if params.get("condition"):
            return f"条件: {params.get('condition')}"
        if node_type == "flow_choice":
            return "流程图选择"
        return node_type

    def set_node_tooltip(self):
        tooltip = self.node_tooltip_text()
        for item in (
            self,
            self.wrapper_item,
            self.title_item,
            self.detail_item,
            self.status_item,
            self.status_dot,
        ) + tuple(self.note_items) + tuple(self.warning_items) + tuple(self.jump_items) + tuple(self.badge_items):
            if item:
                item.setToolTip(tooltip)

    def node_tooltip_text(self):
        raw_node = self.raw_node_data(self.node)
        if not isinstance(raw_node, dict):
            return self.node.name or self.uid
        display_label = self.display_label_for_node(self.node, self.flow_data)
        raw_name = self.node.name or ""
        lines = [str(display_label or raw_name or self.uid)]
        if raw_name and raw_name != display_label:
            lines.append(f"name: {raw_name}")
        if self.uid and self.uid not in {display_label, raw_name}:
            lines.append(f"uid: {self.uid}")
        detail = self.detail_text(self.node)
        if detail:
            lines.append(detail)
        comment = self.node_note_text(raw_node, self.flow_data)
        if comment:
            lines.append(comment)
        missing = self.node_visual_value(raw_node, "missing")
        if missing:
            lines.append(str(missing))
        if self.status:
            lines.append(f"status: {self.status}")
        return "\n".join(line for line in lines if line)

    @classmethod
    def node_has_missing_marker(cls, raw_node):
        if not isinstance(raw_node, dict):
            return False
        if cls.marker_bool(raw_node.get("placeholder"), False):
            return True
        visual = raw_node.get("visual") if isinstance(raw_node.get("visual"), dict) else {}
        if cls.marker_bool(visual.get("placeholder"), False):
            return True
        return bool(cls.node_visual_value(raw_node, "missing"))

    @staticmethod
    def marker_bool(value, default=False):
        if value is None:
            return default
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        if isinstance(value, str):
            text = value.strip().lower()
            if text in {"1", "true", "yes", "y", "on"}:
                return True
            if text in {"0", "false", "no", "n", "off", ""}:
                return False
        return bool(value)

    def add_missing_badge(self, raw_node):
        if not self.has_missing_marker:
            return
        triangle = QGraphicsPolygonItem(QPolygonF([
            QPointF(FLOW_NODE_WIDTH - 46, 8),
            QPointF(FLOW_NODE_WIDTH - 28, 8),
            QPointF(FLOW_NODE_WIDTH - 37, 25),
        ]), self)
        triangle.setBrush(QBrush(QColor("#f2c94c")))
        triangle.setPen(QPen(QColor("#8a6d00"), 1))
        triangle.setZValue(4)
        marker = QGraphicsSimpleTextItem("!", self)
        marker.setBrush(QBrush(QColor("#1f2328")))
        marker.setPos(FLOW_NODE_WIDTH - 39.5, 8)
        marker.setZValue(5)
        self.warning_items.extend([triangle, marker])

    def add_child_reference_badge(self, raw_node):
        if not self.node_has_child_reference(raw_node):
            return
        background = QGraphicsRectItem(FLOW_NODE_WIDTH - 40, FLOW_NODE_HEIGHT - 25, 26, 16, self)
        background.setBrush(QBrush(QColor("#2c1f3d")))
        background.setPen(QPen(QColor("#bb6bd9"), 1))
        background.setZValue(4)
        marker = QGraphicsSimpleTextItem(">>", self)
        marker.setBrush(QBrush(QColor("#e7d8ff")))
        marker.setPos(FLOW_NODE_WIDTH - 35, FLOW_NODE_HEIGHT - 27)
        marker.setZValue(5)
        self.jump_items.extend([background, marker])

    def add_node_badges(self, raw_node):
        specs = self.node_badge_specs(raw_node, self.flow_data, self.node_style)
        if not specs:
            return
        x = 12
        y = FLOW_NODE_HEIGHT - 22
        for spec in specs[:3]:
            text = str(spec.get("text") or "").strip()
            if not text:
                continue
            text_item = QGraphicsSimpleTextItem(text, self)
            text_item.setBrush(QBrush(self.badge_color(spec, "color", "#ffffff")))
            bounds = text_item.boundingRect()
            width = min(56, max(20, bounds.width() + 10))
            background = QGraphicsRectItem(x, y, width, 16, self)
            background.setBrush(QBrush(self.badge_color(spec, "background", "#3b4252")))
            background.setPen(QPen(self.badge_color(spec, "borderColor", "#6b7280"), 1))
            background.setZValue(4)
            text_item.setPos(x + 5, y + 1)
            text_item.setZValue(5)
            self.badge_items.extend([background, text_item])
            x += width + 4
            if x > FLOW_NODE_WIDTH - 56:
                break

    @classmethod
    def node_badge_specs(cls, raw_node, flow_data=None, style=None):
        if not isinstance(raw_node, dict):
            return []
        visual = raw_node.get("visual") if isinstance(raw_node.get("visual"), dict) else {}
        assignment = cls.node_assignment_value(raw_node, flow_data, ("nodeBadges", "node_badges", "nodeTags", "node_tags"))
        specs = []
        for source in (style or {}, assignment, visual, raw_node):
            specs.extend(cls.badge_specs_from_value(source))
        deduped = []
        seen = set()
        for spec in specs:
            text = str(spec.get("text") or "").strip()
            if not text or text in seen:
                continue
            seen.add(text)
            deduped.append(spec)
        return deduped

    @classmethod
    def badge_specs_from_value(cls, value):
        if not value:
            return []
        if isinstance(value, dict):
            if any(key in value for key in ("text", "label", "name")):
                return [cls.normalize_badge_spec(value)]
            specs = []
            defaults = cls.normalize_badge_spec(value)
            defaults.pop("text", None)
            for key in ("badge", "badges", "tag", "tags"):
                if key in value:
                    for spec in cls.badge_specs_from_value(value.get(key)):
                        merged = dict(defaults)
                        merged.update({k: v for k, v in spec.items() if v})
                        specs.append(merged)
            return specs
        if isinstance(value, str):
            return [{"text": item.strip()} for item in value.replace(",", " ").split() if item.strip()]
        if isinstance(value, (list, tuple, set)):
            specs = []
            for item in value:
                specs.extend(cls.badge_specs_from_value(item))
            return specs
        return [{"text": str(value)}]

    @staticmethod
    def normalize_badge_spec(value):
        return {
            "text": value.get("text") or value.get("label") or value.get("name"),
            "color": value.get("color") or value.get("textColor") or value.get("fontColor") or value.get("badgeColor"),
            "background": value.get("background") or value.get("backgroundColor") or value.get("badgeBackground"),
            "borderColor": value.get("borderColor") or value.get("stroke") or value.get("badgeBorderColor"),
        }

    @staticmethod
    def badge_color(spec, key, fallback):
        color = QColor(str(spec.get(key) or fallback))
        return color if color.isValid() else QColor(fallback)

    @staticmethod
    def node_has_child_reference(raw_node):
        if not isinstance(raw_node, dict):
            return False
        params = raw_node.get("params") if isinstance(raw_node.get("params"), dict) else {}
        node_type = raw_node.get("type")
        if node_type in {"subtree", "run_behavior_tree"}:
            return bool(params.get("tree_path"))
        if node_type in {"subflow", "run_flow_chart"}:
            return bool(params.get("flow_path"))
        return False

    @classmethod
    def node_note_text(cls, raw_node, flow_data=None):
        for key in ("note", "comment", "description", "annotation"):
            value = raw_node.get(key)
            if value:
                return " ".join(str(value).split())
        visual = raw_node.get("visual") if isinstance(raw_node.get("visual"), dict) else {}
        for key in ("note", "comment", "description", "annotation"):
            value = visual.get(key)
            if value:
                return " ".join(str(value).split())
        assigned_note = cls.assigned_node_note(raw_node, flow_data)
        if assigned_note:
            return " ".join(str(assigned_note).split())
        return ""

    def add_visible_note(self, raw_node):
        if not isinstance(raw_node, dict) or not self.visible_note_enabled(raw_node, self.flow_data):
            return
        note = self.node_note_text(raw_node, self.flow_data)
        if not note:
            return
        visual = raw_node.get("visual") if isinstance(raw_node.get("visual"), dict) else {}
        note_assignment = self.node_assignment_value(raw_node, self.flow_data, ("nodeNotes", "node_notes", "nodeAnnotations", "node_annotations"))
        sources = tuple(source for source in (note_assignment if isinstance(note_assignment, dict) else {}, visual, raw_node) if isinstance(source, dict))
        formatted = self.format_node_note_text(note, sources)
        text_item = QGraphicsSimpleTextItem(formatted, self)
        text_item.setBrush(QBrush(self.note_color(sources, ("noteColor", "annotationColor", "commentColor"), "#d8dee9")))
        bounds = text_item.boundingRect()
        x, y = self.node_note_position(sources, bounds)
        padding_x = 6
        padding_y = 3
        background = QGraphicsRectItem(
            x - padding_x,
            y - padding_y,
            bounds.width() + padding_x * 2,
            bounds.height() + padding_y * 2,
            self,
        )
        background.setBrush(QBrush(self.note_color(sources, ("noteBackground", "annotationBackground", "commentBackground"), "#2c3138")))
        background.setPen(QPen(self.note_color(sources, ("noteBorderColor", "annotationBorderColor", "commentBorderColor"), "#59636e"), 1))
        background.setZValue(2)
        text_item.setPos(x, y)
        text_item.setZValue(3)
        self.note_items.extend([background, text_item])

    @classmethod
    def visible_note_enabled(cls, raw_node, flow_data=None):
        visual = raw_node.get("visual") if isinstance(raw_node.get("visual"), dict) else {}
        note_assignment = cls.node_assignment_value(raw_node, flow_data, ("nodeNotes", "node_notes", "nodeAnnotations", "node_annotations"))
        sources = tuple(source for source in (note_assignment if isinstance(note_assignment, dict) else {}, visual, raw_node) if isinstance(source, dict))
        for key in (
            "showNote",
            "noteVisible",
            "showAnnotation",
            "annotationVisible",
            "showComment",
            "commentVisible",
        ):
            if any(isinstance(source, dict) and key in source for source in sources):
                return cls.bool_visual_option(sources, key, False)
        return False

    @classmethod
    def assigned_node_label(cls, raw_node, flow_data=None):
        value = cls.node_assignment_value(
            raw_node,
            flow_data,
            ("nodeLabels", "node_labels", "labels", "nodeTitles", "node_titles"),
        )
        return cls.node_assignment_text(value, ("label", "title", "text", "name", "displayName", "display_name"))

    @classmethod
    def assigned_node_note(cls, raw_node, flow_data=None):
        value = cls.node_assignment_value(
            raw_node,
            flow_data,
            ("nodeNotes", "node_notes", "nodeAnnotations", "node_annotations"),
        )
        return cls.node_assignment_text(value, ("note", "comment", "description", "annotation", "text", "label"))

    @classmethod
    def assigned_node_shape(cls, raw_node, flow_data=None):
        value = cls.node_assignment_value(
            raw_node,
            flow_data,
            ("nodeShapes", "node_shapes", "nodeWrappers", "node_wrappers"),
        )
        return cls.node_assignment_text(value, ("shape", "wrapper", "type", "name"))

    @classmethod
    def assigned_node_style(cls, raw_node, flow_data=None):
        return cls.node_assignment_value(
            raw_node,
            flow_data,
            (
                "nodeStyles",
                "node_styles",
                "nodeStyleAssignments",
                "node_style_assignments",
                "nodeVisuals",
                "node_visuals",
                "nodeStyleOverrides",
                "node_style_overrides",
            ),
        )

    @classmethod
    def node_assignment_value(cls, raw_node, flow_data, keys):
        if not isinstance(raw_node, dict) or not isinstance(flow_data, dict):
            return None
        uid = raw_node.get("uid")
        if not uid:
            return None
        for key in keys:
            value = flow_data.get(key)
            result = cls.node_assignment_value_from_source(str(uid), value)
            if result not in (None, ""):
                return result
        return None

    @classmethod
    def node_assignment_value_from_source(cls, uid, source):
        if isinstance(source, dict):
            return source.get(uid)
        if isinstance(source, list):
            for item in source:
                if not isinstance(item, dict):
                    continue
                target_value = item.get("node") or item.get("nodes") or item.get("uid") or item.get("uids") or item.get("targets") or item.get("ids")
                if uid in cls.split_node_assignment_targets(target_value):
                    return item
        return None

    @staticmethod
    def split_node_assignment_targets(value):
        if isinstance(value, str):
            return [item.strip() for item in value.replace(",", " ").split() if item.strip()]
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip() for item in value if str(item).strip()]
        if value in (None, ""):
            return []
        return [str(value).strip()]

    @staticmethod
    def node_assignment_text(value, keys):
        if isinstance(value, dict):
            for key in keys:
                if value.get(key):
                    return str(value.get(key))
            return ""
        if value in (None, ""):
            return ""
        return str(value)

    @classmethod
    def format_node_note_text(cls, note, sources):
        max_chars = cls.int_visual_option(sources, ("noteMaxChars", "annotationMaxChars", "commentMaxChars"), 72)
        line_chars = cls.int_visual_option(sources, ("noteLineChars", "annotationLineChars", "commentLineChars"), 18)
        max_lines = cls.int_visual_option(sources, ("noteMaxLines", "annotationMaxLines", "commentMaxLines"), 3)
        text = str(note or "").replace("\r\n", "\n").replace("\r", "\n")
        if len(text.replace("\n", "")) > max_chars:
            text = text[:max(0, max_chars - 3)].rstrip() + "..."
        wrapped = []
        for raw_line in text.split("\n"):
            wrapped.extend(cls.wrap_text_line(raw_line, max(4, line_chars)))
        if len(wrapped) > max(1, max_lines):
            wrapped = wrapped[:max(1, max_lines)]
            wrapped[-1] = wrapped[-1].rstrip(". ") + "..."
        return "\n".join(wrapped)

    @classmethod
    def node_note_position(cls, sources, bounds):
        position = ""
        for source in sources:
            if isinstance(source, dict):
                position = source.get("notePosition") or source.get("annotationPosition") or position
        normalized = str(position or "bottom").strip().lower()
        if normalized in {"right", "side", "east"}:
            return FLOW_NODE_WIDTH + 10, 8
        if normalized in {"left", "west"}:
            return -bounds.width() - 22, 8
        if normalized in {"top", "north"}:
            return 12, -bounds.height() - 12
        return 12, FLOW_NODE_HEIGHT + 8

    @staticmethod
    def note_color(sources, keys, fallback):
        for source in sources:
            if not isinstance(source, dict):
                continue
            for key in keys:
                value = source.get(key)
                if value is None:
                    continue
                color = QColor(str(value))
                if color.isValid():
                    return color
        return QColor(fallback)

    @staticmethod
    def node_visual_value(raw_node, key):
        if key in raw_node:
            return raw_node.get(key)
        visual = raw_node.get("visual") if isinstance(raw_node.get("visual"), dict) else {}
        return visual.get(key)


class FlowChartView(QGraphicsView):
    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.scene_obj = QGraphicsScene(self)
        self.setScene(self.scene_obj)
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setInteractive(True)
        self.zoom = 1.0
        self.layout_engine = LayeredFlowLayout(FlowLayoutConfig(
            node_width=FLOW_NODE_WIDTH,
            node_height=FLOW_NODE_HEIGHT,
            rank_gap=FLOW_NODE_RANK_GAP,
            node_gap=FLOW_NODE_ROW_GAP,
        ))
        self.edge_renderer = EdgeRenderer(FLOW_NODE_WIDTH, FLOW_NODE_HEIGHT, FLOW_NODE_RANK_GAP)
        self.node_items = {}
        self.edge_items = []
        self.edge_line_items = {}
        self.edge_base_pens = {}
        self.edge_label_items = {}
        self.edge_label_base_styles = {}
        self.edge_marker_items = {}
        self.edge_marker_base_styles = {}
        self.animated_edge_items = []
        self.edge_base_animation_speeds = {}
        self.edge_statuses = {}
        self.selected_uid = ""
        self.selected_edge_keys = set()
        self.animation_phase = 0.0
        self.animation_timer = QTimer(self)
        self.animation_timer.setInterval(60)
        self.animation_timer.timeout.connect(self.tick_edge_animation)
        self.group_items = []
        self.diagram_note_items = []
        self.pan_start_pos = None
        self.pan_start_h = 0
        self.pan_start_v = 0
        self.pan_button = None
        self.setMinimumHeight(420)
        self.viewport().setCursor(Qt.ArrowCursor)

    def rebuild(self, flow_data, selected_uid=None, highlight_selected_edges=True, reset_view=False):
        self.scene_obj.clear()
        self.node_items = {}
        self.edge_items = []
        self.edge_line_items = {}
        self.edge_base_pens = {}
        self.edge_label_items = {}
        self.edge_label_base_styles = {}
        self.edge_marker_items = {}
        self.edge_marker_base_styles = {}
        self.animated_edge_items = []
        self.edge_base_animation_speeds = {}
        self.edge_statuses = {}
        self.selected_uid = ""
        self.selected_edge_keys = set()
        self.animation_phase = 0.0
        self.animation_timer.stop()
        self.group_items = []
        self.group_items_by_key = {}
        self.diagram_note_items = []
        if not flow_data:
            self.scene_obj.setSceneRect(QRectF(0, 0, 900, 420))
            return

        nodes = list(flow_data.wrapper_by_uid.values())
        centers = {}
        positions = self.positions_for_flow(flow_data, nodes)
        render_model = FlowChartRenderModel.from_flow_data(flow_data, nodes, positions)
        for node_spec in render_model.nodes:
            node = node_spec.wrapper
            node_x, node_y = node_spec.x, node_spec.y
            extra_coco_paths = self.tab.template_coco_paths() if hasattr(self.tab, "template_coco_paths") else []
            item = FlowNodeItem(self, node, node_spec.index, node_x, node_y, extra_coco_paths)
            self.scene_obj.addItem(item)
            self.node_items[node.uid] = item
            item.set_selected(node.uid == selected_uid)
            centers[node.uid] = (node_x + FLOW_NODE_WIDTH / 2, node_y + FLOW_NODE_HEIGHT / 2)

        self.add_groups(render_model.groups)
        self.add_visual_edges(render_model.visual_edges)

        for edge in render_model.edges:
            if edge.source_uid in centers and edge.target_uid in centers:
                self.add_arrow(centers[edge.source_uid], centers[edge.target_uid], edge.visual, edge.source_uid, edge.target_uid)

        if nodes and not any(node.outgoing_uids() for node in nodes):
            previous_center = None
            for node in nodes:
                center = centers.get(node.uid)
                if previous_center is not None and center is not None:
                    self.add_arrow(previous_center, center, {})
                previous_center = center

        if highlight_selected_edges:
            self.set_selected_uid(selected_uid)
        else:
            self.selected_uid = str(selected_uid or "")
            self.selected_edge_keys = set()
            self.apply_edge_visual_state()
        self.add_diagram_note(render_model.diagram_note)
        self.update_scene_rect()
        if reset_view:
            self.reset_view(selected_uid)
        self.update_edge_animation_timer()

    def add_diagram_note(self, note_spec):
        data = note_spec.data if note_spec else {}
        if not data or not note_spec.visible:
            return
        if not FlowDiagramNoteItem.note_visible(data):
            return
        if not (FlowDiagramNoteItem.note_title(data) or FlowDiagramNoteItem.note_text(data)):
            return
        content_rect = self.scene_obj.itemsBoundingRect()
        if content_rect.isNull():
            content_rect = QRectF(0, 0, 900, 420)
        note_item = FlowDiagramNoteItem(content_rect, data)
        self.scene_obj.addItem(note_item)
        self.diagram_note_items.append(note_item)

    def positions_for_flow(self, flow_data, nodes):
        auto_positions = self.layout_engine_for_flow(flow_data).layout(nodes)
        if not self.use_manual_positions(flow_data):
            return self.apply_subgraph_directions(flow_data, nodes, auto_positions)
        positions = dict(auto_positions)
        for node in nodes:
            if not hasattr(node, "position"):
                continue
            x, y = node.position
            try:
                positions[node.uid] = (float(x), float(y))
            except (TypeError, ValueError):
                continue
        return positions

    def apply_subgraph_directions(self, flow_data, nodes, positions):
        positions = dict(positions)
        node_by_uid = {node.uid: node for node in nodes if node.uid}
        for _label, uids, style in FlowChartRenderModel.explicit_group_specs(flow_data):
            direction = self.group_direction(style)
            if not direction:
                continue
            group_uids = [uid for uid in uids if uid in node_by_uid]
            if len(group_uids) < 2 or self.group_has_external_edges(group_uids, node_by_uid):
                continue
            group_nodes = [node_by_uid[uid] for uid in group_uids]
            local_positions = self.layout_engine_for_group(flow_data, direction).layout(group_nodes)
            if not local_positions:
                continue
            old_rect = self.positions_rect(group_uids, positions)
            new_rect = self.positions_rect(group_uids, local_positions)
            if old_rect is None or new_rect is None:
                continue
            shift_x = old_rect.left() - new_rect.left()
            shift_y = old_rect.top() - new_rect.top()
            for uid in group_uids:
                x, y = local_positions[uid]
                positions[uid] = (x + shift_x, y + shift_y)
        return positions

    @staticmethod
    def group_direction(style):
        if not isinstance(style, dict):
            return ""
        for key in ("direction", "layoutDirection", "layout_direction", "dir"):
            value = style.get(key)
            if value not in (None, ""):
                return str(value)
        layout = style.get("layout")
        if isinstance(layout, dict):
            for key in ("direction", "layoutDirection", "layout_direction", "dir"):
                value = layout.get(key)
                if value not in (None, ""):
                    return str(value)
        return ""

    @staticmethod
    def group_has_external_edges(group_uids, node_by_uid):
        group_set = set(group_uids)
        for uid in group_uids:
            node = node_by_uid.get(uid)
            if not node:
                continue
            if any(target_uid not in group_set for target_uid in node.outgoing_uids()):
                return True
        for node in node_by_uid.values():
            if node.uid in group_set:
                continue
            if any(target_uid in group_set for target_uid in node.outgoing_uids()):
                return True
        return False

    def layout_engine_for_group(self, flow_data, direction):
        data = flow_data.data if flow_data and hasattr(flow_data, "data") else {}
        return LayeredFlowLayout(FlowLayoutConfig(
            node_width=FLOW_NODE_WIDTH,
            node_height=FLOW_NODE_HEIGHT,
            rank_gap=self.layout_number_for_flow(data, ("groupRankGap", "subgraphRankGap", "rankGap", "rank_gap", "rankSep", "ranksep"), FLOW_NODE_RANK_GAP),
            node_gap=self.layout_number_for_flow(data, ("groupNodeGap", "subgraphNodeGap", "nodeGap", "node_gap", "nodeSep", "nodesep"), FLOW_NODE_ROW_GAP),
            margin_x=0,
            margin_y=0,
            direction=direction,
        ), data)

    @staticmethod
    def positions_rect(uids, positions):
        rect = QRectF()
        for uid in uids:
            if uid not in positions:
                continue
            x, y = positions[uid]
            node_rect = QRectF(float(x), float(y), FLOW_NODE_WIDTH, FLOW_NODE_HEIGHT)
            rect = node_rect if rect.isNull() else rect.united(node_rect)
        return None if rect.isNull() else rect

    @staticmethod
    def use_manual_positions(flow_data):
        data = flow_data.data if flow_data and hasattr(flow_data, "data") else {}
        if not isinstance(data, dict):
            return False
        sources = [
            data,
            data.get("layout") if isinstance(data.get("layout"), dict) else {},
            data.get("metadata") if isinstance(data.get("metadata"), dict) else {},
        ]
        metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
        if isinstance(metadata.get("layout"), dict):
            sources.append(metadata.get("layout"))

        for source in sources:
            mode = str(source.get("mode", source.get("layoutMode", "")) or "").strip().lower()
            if mode in {"manual", "fixed", "absolute", "positioned"}:
                return True
            if mode in {"auto", "automatic", "layered", "dagre", "mermaid"}:
                return False
            for key in ("auto", "autoLayout", "automaticLayout"):
                if key in source:
                    return not FlowChartView.param_bool(source.get(key), True)
            for key in ("manual", "manualLayout", "usePositions", "usePosition"):
                if key in source:
                    return FlowChartView.param_bool(source.get(key), False)
        return False

    @staticmethod
    def param_bool(value, default=False):
        if value is None:
            return default
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        if isinstance(value, str):
            text = value.strip().lower()
            if text in {"1", "true", "yes", "y", "on"}:
                return True
            if text in {"0", "false", "no", "n", "off", ""}:
                return False
        return bool(value)

    def layout_engine_for_flow(self, flow_data):
        data = flow_data.data if flow_data and hasattr(flow_data, "data") else {}
        return LayeredFlowLayout(FlowLayoutConfig(
            node_width=FLOW_NODE_WIDTH,
            node_height=FLOW_NODE_HEIGHT,
            rank_gap=self.layout_number_for_flow(data, ("rankGap", "rank_gap", "rankSep", "ranksep", "rankSpacing", "rank_spacing"), FLOW_NODE_RANK_GAP),
            node_gap=self.layout_number_for_flow(data, ("nodeGap", "node_gap", "nodeSep", "nodesep", "nodeSpacing", "node_spacing"), FLOW_NODE_ROW_GAP),
            margin_x=self.layout_number_for_flow(data, ("marginX", "margin_x", "paddingX", "padding_x"), 40),
            margin_y=self.layout_number_for_flow(data, ("marginY", "margin_y", "paddingY", "padding_y"), 40),
            direction=self.layout_direction_for_flow(flow_data),
        ), data)

    @classmethod
    def layout_number_for_flow(cls, flow_data, keys, fallback):
        if not isinstance(flow_data, dict):
            return fallback
        for source in cls.layout_sources_for_flow(flow_data):
            for key in keys:
                if key not in source:
                    continue
                try:
                    return int(float(source.get(key)))
                except (TypeError, ValueError):
                    continue
        return fallback

    @staticmethod
    def layout_sources_for_flow(flow_data):
        sources = []
        if isinstance(flow_data, dict):
            sources.append(flow_data)
            layout = flow_data.get("layout")
            if isinstance(layout, dict):
                sources.append(layout)
            visual = flow_data.get("visual")
            if isinstance(visual, dict):
                sources.append(visual)
            metadata = flow_data.get("metadata")
            if isinstance(metadata, dict):
                sources.append(metadata)
                metadata_layout = metadata.get("layout")
                if isinstance(metadata_layout, dict):
                    sources.append(metadata_layout)
        return sources

    @staticmethod
    def layout_direction_for_flow(flow_data):
        data = flow_data.data if flow_data and hasattr(flow_data, "data") else {}
        if not isinstance(data, dict):
            return "TD"
        for source in (
            data,
            data.get("layout") if isinstance(data.get("layout"), dict) else {},
            data.get("metadata") if isinstance(data.get("metadata"), dict) else {},
        ):
            direction = source.get("direction") if isinstance(source, dict) else ""
            if direction:
                return str(direction)
        metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
        layout = metadata.get("layout") if isinstance(metadata.get("layout"), dict) else {}
        return str(layout.get("direction") or "TD")

    def add_groups(self, group_specs):
        for group_spec in group_specs or ():
            label, uids, style = group_spec.label, group_spec.uids, group_spec.style
            rect = self.group_rect_for_uids(uids)
            if rect is None:
                continue
            group_item = FlowGroupItem(label, rect, style)
            self.scene_obj.addItem(group_item)
            self.group_items.append(group_item)
            self.index_group_item(group_item, label, style)

    def index_group_item(self, group_item, label, style=None):
        style = style or {}
        for value in (
            label,
            style.get("id"),
            style.get("label"),
            style.get("title"),
            style.get("name"),
        ):
            if value in (None, ""):
                continue
            key = str(value).strip()
            if key:
                self.group_items_by_key[key] = group_item

    def add_visual_edges(self, visual_edge_specs):
        for edge in visual_edge_specs or ():
            source = edge.source
            target = edge.target
            source_item = self.visual_edge_item(source)
            target_item = self.visual_edge_item(target)
            if source_item is None or target_item is None:
                continue
            self.add_arrow_between_items(source_item, target_item, edge.visual, source, target)

    def visual_edge_item(self, key):
        if key in self.node_items:
            return self.node_items[key]
        return self.group_items_by_key.get(key)

    def group_rect_for_uids(self, uids):
        rect = QRectF()
        for uid in uids:
            item = self.node_items.get(uid)
            if not item:
                continue
            item_rect = item.sceneBoundingRect()
            rect = item_rect if rect.isNull() else rect.united(item_rect)
        if rect.isNull():
            return None
        return rect.adjusted(-28, -42, 28, 28)

    def update_scene_rect(self):
        content_rect = self.scene_obj.itemsBoundingRect()
        if content_rect.isNull():
            self.scene_obj.setSceneRect(QRectF(0, 0, 900, 420))
            return
        margin = 180
        padded = content_rect.adjusted(-margin, -margin, margin, margin)
        minimum = QRectF(
            0,
            0,
            max(900, content_rect.right() + margin),
            max(420, content_rect.bottom() + margin),
        )
        self.scene_obj.setSceneRect(padded.united(minimum))

    def reset_view(self, center_uid=None):
        self.resetTransform()
        self.zoom = 1.0
        item = self.node_items.get(center_uid)
        if item is not None:
            self.centerOn(item)
            return
        content_rect = self.scene_obj.itemsBoundingRect()
        if not content_rect.isNull():
            self.centerOn(content_rect.center())

    def set_selected_uid(self, selected_uid):
        self.selected_uid = str(selected_uid or "")
        for uid, item in self.node_items.items():
            item.set_selected(uid == self.selected_uid)
        self.selected_edge_keys = self.edge_keys_for_selected_uid(self.selected_uid)
        self.apply_edge_visual_state()

    def edge_keys_for_selected_uid(self, selected_uid):
        if not selected_uid:
            return set()
        return {
            key for key in self.edge_line_items
            if key[0] == selected_uid or key[1] == selected_uid
        }

    def set_node_status(self, uid, status):
        item = self.node_items.get(uid)
        if item:
            item.set_status(status)

    def clear_statuses(self):
        for item in self.node_items.values():
            item.set_status("")
        self.clear_edge_statuses()

    def set_edge_statuses(self, statuses):
        self.edge_statuses = dict(statuses or {})
        self.apply_edge_visual_state()

    def apply_edge_visual_state(self):
        self.reset_edge_visual_state()
        statuses = self.edge_statuses or {}
        for (source_uid, target_uid), line in self.edge_line_items.items():
            key = (source_uid, target_uid)
            if key in self.selected_edge_keys:
                self.set_edge_selected(key, line)
                continue
            source_status = statuses.get(source_uid) or ""
            target_status = statuses.get(target_uid) or ""
            if not self.should_highlight_edge(source_status, target_status):
                continue
            base_pen = self.edge_base_pens.get(line) or line.pen()
            color = self.edge_status_color(source_status, target_status)
            width = max(3, int(base_pen.widthF()) + 1)
            line.setPen(QPen(color, width, Qt.SolidLine))
            line.setZValue(0)
            self.set_edge_label_status(key, color)
            self.set_edge_marker_status(key, color)
        self.update_edge_animation_timer()

    def reset_edge_visual_state(self):
        self.animated_edge_items = []
        for line, pen in list(self.edge_base_pens.items()):
            if line.scene() is not self.scene_obj:
                continue
            line.setPen(QPen(pen))
            line.setZValue(-1)
            base_speed = self.edge_base_animation_speeds.get(line)
            line.setData(FLOW_EDGE_ANIMATION_ROLE, base_speed)
            if base_speed:
                self.animated_edge_items.append(line)
        self.clear_edge_label_statuses()
        self.clear_edge_marker_statuses()

    def set_edge_selected(self, key, line):
        base_pen = self.edge_base_pens.get(line) or line.pen()
        color = QColor("#4aa3ff")
        selected_pen = QPen(color, max(4, int(base_pen.widthF()) + 2), Qt.CustomDashLine)
        selected_pen.setDashPattern([10, 5])
        selected_pen.setDashOffset(self.animation_phase)
        line.setPen(selected_pen)
        line.setData(FLOW_EDGE_ANIMATION_ROLE, "fast")
        line.setZValue(2)
        if line not in self.animated_edge_items:
            self.animated_edge_items.append(line)
        self.set_edge_label_status(key, color)
        self.set_edge_marker_status(key, color)

    def clear_edge_statuses(self):
        self.edge_statuses = {}
        self.apply_edge_visual_state()

    def set_edge_label_status(self, key, color):
        for item in self.edge_label_items.get(key, []):
            if item.scene() is not self.scene_obj:
                continue
            if isinstance(item, QGraphicsTextItem):
                item.setDefaultTextColor(color)
            elif isinstance(item, QGraphicsSimpleTextItem):
                item.setBrush(QBrush(color))
            elif isinstance(item, QGraphicsRectItem):
                item.setPen(QPen(color, 1.5))

    def clear_edge_label_statuses(self):
        for item, style in list(self.edge_label_base_styles.items()):
            if item.scene() is not self.scene_obj:
                continue
            if isinstance(item, QGraphicsTextItem):
                item.setDefaultTextColor(style)
            elif isinstance(item, QGraphicsSimpleTextItem):
                item.setBrush(QBrush(style))
            elif isinstance(item, QGraphicsRectItem):
                brush, pen = style
                item.setBrush(QBrush(brush))
                item.setPen(QPen(pen))

    def set_edge_marker_status(self, key, color):
        for item in self.edge_marker_items.get(key, []):
            if item.scene() is not self.scene_obj:
                continue
            pen = QPen(item.pen())
            pen.setColor(color)
            item.setPen(pen)
            if item.data(FLOW_EDGE_MARKER_ROLE) == "arrow":
                item.setBrush(QBrush(color))

    def clear_edge_marker_statuses(self):
        for item, style in list(self.edge_marker_base_styles.items()):
            if item.scene() is not self.scene_obj:
                continue
            brush, pen = style
            item.setBrush(QBrush(brush))
            item.setPen(QPen(pen))

    @staticmethod
    def should_highlight_edge(source_status, target_status):
        if not source_status or not target_status:
            return False
        active = {"running", "success", "failure", "error", "skipped"}
        return source_status in active and target_status in active

    @staticmethod
    def edge_status_color(source_status, target_status):
        if target_status == "running":
            return QColor("#4aa3ff")
        if target_status:
            return FlowNodeItem.status_color(target_status)
        return FlowNodeItem.status_color(source_status)

    def add_arrow(self, start, end, edge_visual=None, source_uid=None, target_uid=None):
        edge_visual = edge_visual or {}
        if edge_visual.get("style") in {"hidden", "invisible"}:
            return
        start_point, end_point, orientation = self.edge_renderer.anchor_points(start, end)
        self.add_edge_path(start_point, end_point, orientation, edge_visual, source_uid, target_uid)

    def add_arrow_between_items(self, source_item, target_item, edge_visual=None, source_uid=None, target_uid=None):
        edge_visual = edge_visual or {}
        if edge_visual.get("style") in {"hidden", "invisible"}:
            return
        source_rect = source_item.sceneBoundingRect()
        target_rect = target_item.sceneBoundingRect()
        start_point, end_point, orientation = self.edge_renderer.anchor_points_for_rects(source_rect, target_rect)
        self.add_edge_path(start_point, end_point, orientation, edge_visual, source_uid, target_uid)

    def add_edge_path(self, start_point, end_point, orientation, edge_visual, source_uid=None, target_uid=None):
        pen = self.edge_pen(edge_visual)
        path = self.edge_renderer.path(start_point, end_point, orientation, edge_visual)
        line = QGraphicsPathItem(path)
        line.setPen(pen)
        self.configure_edge_animation(line, edge_visual, pen)
        if source_uid and target_uid:
            key = (str(source_uid), str(target_uid))
            line.setData(FLOW_EDGE_KEY_ROLE, f"{key[0]}->{key[1]}")
            self.edge_line_items[key] = line
            self.edge_base_pens[line] = QPen(line.pen())
        edge_tooltip = self.edge_tooltip(edge_visual)
        if edge_tooltip:
            line.setToolTip(edge_tooltip)
        line.setZValue(-1)
        self.scene_obj.addItem(line)
        self.edge_items.append(line)
        edge_key = (str(source_uid), str(target_uid)) if source_uid and target_uid else None
        self.add_edge_markers(path, edge_visual, pen, edge_key)
        self.add_edge_label(path, edge_visual, edge_key)

    def configure_edge_animation(self, line, edge_visual, pen):
        animated = EdgeRenderer.animated_pen(edge_visual, pen, self.animation_phase)
        if animated is None:
            return
        animated_pen, speed = animated
        line.setPen(animated_pen)
        line.setData(FLOW_EDGE_ANIMATION_ROLE, speed)
        self.edge_base_animation_speeds[line] = speed
        self.animated_edge_items.append(line)

    @staticmethod
    def edge_animation_enabled(edge_visual):
        return EdgeRenderer.animation_enabled(edge_visual)

    @staticmethod
    def edge_animation_speed(edge_visual):
        return EdgeRenderer.animation_speed(edge_visual or {})

    def update_edge_animation_timer(self):
        if self.animated_edge_items:
            self.animation_timer.start()
        else:
            self.animation_timer.stop()

    def tick_edge_animation(self):
        if not self.animated_edge_items:
            self.animation_timer.stop()
            return
        self.animation_phase -= 1.4
        for line in list(self.animated_edge_items):
            if line.scene() is not self.scene_obj:
                self.animated_edge_items.remove(line)
                continue
            pen = QPen(line.pen())
            speed = line.data(FLOW_EDGE_ANIMATION_ROLE)
            step = 2.4 if speed == "fast" else 1.2
            pen.setDashOffset(self.animation_phase * step)
            line.setPen(pen)

    @classmethod
    def edge_path(cls, start_point, end_point, orientation, edge_visual=None):
        return EdgeRenderer(FLOW_NODE_WIDTH, FLOW_NODE_HEIGHT, FLOW_NODE_RANK_GAP).path(
            start_point,
            end_point,
            orientation,
            edge_visual,
        )

    @staticmethod
    def normalized_edge_curve(edge_visual):
        return EdgeRenderer.normalized_edge_curve(edge_visual)

    @staticmethod
    def add_step_edge_path(path, start_point, end_point, orientation, curve):
        EdgeRenderer.add_step_edge_path(path, start_point, end_point, orientation, curve)

    @staticmethod
    def edge_anchor_points(start, end):
        return EdgeRenderer(FLOW_NODE_WIDTH, FLOW_NODE_HEIGHT, FLOW_NODE_RANK_GAP).anchor_points(start, end)

    @staticmethod
    def edge_anchor_points_for_rects(source_rect, target_rect):
        return EdgeRenderer.anchor_points_for_rects(source_rect, target_rect)

    def add_edge_markers(self, path, edge_visual, pen, edge_key=None):
        tooltip = self.edge_tooltip(edge_visual)
        self.add_edge_marker(path, edge_visual.get("tail", "none"), pen, at_end=False, tooltip=tooltip, edge_key=edge_key)
        self.add_edge_marker(path, edge_visual.get("head", "arrow"), pen, at_end=True, tooltip=tooltip, edge_key=edge_key)

    def add_edge_marker(self, path, marker, pen, at_end, tooltip="", edge_key=None):
        marker = str(marker or "none").strip().lower()
        if marker in {"", "none", "line", "open", "no-arrow"}:
            return
        geometry = EdgeRenderer.marker_geometry(path, at_end)
        if geometry is None:
            return
        point, unit, normal = geometry
        if marker == "circle":
            marker_item = self.add_circle_marker(point, pen, tooltip)
        elif marker == "cross":
            marker_item = self.add_cross_marker(point, unit, normal, pen, tooltip)
        elif marker in {"arrow", "normal", "triangle"}:
            marker_item = self.add_arrow_marker(point, unit, normal, pen, tooltip)
        else:
            marker_item = None
        if edge_key and marker_item is not None:
            self.edge_marker_items.setdefault(edge_key, []).append(marker_item)
            self.edge_marker_base_styles[marker_item] = (QBrush(marker_item.brush()), QPen(marker_item.pen()))

    def add_arrow_marker(self, point, unit, normal, pen, tooltip=""):
        base = QPointF(point.x() - unit.x() * 12, point.y() - unit.y() * 12)
        arrow = QPolygonF([
            point,
            QPointF(base.x() + normal.x() * 6, base.y() + normal.y() * 6),
            QPointF(base.x() - normal.x() * 6, base.y() - normal.y() * 6),
        ])
        marker_item = self.scene_obj.addPolygon(arrow, QPen(Qt.NoPen), QBrush(pen.color()))
        marker_item.setData(FLOW_EDGE_MARKER_ROLE, "arrow")
        if tooltip:
            marker_item.setToolTip(tooltip)
        marker_item.setZValue(-1)
        self.edge_items.append(marker_item)
        return marker_item

    def add_circle_marker(self, point, pen, tooltip=""):
        radius = 5
        marker_item = self.scene_obj.addEllipse(
            point.x() - radius,
            point.y() - radius,
            radius * 2,
            radius * 2,
            QPen(pen.color(), 2),
            QBrush(QColor("#2c3138")),
        )
        marker_item.setData(FLOW_EDGE_MARKER_ROLE, "circle")
        if tooltip:
            marker_item.setToolTip(tooltip)
        marker_item.setZValue(-1)
        self.edge_items.append(marker_item)
        return marker_item

    def add_cross_marker(self, point, unit, normal, pen, tooltip=""):
        size = 6
        path = QPainterPath()
        a = QPointF(point.x() + normal.x() * size + unit.x() * size, point.y() + normal.y() * size + unit.y() * size)
        b = QPointF(point.x() - normal.x() * size - unit.x() * size, point.y() - normal.y() * size - unit.y() * size)
        c = QPointF(point.x() + normal.x() * size - unit.x() * size, point.y() + normal.y() * size - unit.y() * size)
        d = QPointF(point.x() - normal.x() * size + unit.x() * size, point.y() - normal.y() * size + unit.y() * size)
        path.moveTo(a)
        path.lineTo(b)
        path.moveTo(c)
        path.lineTo(d)
        marker_item = QGraphicsPathItem(path)
        marker_item.setPen(QPen(pen.color(), 2))
        marker_item.setData(FLOW_EDGE_MARKER_ROLE, "cross")
        if tooltip:
            marker_item.setToolTip(tooltip)
        marker_item.setZValue(-1)
        self.scene_obj.addItem(marker_item)
        self.edge_items.append(marker_item)
        return marker_item

    def edge_pen(self, edge_visual):
        return EdgeRenderer.pen(edge_visual)

    def add_edge_label(self, path, edge_visual, edge_key=None):
        label = str((edge_visual or {}).get("label") or "").strip()
        if not label:
            return
        tooltip = self.edge_tooltip(edge_visual) or label
        formatted = self.format_edge_label(label, edge_visual)
        color = self.edge_label_color(edge_visual, "labelColor", "#d8dee9")
        if self.edge_markdown_enabled(edge_visual, formatted):
            text_item = QGraphicsTextItem()
            text_item.document().setDocumentMargin(0)
            text_item.setDefaultTextColor(color)
            text_item.setHtml(FlowNodeItem.markdown_text_to_html(formatted))
        else:
            text_item = QGraphicsSimpleTextItem(formatted)
            text_item.setBrush(QBrush(color))
        text_item.setToolTip(tooltip)
        label_position = self.edge_label_position(edge_visual)
        point = path.pointAtPercent(label_position)
        side_x, side_y = self.edge_label_side_offset(path, label_position, edge_visual)
        offset_x, offset_y = self.edge_label_offset(edge_visual)
        point = QPointF(point.x() + side_x + offset_x, point.y() + side_y + offset_y)
        bounds = text_item.boundingRect()
        padding_x = 6
        padding_y = 3
        background = QGraphicsRectItem(
            point.x() - bounds.width() / 2 - padding_x,
            point.y() - bounds.height() / 2 - padding_y,
            bounds.width() + padding_x * 2,
            bounds.height() + padding_y * 2,
        )
        background.setBrush(QBrush(self.edge_label_color(edge_visual, "labelBackground", "#2c3138")))
        background.setPen(QPen(self.edge_label_color(edge_visual, "labelBorderColor", "#59636e"), 1))
        background.setToolTip(tooltip)
        background.setZValue(0)
        text_item.setPos(point.x() - bounds.width() / 2, point.y() - bounds.height() / 2)
        text_item.setZValue(1)
        self.scene_obj.addItem(background)
        self.scene_obj.addItem(text_item)
        self.edge_items.extend([background, text_item])
        if edge_key:
            self.edge_label_items.setdefault(edge_key, []).extend([background, text_item])
            self.edge_label_base_styles[background] = (QBrush(background.brush()), QPen(background.pen()))
            if isinstance(text_item, QGraphicsTextItem):
                self.edge_label_base_styles[text_item] = QColor(text_item.defaultTextColor())
            else:
                self.edge_label_base_styles[text_item] = QColor(text_item.brush().color())

    @staticmethod
    def edge_tooltip(edge_visual):
        return EdgeRenderer.tooltip(edge_visual)

    @classmethod
    def format_edge_label(cls, label, edge_visual=None):
        return EdgeRenderer.format_label(label, edge_visual)

    @staticmethod
    def edge_markdown_enabled(edge_visual, text):
        return markdown_label_enabled(edge_visual, text)

    @staticmethod
    def wrap_label_line(text, line_chars):
        return EdgeRenderer.wrap_label_line(text, line_chars)

    @staticmethod
    def edge_label_position(edge_visual):
        return EdgeRenderer.label_position(edge_visual)

    @staticmethod
    def edge_label_offset(edge_visual):
        return EdgeRenderer.label_offset(edge_visual)

    @classmethod
    def edge_label_side_offset(cls, path, position, edge_visual):
        return EdgeRenderer.label_side_offset(path, position, edge_visual)

    @staticmethod
    def normalized_edge_label_side(edge_visual):
        return EdgeRenderer.normalized_label_side(edge_visual)

    @staticmethod
    def edge_label_side_distance(edge_visual):
        return EdgeRenderer.label_side_distance(edge_visual)

    @staticmethod
    def edge_label_color(edge_visual, key, fallback):
        return EdgeRenderer.label_color(edge_visual, key, fallback)

    def select_node(self, uid):
        self.tab.select_node(uid)

    def open_child_visual_flow(self, uid):
        if hasattr(self.tab, "open_child_visual_flow"):
            return self.tab.open_child_visual_flow(uid)
        return False

    def wheelEvent(self, event):
        if not event.modifiers() & Qt.ControlModifier:
            super().wheelEvent(event)
            return
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        new_zoom = self.zoom * factor
        if 0.35 <= new_zoom <= 2.5:
            self.zoom = new_zoom
            self.scale(factor, factor)
        event.accept()

    def mousePressEvent(self, event):
        if event.button() in {Qt.MiddleButton, Qt.RightButton}:
            self.start_pan(event)
            event.accept()
            return
        if event.button() == Qt.LeftButton and self.edge_item_at(event.position().toPoint()) is not None:
            event.accept()
            return
        if event.button() == Qt.LeftButton and self.node_uid_at(event.position().toPoint()) is None:
            self.start_pan(event)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.pan_start_pos is not None and self.pan_button is not None and event.buttons() & self.pan_button:
            pos = event.position().toPoint()
            delta = pos - self.pan_start_pos
            self.horizontalScrollBar().setValue(self.pan_start_h - delta.x())
            self.verticalScrollBar().setValue(self.pan_start_v - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.pan_button is not None and event.button() == self.pan_button and self.pan_start_pos is not None:
            self.pan_start_pos = None
            self.pan_button = None
            self.viewport().setCursor(Qt.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton and self.node_uid_at(event.position().toPoint()) is None:
            if hasattr(self.tab, "show_visual_flow_info"):
                self.tab.show_visual_flow_info()
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def start_pan(self, event):
        self.pan_start_pos = event.position().toPoint()
        self.pan_start_h = self.horizontalScrollBar().value()
        self.pan_start_v = self.verticalScrollBar().value()
        self.pan_button = event.button()
        self.viewport().setCursor(Qt.ClosedHandCursor)

    def node_uid_at(self, viewport_pos):
        item = self.itemAt(viewport_pos)
        while item is not None:
            if isinstance(item, FlowNodeItem):
                return item.uid
            item = item.parentItem()
        return None

    def edge_item_at(self, viewport_pos):
        item = self.itemAt(viewport_pos)
        edge_items = set(self.edge_items)
        while item is not None:
            if item in edge_items:
                return item
            item = item.parentItem()
        return None
