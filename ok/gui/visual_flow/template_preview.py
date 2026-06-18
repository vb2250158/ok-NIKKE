import json
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsRectItem

from ok import og
from ok.feature.TemplateRef import template_ref_name
from ok.util.logger import Logger
from ok.util.file import workspace_path_candidates

logger = Logger.get_logger(__name__)

PRIMARY_TEMPLATE_KEYS = ("template", "feature")
OCR_SCOPE_TEMPLATE_KEYS = ("box_template", "scope_template", "region_template", "ocr_template")
RELATED_TEMPLATE_KEYS = ("source_template", "from_template", "target_template", "to_template")
TEMPLATE_LIST_KEYS = ("templates", "all", "any", "none")
TEMPLATE_PREVIEW_CACHE = {}


def template_names_for_node(node):
    """Return template annotation names used by a visual-flow node."""
    raw_node = _raw_node(node)
    params = raw_node.get("params") or {}
    if not isinstance(params, dict):
        params = {}

    node_type = raw_node.get("type") or ""
    action_name = str(params.get("action") or "")
    condition_name = str(params.get("condition") or "")
    is_ocr_node = action_name in {"click_ocr", "click_level_up_confirm"} or condition_name == "ocr_visible"
    is_template_node = (
        "template" in action_name
        or "template" in condition_name
        or is_ocr_node
        or any(params.get(key) for key in PRIMARY_TEMPLATE_KEYS + OCR_SCOPE_TEMPLATE_KEYS + RELATED_TEMPLATE_KEYS + TEMPLATE_LIST_KEYS)
    )
    branches = raw_node.get("branches") or []
    if node_type not in {"action", "condition", "flow_choice"} and not is_template_node:
        return []

    names = []
    for key in PRIMARY_TEMPLATE_KEYS:
        _append_template_name(names, params.get(key))
    for key in OCR_SCOPE_TEMPLATE_KEYS:
        _append_template_name(names, params.get(key))
    if is_ocr_node and isinstance(params.get("box"), str):
        _append_template_name(names, params.get("box"))
    if not names and is_template_node:
        _append_template_name(names, params.get("name"))
    for key in RELATED_TEMPLATE_KEYS + TEMPLATE_LIST_KEYS:
        _append_template_name(names, params.get(key))
    for branch in branches if isinstance(branches, list) else []:
        if isinstance(branch, dict):
            for key in PRIMARY_TEMPLATE_KEYS + TEMPLATE_LIST_KEYS:
                _append_template_name(names, branch.get(key))
    return names


def primary_template_name(node):
    names = template_names_for_node(node)
    return names[0] if names else ""


def template_preview_pixmap(template_name, max_size, extra_coco_paths=None):
    if not template_name:
        return None
    for coco_path in _coco_path_candidates(extra_coco_paths):
        pixmap = _template_pixmap_from_coco(coco_path, template_name)
        if pixmap is not None and not pixmap.isNull():
            return pixmap.scaled(max_size, max_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return None


def template_preview_pixmaps_for_node(node, max_size, extra_coco_paths=None, max_count=None):
    paths = [*list(extra_coco_paths or []), *_node_coco_path_candidates(node)]
    previews = []
    for template_name in template_names_for_node(node):
        pixmap = template_preview_pixmap(template_name, max_size, paths)
        if pixmap is not None and not pixmap.isNull():
            previews.append((template_name, pixmap))
        if max_count and len(previews) >= max_count:
            break
    return previews


def template_preview_grid_pixmap(node, item_size, extra_coco_paths=None, columns=3, max_count=None, spacing=6):
    previews = template_preview_pixmaps_for_node(node, item_size, extra_coco_paths, max_count)
    if not previews:
        return None, []
    columns = max(1, min(columns, len(previews)))
    rows = (len(previews) + columns - 1) // columns
    width = columns * item_size + (columns - 1) * spacing
    height = rows * item_size + (rows - 1) * spacing
    grid = QPixmap(width, height)
    grid.fill(Qt.transparent)
    painter = QPainter(grid)
    try:
        for index, (_name, pixmap) in enumerate(previews):
            column = index % columns
            row = index // columns
            x = column * (item_size + spacing) + (item_size - pixmap.width()) / 2
            y = row * (item_size + spacing) + (item_size - pixmap.height()) / 2
            painter.drawPixmap(int(x), int(y), pixmap)
    finally:
        painter.end()
    return grid, [name for name, _pixmap in previews]


def add_template_preview_item(parent_item, node, x, y, size, extra_coco_paths=None):
    return add_template_preview_items(parent_item, node, x, y, size, extra_coco_paths, max_count=1)


def add_template_preview_items(parent_item, node, x, y, size, extra_coco_paths=None, max_count=3, spacing=4):
    previews = template_preview_pixmaps_for_node(node, size, extra_coco_paths, max_count)
    if not previews:
        return False

    tooltip = "\n".join(template_names_for_node(node))
    count = len(previews)
    display_size = size
    columns = count
    if count > 3:
        display_size = max(18, min(size, 22))
        columns = 3
    rows = (count + columns - 1) // columns
    grid_width = columns * display_size + (columns - 1) * spacing
    grid_height = rows * display_size + (rows - 1) * spacing
    start_x = x + size - grid_width
    start_y = y + max(0, size - grid_height) / 2
    for index, (template_name, pixmap) in enumerate(previews):
        column = index % columns
        row = index // columns
        item_x = start_x + column * (display_size + spacing)
        item_y = start_y + row * (display_size + spacing)
        border = QGraphicsRectItem(item_x, item_y, display_size, display_size, parent_item)
        border.setPen(QPen(QColor("#5f6b7a"), 1))
        border.setBrush(QBrush(QColor("#1f2328")))
        border.setZValue(1)
        border.setToolTip(tooltip)

        if pixmap.width() > display_size or pixmap.height() > display_size:
            pixmap = pixmap.scaled(display_size, display_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pixmap_item = QGraphicsPixmapItem(pixmap, parent_item)
        pixmap_item.setPos(item_x + (display_size - pixmap.width()) / 2, item_y + (display_size - pixmap.height()) / 2)
        pixmap_item.setZValue(2)
        pixmap_item.setToolTip(template_name)
    return True


def clear_template_preview_cache():
    TEMPLATE_PREVIEW_CACHE.clear()


def _raw_node(node):
    if hasattr(node, "to_dict"):
        return node.to_dict()
    data = getattr(node, "data", None)
    if isinstance(data, dict):
        return data
    return node if isinstance(node, dict) else {}


def _append_template_name(names, value):
    if isinstance(value, dict):
        value = template_ref_name(value)
        if value and value not in names:
            names.append(value)
        return
    if isinstance(value, str):
        value = value.strip()
        if value and value not in names:
            names.append(value)
        return
    if isinstance(value, (list, tuple, set)):
        for item in value:
            _append_template_name(names, item)


def _node_coco_path_candidates(node):
    raw_node = _raw_node(node)
    visual = raw_node.get("visual") or {}
    if not isinstance(visual, dict):
        return []
    source_image = visual.get("sourceImage")
    if not source_image:
        return []
    return [os.path.join(os.path.dirname(str(source_image)), "coco_annotations.json")]


def _coco_path_candidates(extra_paths=None):
    paths = []
    for path in extra_paths or []:
        _append_path_candidate(paths, path)

    template_matching = getattr(og, "config", {}).get("template_matching") if getattr(og, "config", None) else None
    if isinstance(template_matching, dict):
        _append_path_candidate(paths, template_matching.get("coco_feature_json"))

    executor = getattr(og, "executor", None)
    feature_set = getattr(executor, "feature_set", None)
    if feature_set is not None:
        _append_path_candidate(paths, getattr(feature_set, "coco_json", None))

    _append_path_candidate(paths, os.path.join("ok_templates", "coco_annotations.json"))
    return paths


def _append_path_candidate(paths, path):
    if not path:
        return
    path = os.path.normpath(str(path))
    if os.path.isdir(path):
        path = os.path.join(path, "coco_annotations.json")
    if os.path.basename(path).lower() != "coco_annotations.json":
        path = os.path.join(os.path.dirname(path), "coco_annotations.json")

    for resolved in _resolve_path_candidates(path):
        if os.path.exists(resolved) and resolved not in paths:
            paths.append(resolved)


def _resolve_path_candidates(path):
    config = getattr(og, "config", {}) if getattr(og, "config", None) else {}
    return workspace_path_candidates(path, config)


def _template_pixmap_from_coco(coco_path, template_name):
    mtime = os.path.getmtime(coco_path)
    cache_key = (os.path.abspath(coco_path), mtime, template_name)
    if cache_key in TEMPLATE_PREVIEW_CACHE:
        return TEMPLATE_PREVIEW_CACHE[cache_key]

    pixmap = _load_template_pixmap(coco_path, template_name)
    TEMPLATE_PREVIEW_CACHE[cache_key] = pixmap
    return pixmap


def _load_template_pixmap(coco_path, template_name):
    try:
        with open(coco_path, "r", encoding="utf-8-sig") as file:
            data = json.load(file)
    except Exception as exc:
        logger.error(f"Failed to load template preview COCO json {coco_path}: {exc}")
        return None

    category_ids = {
        category.get("id")
        for category in data.get("categories", [])
        if category.get("name") == template_name
    }
    if not category_ids:
        return None

    image_by_id = {
        image.get("id"): image
        for image in data.get("images", [])
    }
    for annotation in data.get("annotations", []):
        if annotation.get("category_id") not in category_ids:
            continue
        image_info = image_by_id.get(annotation.get("image_id"))
        if not image_info:
            continue
        pixmap = _crop_annotation(coco_path, image_info, annotation)
        if pixmap is not None and not pixmap.isNull():
            return pixmap
    return None


def _crop_annotation(coco_path, image_info, annotation):
    file_name = image_info.get("file_name") or ""
    image_path = file_name if os.path.isabs(file_name) else os.path.join(os.path.dirname(coco_path), file_name)
    image_path = os.path.normpath(image_path)
    pixmap = QPixmap(image_path)
    if pixmap.isNull():
        return None

    bbox = annotation.get("bbox") or []
    if len(bbox) < 4:
        return None
    x, y, width, height = [int(round(value)) for value in bbox[:4]]
    x = max(0, min(x, pixmap.width() - 1))
    y = max(0, min(y, pixmap.height() - 1))
    width = max(1, min(width, pixmap.width() - x))
    height = max(1, min(height, pixmap.height() - y))
    return pixmap.copy(x, y, width, height)
