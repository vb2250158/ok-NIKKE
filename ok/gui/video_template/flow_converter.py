import os
import uuid
from dataclasses import dataclass

from ok.feature.TemplateRef import (
    TEMPLATE_REF_TYPE_RULE,
    template_param_value,
    template_ref,
    template_ref_name,
    visual_rule_template_names_from_samples,
)
from ok.feature.VisualRuleTemplate import visual_rule_name_for_template
from ok.task.visual_flow_types import FLOW_TYPE_FLOW_CHART, VISUAL_FLOW_TYPE_KEY
from ok.util.image_io import cv_imread


DEFAULT_TEMPLATE_THRESHOLD = 0.72


@dataclass
class VideoTemplateFlowConversionResult:
    flow_data: dict
    summary: dict


def build_flow_chart_from_video_template_package(package, rule_names=None):
    return build_flow_chart_from_video_template_data(
        events=package.load_events(),
        frames=package.load_ocr_frames(),
        annotations=package.load_annotations(),
        package_folder=package.folder,
        session_id=package.session_id,
        rule_names=rule_names,
    )


def build_flow_chart_from_video_template_data(
        events,
        frames,
        annotations,
        package_folder="",
        session_id="",
        rule_names=None,
):
    context = ConversionContext(events, frames, annotations, package_folder, rule_names)
    nodes = [
        flow_node("start", "start", "开始", 40, 180, {}),
    ]
    action_count = 0
    click_template_count = 0
    drag_template_count = 0
    drag_all_target_count = 0

    for index, event in enumerate(sorted(events or [], key=lambda item: float(item.get("time", 0) or 0)), 1):
        event_type = event.get("type")
        if event_type == "click":
            node = context.click_event_node(event, index)
            if (node.get("params") or {}).get("action") == "click_template":
                click_template_count += 1
        elif event_type == "drag":
            node = context.drag_event_node(event, index)
            if (node.get("params") or {}).get("action") in {"drag_template_to_template", "drag_relative_to_template"}:
                drag_template_count += 1
                if (node.get("params") or {}).get("drag_all_targets"):
                    drag_all_target_count += int((node.get("params") or {}).get("max_drag_count") or 0)
        else:
            continue
        node["position"] = {"x": 40 + len(nodes) * 320, "y": 180}
        nodes.append(node)
        action_count += 1

    end_node = flow_node("end", "end", "结束", 40 + len(nodes) * 320, 180, {})
    nodes.append(end_node)
    edges = [
        {
            "uid": f"edge-{nodes[index]['uid']}-to-{nodes[index + 1]['uid']}",
            "from": nodes[index]["uid"],
            "to": nodes[index + 1]["uid"],
        }
        for index in range(len(nodes) - 1)
    ]
    summary = {
        "events": len(events or []),
        "actions": action_count,
        "click_template_nodes": click_template_count,
        "drag_template_nodes": drag_template_count,
        "drag_all_target_count": drag_all_target_count,
        "fallback_nodes": action_count - click_template_count - drag_template_count,
    }
    flow_name = f"录屏流程 {session_id}".strip()
    flow_data = {
        "schemaVersion": 1,
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_FLOW_CHART,
        "uid": f"video-template-{safe_uid_part(session_id) or 'recording'}-{uuid.uuid4().hex[:8]}",
        "name": flow_name,
        "description": "由录屏模板事件自动加工生成。点击命中模板时生成点击模板节点；拖拽命中模板时生成拖拽模板节点。",
        "visibleInTaskList": False,
        "metadata": {
            "maxNodeVisits": max(30, len(nodes) * 3),
            "source": {
                "type": "video_template",
                "session_id": session_id,
            },
            "conversionSummary": summary,
        },
        "nodes": nodes,
        "edges": edges,
    }
    return VideoTemplateFlowConversionResult(flow_data, summary)


class ConversionContext:
    def __init__(self, events, frames, annotations, package_folder="", rule_names=None):
        self.events = list(events or [])
        self.frames = list(frames or [])
        self.annotations = list(annotations or [])
        self.package_folder = package_folder or ""
        labels = [
            str(box.get("label") or "").strip()
            for annotation in self.annotations
            for box in annotation.get("boxes") or []
            if str(box.get("label") or "").strip()
        ]
        self.rule_names = {str(name or "").strip() for name in (rule_names or []) if str(name or "").strip()}
        self.rule_names.update(visual_rule_template_names_from_samples(labels))
        self.frames_by_id = {
            frame.get("id"): frame
            for frame in self.frames
            if frame.get("id")
        }
        self.annotations_by_frame_id = {
            annotation.get("frame_id"): annotation
            for annotation in self.annotations
            if annotation.get("frame_id")
        }
        self.frames_by_event = {}
        for frame in self.frames:
            event_id = frame.get("source_event_id")
            stage = frame.get("source_stage")
            if event_id and stage:
                self.frames_by_event.setdefault(event_id, {}).setdefault(stage, []).append(frame)
        self.image_size_cache = {}

    def click_event_node(self, event, index):
        point = {"x": event.get("x"), "y": event.get("y")}
        hit = self.first_point_hit(event, point, ["click_before", "click_after"])
        params = {}
        name = f"点击 {index}"
        if hit:
            params = {
                "action": "click_template",
                "template": self.template_value(hit["label"]),
                "threshold": DEFAULT_TEMPLATE_THRESHOLD,
                "relative_x": round(hit["relative_x"], 3),
                "relative_y": round(hit["relative_y"], 3),
                "after_sleep": 0.2,
                "force_foreground": True,
                "foreground_wait": 0.2,
            }
            name = f"点击 {self.template_display_name(params['template'])}"
        else:
            params = {
                "action": "relative_click",
                "x": round(float(event.get("x", 0.5) or 0.5), 4),
                "y": round(float(event.get("y", 0.5) or 0.5), 4),
                "after_sleep": 0.2,
                "name": event.get("id") or f"click_{index}",
            }
        node = flow_node(f"event-{index:04d}-click", "action", name, 0, 0, params)
        node["visual"] = self.visual_metadata(event, [hit] if hit else [], "click")
        return node

    def drag_event_node(self, event, index):
        source_hit = self.first_point_hit(
            event,
            {"x": event.get("from_x"), "y": event.get("from_y")},
            ["drag_start_before", "drag_start_after", "drag_mid"],
        )
        target_hits = self.drag_target_hits(event, source_hit)
        target_hit = target_hits[0] if target_hits else None
        target_count = self.drag_target_count(target_hits, target_hit)
        duration = self.drag_duration(event, target_count)

        if source_hit and target_hit:
            params = {
                "action": "drag_template_to_template",
                "source_template": self.template_value(source_hit["label"]),
                "target_template": self.template_value(target_hit["label"]),
                "drag_all_targets": target_count > 1,
                "max_drag_count": max(1, target_count),
                "source_relative_x": round(source_hit["relative_x"], 3),
                "source_relative_y": round(source_hit["relative_y"], 3),
                "target_relative_x": round(target_hit["relative_x"], 3),
                "target_relative_y": round(target_hit["relative_y"], 3),
                "threshold": DEFAULT_TEMPLATE_THRESHOLD,
                "duration": duration,
                "settle_time": 0,
                "target_recheck_sleep": 0,
                "after_sleep": 0.2,
            }
            name = f"拖拽 {self.template_display_name(params['source_template'])} 到 {self.template_display_name(params['target_template'])}"
        elif target_hit:
            params = {
                "action": "drag_relative_to_template",
                "from_x": round(float(event.get("from_x", 0.5) or 0.5), 4),
                "from_y": round(float(event.get("from_y", 0.5) or 0.5), 4),
                "target_template": self.template_value(target_hit["label"]),
                "drag_all_targets": target_count > 1,
                "max_drag_count": max(1, target_count),
                "target_relative_x": round(target_hit["relative_x"], 3),
                "target_relative_y": round(target_hit["relative_y"], 3),
                "threshold": DEFAULT_TEMPLATE_THRESHOLD,
                "duration": duration,
                "settle_time": 0,
                "target_recheck_sleep": 0,
                "after_sleep": 0.2,
            }
            name = f"拖拽到 {self.template_display_name(params['target_template'])}"
        elif source_hit:
            params = {
                "action": "drag_template_to_relative",
                "template": self.template_value(source_hit["label"]),
                "relative_x": round(source_hit["relative_x"], 3),
                "relative_y": round(source_hit["relative_y"], 3),
                "to_x": round(float(event.get("to_x", 0.5) or 0.5), 4),
                "to_y": round(float(event.get("to_y", 0.5) or 0.5), 4),
                "duration": duration,
                "settle_time": 0,
                "after_sleep": 0.2,
            }
            name = f"拖拽 {self.template_display_name(params['template'])}"
        else:
            params = {
                "action": "drag_relative",
                "from_x": round(float(event.get("from_x", 0.5) or 0.5), 4),
                "from_y": round(float(event.get("from_y", 0.5) or 0.5), 4),
                "to_x": round(float(event.get("to_x", 0.5) or 0.5), 4),
                "to_y": round(float(event.get("to_y", 0.5) or 0.5), 4),
                "duration": duration,
                "settle_time": 0,
                "after_sleep": 0.2,
            }
            name = f"拖拽 {index}"

        node = flow_node(f"event-{index:04d}-drag", "action", name, 0, 0, params)
        node["visual"] = self.visual_metadata(event, [source_hit] + target_hits, "drag")
        return node

    def first_point_hit(self, event, point, preferred_stages):
        for frame in self.event_frames(event, preferred_stages):
            hit = self.first_hit_in_frame(frame, point)
            if hit:
                return hit
        for frame in self.event_frames(event, []):
            hit = self.first_hit_in_frame(frame, point)
            if hit:
                return hit
        return None

    def first_hit_in_frame(self, frame, point):
        width, height = self.frame_size(frame)
        if not width or not height:
            return None
        px, py = normalized_point_to_pixel(point, width, height)
        annotation = self.annotations_by_frame_id.get(frame.get("id")) or {}
        hits = []
        for box in annotation.get("boxes") or []:
            bbox = normalized_bbox(box.get("bbox"))
            label = str(box.get("label") or "").strip()
            if not label or not bbox or not point_in_bbox(px, py, bbox):
                continue
            x, y, w, h = bbox
            hits.append(self.hit_record(frame, box, px, py, order=0, relative_point=(px, py)))
        if not hits:
            return None
        return sorted(hits, key=lambda hit: hit["bbox"][2] * hit["bbox"][3])[0]

    def drag_target_hits(self, event, source_hit=None):
        hits = []
        seen = set()
        source_key = target_hit_key(source_hit) if source_hit else None
        for frame in self.event_frames(event, []):
            width, height = self.frame_size(frame)
            if not width or not height:
                continue
            path = event_path_points(event)
            pixel_path = [normalized_point_to_pixel(point, width, height) for point in path]
            annotation = self.annotations_by_frame_id.get(frame.get("id")) or {}
            for box in annotation.get("boxes") or []:
                bbox = normalized_bbox(box.get("bbox"))
                label = str(box.get("label") or "").strip()
                if not label or not bbox:
                    continue
                match = first_path_bbox_intersection(pixel_path, bbox)
                if match is None:
                    continue
                record = self.hit_record(frame, box, match[0], match[1], order=match[2], relative_point=match[:2])
                key = target_hit_key(record)
                if key == source_key or key in seen:
                    continue
                seen.add(key)
                hits.append(record)
        return sorted(hits, key=lambda hit: hit.get("order", 0))

    def drag_target_count(self, target_hits, selected_hit):
        if not selected_hit:
            return 0
        selected_key = template_value_key(self.template_value(selected_hit["label"]))
        return sum(
            1
            for hit in target_hits
            if template_value_key(self.template_value(hit["label"])) == selected_key
        )

    def drag_duration(self, event, target_count=1):
        raw = float(event.get("duration", 0.5) or 0.5)
        if target_count and target_count > 1:
            raw = raw / target_count
        return round(max(0.2, min(1.0, raw)), 3)

    def event_frames(self, event, stages):
        event_id = event.get("id")
        by_stage = self.frames_by_event.get(event_id) or {}
        if stages:
            result = []
            for stage in stages:
                result.extend(by_stage.get(stage) or [])
            return result
        result = []
        for stage in sorted(by_stage):
            result.extend(by_stage.get(stage) or [])
        return result

    def frame_size(self, frame):
        frame_id = frame.get("id")
        if frame_id in self.image_size_cache:
            return self.image_size_cache[frame_id]
        width = int(frame.get("width") or 0)
        height = int(frame.get("height") or 0)
        if not width or not height:
            image_file = frame.get("image_file")
            path = os.path.join(self.package_folder, image_file) if image_file and self.package_folder else ""
            image = cv_imread(path) if path and os.path.exists(path) else None
            if image is not None:
                height, width = image.shape[:2]
        self.image_size_cache[frame_id] = (width, height)
        return width, height

    def template_value(self, label):
        label = str(label or "").strip()
        if not label:
            return ""
        if label in self.rule_names:
            return template_param_value(template_ref(label, TEMPLATE_REF_TYPE_RULE))
        rule_name = visual_rule_name_for_template(label)
        if rule_name and rule_name in self.rule_names:
            return template_param_value(template_ref(rule_name, TEMPLATE_REF_TYPE_RULE))
        return label

    def template_display_name(self, value):
        name = template_ref_name(value)
        return name or str(value or "")

    def hit_record(self, frame, box, px, py, order=0, relative_point=None):
        bbox = normalized_bbox(box.get("bbox")) or [0, 0, 1, 1]
        x, y, width, height = bbox
        rel_x, rel_y = relative_point if relative_point else (px, py)
        return {
            "frame_id": frame.get("id"),
            "label": str(box.get("label") or "").strip(),
            "bbox": bbox,
            "relative_x": clamp01((rel_x - x) / max(1, width)),
            "relative_y": clamp01((rel_y - y) / max(1, height)),
            "order": order,
        }

    def visual_metadata(self, event, hits, operation):
        hits = [hit for hit in hits if hit]
        templates = []
        for hit in hits:
            name = self.template_display_name(self.template_value(hit["label"]))
            if name and name not in templates:
                templates.append(name)
        return {
            "source": "video_template",
            "operation": operation,
            "sourceEventId": event.get("id"),
            "sourceTime": event.get("time"),
            "templates": templates,
            "hits": [
                {
                    "frame_id": hit.get("frame_id"),
                    "label": hit.get("label"),
                    "bbox": hit.get("bbox"),
                }
                for hit in hits
            ],
        }


def flow_node(uid, node_type, name, x, y, params):
    return {
        "uid": uid,
        "type": node_type,
        "name": name,
        "position": {"x": x, "y": y},
        "params": params,
    }


def event_path_points(event):
    path = [
        {"x": point.get("x"), "y": point.get("y")}
        for point in event.get("path") or []
        if point.get("x") is not None and point.get("y") is not None
    ]
    if path:
        return path
    return [
        {"x": event.get("from_x"), "y": event.get("from_y")},
        {"x": event.get("to_x"), "y": event.get("to_y")},
    ]


def normalized_point_to_pixel(point, width, height):
    x = float((point or {}).get("x", 0) or 0)
    y = float((point or {}).get("y", 0) or 0)
    if 0 <= x <= 1:
        x *= width
    if 0 <= y <= 1:
        y *= height
    return x, y


def normalized_bbox(bbox):
    if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
        return None
    try:
        x, y, width, height = [float(value) for value in bbox[:4]]
    except (TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    return [x, y, width, height]


def point_in_bbox(px, py, bbox):
    x, y, width, height = bbox
    return x <= px <= x + width and y <= py <= y + height


def first_path_bbox_intersection(pixel_path, bbox):
    if not pixel_path:
        return None
    for index, point in enumerate(pixel_path):
        if point_in_bbox(point[0], point[1], bbox):
            return point[0], point[1], index
    for index in range(len(pixel_path) - 1):
        intersection = segment_bbox_intersection(pixel_path[index], pixel_path[index + 1], bbox)
        if intersection is not None:
            return intersection[0], intersection[1], index
    return None


def segment_bbox_intersection(start, end, bbox):
    x, y, width, height = bbox
    corners = [
        (x, y),
        (x + width, y),
        (x + width, y + height),
        (x, y + height),
    ]
    edges = list(zip(corners, corners[1:] + corners[:1]))
    for edge_start, edge_end in edges:
        point = segment_intersection(start, end, edge_start, edge_end)
        if point is not None:
            return point
    return None


def segment_intersection(a, b, c, d):
    ax, ay = a
    bx, by = b
    cx, cy = c
    dx, dy = d
    denom = (ax - bx) * (cy - dy) - (ay - by) * (cx - dx)
    if abs(denom) < 1e-9:
        return None
    t = ((ax - cx) * (cy - dy) - (ay - cy) * (cx - dx)) / denom
    u = -((ax - bx) * (ay - cy) - (ay - by) * (ax - cx)) / denom
    if 0 <= t <= 1 and 0 <= u <= 1:
        return ax + t * (bx - ax), ay + t * (by - ay)
    return None


def hit_key(hit):
    if not hit:
        return None
    bbox = hit.get("bbox") or []
    rounded_bbox = tuple(round(float(value), 3) for value in bbox[:4])
    return hit.get("frame_id"), hit.get("label"), rounded_bbox


def target_hit_key(hit):
    if not hit:
        return None
    bbox = hit.get("bbox") or []
    rounded_bbox = tuple(round(float(value), 3) for value in bbox[:4])
    return hit.get("label"), rounded_bbox


def template_value_key(value):
    if isinstance(value, dict):
        return value.get("type"), value.get("name")
    return "template", str(value or "")


def safe_uid_part(text):
    return "".join(char if char.isalnum() or char in "-_" else "-" for char in str(text or "")).strip("-_")


def clamp01(value):
    return max(0.0, min(1.0, float(value or 0)))
