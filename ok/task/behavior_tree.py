import copy
import importlib
import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

import cv2
from qfluentwidgets import FluentIcon

from ok.feature.Box import Box, deduplicate_boxes, find_highest_confidence_box
from ok.feature.TemplateRef import TEMPLATE_REF_TYPE_RULE, template_ref_name, template_ref_type
from ok.gui.Communicate import communicate
from ok.task.task import BaseTask
from ok.task.ocr_errors import OCRUnavailableError
from ok.task.visual_flow_loader import VisualFlowJsonLoader
from ok.task.visual_flow_types import FLOW_TYPE_BEHAVIOR_TREE, FLOW_TYPE_FLOW_CHART, VISUAL_FLOW_TYPE_KEY
from ok.task.visual_flow_runtime import (
    VisualFlowExecutionFrame,
    VisualFlowExecutionStack,
    build_visual_flow_status_event,
)
from ok.util.file import sanitize_filename
from ok.util.logger import Logger

logger = Logger.get_logger(__name__)


VISIBLE_IN_TASK_LIST_KEY = "visibleInTaskList"


class BehaviorTreeStatus:
    IDLE = "idle"
    RUNNING = "running"
    SUCCESS = "success"
    FAILURE = "failure"
    ERROR = "error"
    SKIPPED = "skipped"


class BehaviorTreeValidationError(ValueError):
    pass


def behavior_tree_visible_in_task_list(tree_data: dict) -> bool:
    return bool(tree_data.get("enabled", True)) and bool(tree_data.get(VISIBLE_IN_TASK_LIST_KEY, True))


def iter_subtree_nodes(tree_data: dict):
    def visit(node: dict):
        if not isinstance(node, dict):
            return
        if node.get("type") == "subtree":
            yield node
        for child in node.get("children") or []:
            yield from visit(child)

    root = tree_data.get("root") if isinstance(tree_data, dict) else None
    if isinstance(root, dict):
        yield from visit(root)


@dataclass(frozen=True)
class BehaviorTreeParamSpec:
    name: str
    value_type: str = "string"
    label: str | None = None
    default: object = None
    required: bool = False
    choices: tuple | list | Callable[[], list] | None = None
    help: str = ""


@dataclass(frozen=True)
class BehaviorTreeCallableSpec:
    name: str
    params: tuple[BehaviorTreeParamSpec, ...] = ()
    description: str = ""


@dataclass(frozen=True)
class BehaviorTreeNodeTypeSpec:
    node_type: str
    category: str
    label: str
    params: tuple[BehaviorTreeParamSpec, ...] = ()


class BehaviorTreeNodeType:
    node_type = ""
    category = ""
    label = ""
    params: tuple[BehaviorTreeParamSpec, ...] = ()

    @classmethod
    def spec(cls) -> BehaviorTreeNodeTypeSpec:
        return BehaviorTreeNodeTypeSpec(cls.node_type, cls.category, cls.label, tuple(cls.params))


class SequenceNodeType(BehaviorTreeNodeType):
    node_type = "sequence"
    category = "Composite Node"
    label = "Sequence"


class SelectorNodeType(BehaviorTreeNodeType):
    node_type = "selector"
    category = "Composite Node"
    label = "Selector"


class ConditionNodeType(BehaviorTreeNodeType):
    node_type = "condition"
    category = "Condition Node"
    label = "Condition"


class ActionNodeType(BehaviorTreeNodeType):
    node_type = "action"
    category = "Action Node"
    label = "Action"


class WaitNodeType(BehaviorTreeNodeType):
    node_type = "wait"
    category = "Action Node"
    label = "Wait"


class ScreenshotNodeType(BehaviorTreeNodeType):
    node_type = "screenshot"
    category = "Action Node"
    label = "Screenshot"


class SubtreeNodeType(BehaviorTreeNodeType):
    node_type = "subtree"
    category = "Action Node"
    label = "Subtree"
    params = (
        BehaviorTreeParamSpec("tree_path", FLOW_TYPE_BEHAVIOR_TREE, "Behavior Tree", "", True),
    )


class RunBehaviorTreeNodeType(BehaviorTreeNodeType):
    node_type = "run_behavior_tree"
    category = "Action Node"
    label = "Run Behavior Tree"
    params = (
        BehaviorTreeParamSpec("tree_path", FLOW_TYPE_BEHAVIOR_TREE, "Behavior Tree", "", True),
    )


class RunFlowChartNodeType(BehaviorTreeNodeType):
    node_type = "run_flow_chart"
    category = "Action Node"
    label = "Run Flow Chart"
    params = (
        BehaviorTreeParamSpec("flow_path", FLOW_TYPE_FLOW_CHART, "Flow Chart", "", True),
    )


class SubflowNodeType(BehaviorTreeNodeType):
    node_type = "subflow"
    category = "Action Node"
    label = "Subflow"
    params = (
        BehaviorTreeParamSpec("flow_path", FLOW_TYPE_FLOW_CHART, "Flow Chart", "", True),
    )


class RepeatUntilNodeType(BehaviorTreeNodeType):
    node_type = "repeat_until"
    category = "Decorator Node"
    label = "Repeat Until"
    params = (
        BehaviorTreeParamSpec("until", "choice", "Until", BehaviorTreeStatus.SUCCESS, choices=[
            BehaviorTreeStatus.SUCCESS,
            BehaviorTreeStatus.FAILURE,
            BehaviorTreeStatus.ERROR,
        ]),
        BehaviorTreeParamSpec("max_times", "int", "Max Times", 3),
        BehaviorTreeParamSpec("timeout_seconds", "float", "Timeout Seconds", 0),
        BehaviorTreeParamSpec("interval", "float", "Interval", 1),
        BehaviorTreeParamSpec("min_successes", "int", "Min Successes", 0),
    )


class RetryNodeType(BehaviorTreeNodeType):
    node_type = "retry"
    category = "Decorator Node"
    label = "Retry"
    params = (
        BehaviorTreeParamSpec("times", "int", "Times", 3),
        BehaviorTreeParamSpec("interval", "float", "Interval", 1),
    )


class TimeoutNodeType(BehaviorTreeNodeType):
    node_type = "timeout"
    category = "Decorator Node"
    label = "Timeout"
    params = (
        BehaviorTreeParamSpec("seconds", "float", "Seconds", 10),
        BehaviorTreeParamSpec("interval", "float", "Interval", 0.5),
    )


def _node_type_classes():
    def visit(cls):
        found = []
        for subclass in cls.__subclasses__():
            found.append(subclass)
            found.extend(visit(subclass))
        return found

    return visit(BehaviorTreeNodeType)


def behavior_tree_node_type_specs() -> list[BehaviorTreeNodeTypeSpec]:
    category_order = {
        "Composite Node": 0,
        "Condition Node": 1,
        "Action Node": 2,
        "Decorator Node": 3,
    }
    specs = [cls.spec() for cls in _node_type_classes() if cls.node_type]
    return sorted(specs, key=lambda spec: (category_order.get(spec.category, 99), spec.category, spec.label))


def behavior_tree_supported_node_types() -> set[str]:
    return {spec.node_type for spec in behavior_tree_node_type_specs()}


def behavior_tree_node_type_spec(node_type: str) -> BehaviorTreeNodeTypeSpec | None:
    return next((spec for spec in behavior_tree_node_type_specs() if spec.node_type == node_type), None)


@dataclass
class BehaviorTreeContext:
    task: BaseTask
    tree: dict
    blackboard: dict = field(default_factory=dict)
    statuses: dict = field(default_factory=dict)
    tree_path: str | None = None
    execution_stack: VisualFlowExecutionStack | None = None
    current_uid: str | None = None
    last_screenshot_name: str | None = None

    def set_status(self, node: dict, status: str, message: str = "", result=None):
        uid = node.get("uid") or node.get("name") or "<unknown>"
        self.current_uid = uid
        self.statuses[uid] = status
        self.task.info_set("Current Node", node.get("name") or uid)
        self.task.info_set("Node Status", status)
        if message:
            self.task.info_set("Node Message", message)
        self.task.info_set("Behavior Tree Status", dict(self.statuses))
        communicate.behavior_tree_node_status.emit(
            self.task,
            build_visual_flow_status_event(
                self.tree,
                self.tree_path,
                node,
                status,
                self.statuses,
                message,
                result,
                self.execution_stack,
            ),
        )


class BehaviorTreeRegistry:
    def __init__(self):
        self.conditions: dict[str, Callable[[BehaviorTreeContext, dict], bool]] = {}
        self.actions: dict[str, Callable[[BehaviorTreeContext, dict], bool | None]] = {}
        self.condition_specs: dict[str, BehaviorTreeCallableSpec] = {}
        self.action_specs: dict[str, BehaviorTreeCallableSpec] = {}

    def register_condition(
            self,
            name: str,
            func: Callable[[BehaviorTreeContext, dict], bool],
            replace=False,
            params: list[BehaviorTreeParamSpec] | tuple[BehaviorTreeParamSpec, ...] | None = None,
            description: str = "",
    ):
        if not replace and name in self.conditions:
            raise BehaviorTreeValidationError(f"Behavior tree condition already registered: {name}")
        self.conditions[name] = func
        self.condition_specs[name] = BehaviorTreeCallableSpec(name, tuple(params or ()), description)

    def register_action(
            self,
            name: str,
            func: Callable[[BehaviorTreeContext, dict], bool | None],
            replace=False,
            params: list[BehaviorTreeParamSpec] | tuple[BehaviorTreeParamSpec, ...] | None = None,
            description: str = "",
    ):
        if not replace and name in self.actions:
            raise BehaviorTreeValidationError(f"Behavior tree action already registered: {name}")
        self.actions[name] = func
        self.action_specs[name] = BehaviorTreeCallableSpec(name, tuple(params or ()), description)

    def condition(self, name: str):
        if name not in self.conditions:
            raise BehaviorTreeValidationError(f"Unknown behavior tree condition: {name}")
        return self.conditions[name]

    def action(self, name: str):
        if name not in self.actions:
            raise BehaviorTreeValidationError(f"Unknown behavior tree action: {name}")
        return self.actions[name]

    def condition_spec(self, name: str) -> BehaviorTreeCallableSpec:
        return self.condition_specs.get(name, BehaviorTreeCallableSpec(name))

    def action_spec(self, name: str) -> BehaviorTreeCallableSpec:
        return self.action_specs.get(name, BehaviorTreeCallableSpec(name))

    def condition_names(self) -> list[str]:
        return sorted(self.conditions.keys())

    def action_names(self) -> list[str]:
        return sorted(self.actions.keys())


TEMPLATE_PARAMS = (
    BehaviorTreeParamSpec("template", "template", "Template", "", True),
    BehaviorTreeParamSpec("threshold", "float", "Threshold", 0),
    BehaviorTreeParamSpec("box", "json", "Box", None),
    BehaviorTreeParamSpec("horizontal_variance", "float", "Horizontal Variance", 0),
    BehaviorTreeParamSpec("vertical_variance", "float", "Vertical Variance", 0),
    BehaviorTreeParamSpec("use_gray_scale", "bool", "Use Gray Scale", False),
)

SCREEN_PARAMS = (
    BehaviorTreeParamSpec("screen", "screen", "Screen", "", True),
    BehaviorTreeParamSpec("threshold", "float", "Threshold", 0),
    BehaviorTreeParamSpec("allow_unknown", "bool", "Allow Unknown", False),
)


def behavior_tree_node_param_specs(node: dict, registry: BehaviorTreeRegistry | None = None) -> list[BehaviorTreeParamSpec]:
    registry = registry or default_behavior_tree_registry
    node_type = node.get("type")
    params = node.get("params") or {}
    if node_type == "condition":
        condition_name = params.get("condition") or params.get("name")
        specs = [
            BehaviorTreeParamSpec("condition", "choice", "Condition", condition_name, True, registry.condition_names),
        ]
        if condition_name:
            specs.extend(registry.condition_spec(condition_name).params)
        return specs
    if node_type == "action":
        action_name = params.get("action") or params.get("name")
        specs = [
            BehaviorTreeParamSpec("action", "choice", "Action", action_name, True, registry.action_names),
        ]
        if action_name:
            specs.extend(registry.action_spec(action_name).params)
        return specs
    if node_type == "wait":
        return list(registry.action_spec("wait").params)
    if node_type == "screenshot":
        return list(registry.action_spec("screenshot").params)
    spec = behavior_tree_node_type_spec(node_type)
    return list(spec.params if spec else ())


def _template_value(params: dict):
    return params.get("template") or params.get("feature") or params.get("name")


def _template_name(params: dict):
    return template_ref_name(_template_value(params))


def _template_type(params: dict):
    explicit_type = params.get("template_type") or params.get("feature_type")
    if explicit_type:
        return str(explicit_type).strip()
    return template_ref_type(_template_value(params))


def _template_params(params: dict, template):
    scoped = dict(params)
    scoped["template"] = template
    return scoped


def _first_param(params: dict, keys: tuple[str, ...]):
    for key in keys:
        value = params.get(key)
        if value not in (None, ""):
            return value
    return None


def _find_template(context: BehaviorTreeContext, params: dict):
    if context.task.executor.feature_set is None:
        raise BehaviorTreeValidationError("template node requires template_matching FeatureSet")
    template = _template_name(params)
    if not template:
        raise BehaviorTreeValidationError("template_visible/click_template requires params.template")
    box = params.get("box")
    threshold = float(params.get("threshold", 0) or 0)
    horizontal_variance = float(params.get("horizontal_variance", 0) or 0)
    vertical_variance = float(params.get("vertical_variance", 0) or 0)
    use_gray_scale = bool(params.get("use_gray_scale", False))
    if _template_type(params) == TEMPLATE_REF_TYPE_RULE:
        found = _find_visual_rule_template(
            context,
            template,
            horizontal_variance=horizontal_variance,
            vertical_variance=vertical_variance,
            threshold=threshold,
            use_gray_scale=use_gray_scale,
            box=box,
        )
    else:
        found = context.task.find_one(
            template,
            horizontal_variance=horizontal_variance,
            vertical_variance=vertical_variance,
            threshold=threshold,
            use_gray_scale=use_gray_scale,
            box=box,
        )
    context.blackboard["last_template"] = template
    context.blackboard["last_box"] = found
    return found


def _find_visual_rule_template(context: BehaviorTreeContext, template: str, **kwargs):
    feature_set = context.task.executor.feature_set
    frame = getattr(context.task.executor, "frame", None)
    if frame is None:
        frame = getattr(context.task, "frame", None)
    features = _visual_rule_match_features(feature_set, frame, template)
    if not features:
        return None
    boxes = []
    for match_feature in features:
        match_template = getattr(match_feature, "mat", None)
        if match_template is None:
            continue

        def mask_function(_template, current_feature=match_feature):
            return getattr(current_feature, "mask", None)

        matched = context.task.find_feature(
            feature_name=template,
            template=match_template,
            mask_function=mask_function,
            **kwargs,
        )
        for box in matched or []:
            setattr(box, "matched_feature", match_feature)
            box.name = template
        boxes.extend(matched or [])
    boxes = sorted(boxes, key=lambda box: float(getattr(box, "confidence", 0) or 0), reverse=True)
    boxes = deduplicate_boxes(boxes)
    return find_highest_confidence_box(boxes) if boxes else None


def _visual_rule_match_features(feature_set, frame, template):
    check_size = getattr(feature_set, "check_size", None)
    if frame is not None and callable(check_size):
        check_size(frame)
    visual_rules = getattr(feature_set, "visual_rule_dict", None)
    if not isinstance(visual_rules, dict) or template not in visual_rules:
        ensure_feature = getattr(feature_set, "ensure_feature", None)
        if callable(ensure_feature):
            ensure_feature(template)
            visual_rules = getattr(feature_set, "visual_rule_dict", None)
    if not isinstance(visual_rules, dict) or template not in visual_rules:
        process_data = getattr(feature_set, "process_data", None)
        if callable(process_data):
            process_data()
            visual_rules = getattr(feature_set, "visual_rule_dict", None)
    if not isinstance(visual_rules, dict) or template not in visual_rules:
        return []
    rule = visual_rules[template]
    features = []
    rule_feature = getattr(rule, "feature", None)
    if rule_feature is not None:
        features.append(rule_feature)
    feature_dict = getattr(feature_set, "feature_dict", {}) or {}
    for sample_name in getattr(rule, "sample_names", []) or []:
        sample_feature = feature_dict.get(sample_name)
        if sample_feature is not None and sample_feature not in features:
            features.append(sample_feature)
    return features


def _resolve_ocr_box(context: BehaviorTreeContext, params: dict):
    explicit_box = params.get("box")
    if explicit_box not in (None, ""):
        return explicit_box, True

    template = _first_param(
        params,
        (
            "box_template",
            "scope_template",
            "region_template",
            "ocr_template",
            "template",
        ),
    )
    if not template:
        return None, True

    search_params = dict(params)
    search_params["template"] = template
    search_params["box"] = params.get("template_search_box")
    if params.get("template_threshold") not in (None, ""):
        search_params["threshold"] = params.get("template_threshold")
    box = _find_template(context, search_params)
    if box is None:
        context.blackboard["last_ocr_box_template"] = template
        context.blackboard["last_ocr_box"] = None
        context.task.info_set("OCR Box Template", f"not found: {template}")
        return None, False

    resolved_box = _expand_box(box, int(params.get("box_padding", params.get("ocr_box_padding", 0)) or 0))
    context.blackboard["last_ocr_box_template"] = template
    context.blackboard["last_ocr_box"] = resolved_box
    context.task.info_set("OCR Box Template", template)
    return resolved_box, True


def _expand_box(box, padding: int):
    if padding <= 0:
        return box
    return Box(
        max(0, box.x - padding),
        max(0, box.y - padding),
        box.width + padding * 2,
        box.height + padding * 2,
        getattr(box, "confidence", 1.0),
        getattr(box, "name", None),
    )


def _template_visible(context: BehaviorTreeContext, template: str, params: dict) -> bool:
    return _find_template(context, _template_params(params, template)) is not None


def _screen_definition(context: BehaviorTreeContext, screen_name: str):
    screens = context.tree.get("screens") or {}
    if screen_name not in screens:
        raise BehaviorTreeValidationError(f"Unknown behavior tree screen: {screen_name}")
    definition = screens[screen_name]
    if isinstance(definition, list):
        return {"all": definition}
    if not isinstance(definition, dict):
        raise BehaviorTreeValidationError(f"Screen definition must be object or list: {screen_name}")
    return definition


def _screen_matches(context: BehaviorTreeContext, screen_name: str, params: dict) -> bool:
    definition = _screen_definition(context, screen_name)
    all_templates = definition.get("all") or definition.get("templates") or []
    any_templates = definition.get("any") or []
    none_templates = definition.get("none") or []
    if isinstance(all_templates, str):
        all_templates = [all_templates]
    if isinstance(any_templates, str):
        any_templates = [any_templates]
    if isinstance(none_templates, str):
        none_templates = [none_templates]

    for template in all_templates:
        if not _template_visible(context, template, params):
            return False
    if any_templates and not any(_template_visible(context, template, params) for template in any_templates):
        return False
    if none_templates and any(_template_visible(context, template, params) for template in none_templates):
        return False
    return bool(all_templates or any_templates)


def _condition_template_visible(context: BehaviorTreeContext, params: dict) -> bool:
    return _find_template(context, params) is not None


def _condition_templates_visible(context: BehaviorTreeContext, params: dict) -> bool:
    templates = params.get("templates") or []
    if isinstance(templates, str):
        templates = [templates]
    templates = [template for template in templates if template]
    if not templates:
        raise BehaviorTreeValidationError("templates_visible requires params.templates")
    return all(_template_visible(context, template, params) for template in templates)


def _condition_screen_matches(context: BehaviorTreeContext, params: dict) -> bool:
    screen = params.get("screen") or params.get("name")
    if not screen:
        raise BehaviorTreeValidationError("screen_matches requires params.screen")
    matched = _screen_matches(context, screen, params)
    if matched:
        context.blackboard["current_screen"] = screen
        context.task.info_set("Current Screen", screen)
    return matched


def _condition_current_screen_is(context: BehaviorTreeContext, params: dict) -> bool:
    screen = params.get("screen") or params.get("name")
    if not screen:
        raise BehaviorTreeValidationError("current_screen_is requires params.screen")
    if params.get("detect", True):
        return _condition_screen_matches(context, params)
    return context.blackboard.get("current_screen") == screen


def _condition_level_reached(context: BehaviorTreeContext, params: dict) -> bool:
    current_level = _numeric_context_value(
        context,
        params,
        "current_level",
        ("current_level", "level", "Current Level", "Level"),
    )
    target_level = _numeric_context_value(
        context,
        params,
        "target_level",
        ("target_level", "Target Level"),
    )
    if current_level is None:
        raise BehaviorTreeValidationError("level_reached requires current_level from params, blackboard, task info, or task attribute")
    if target_level is None:
        raise BehaviorTreeValidationError("level_reached requires target_level from params, blackboard, task info, or task attribute")
    context.blackboard["current_level"] = current_level
    context.blackboard["target_level"] = target_level
    context.task.info_set("Current Level", current_level)
    context.task.info_set("Target Level", target_level)
    return current_level >= target_level


def _condition_ocr_visible(context: BehaviorTreeContext, params: dict) -> bool:
    match = params.get("match") or params.get("text") or params.get("regex")
    if not match:
        raise BehaviorTreeValidationError("ocr_visible requires params.match")
    if params.get("regex") and isinstance(match, str):
        match = re.compile(match)
    box, box_ready = _resolve_ocr_box(context, params)
    if not box_ready:
        return False
    try:
        result = context.task.ocr(
            x=float(params.get("x", 0)),
            y=float(params.get("y", 0)),
            to_x=float(params.get("to_x", 1)),
            to_y=float(params.get("to_y", 1)),
            width=int(params.get("width", 0) or 0),
            height=int(params.get("height", 0) or 0),
            box=box,
            name=params.get("name"),
            match=match,
            threshold=float(params.get("threshold", 0) or 0),
            target_height=int(params.get("target_height", 0) or 0),
            log=bool(params.get("log", False)),
            screenshot=bool(params.get("screenshot", False)),
            lib=params.get("lib", "default"),
        )
    except OCRUnavailableError as exc:
        _handle_ocr_unavailable(context, exc)
        return False
    context.blackboard["last_ocr_match"] = result
    return bool(result)


def _handle_ocr_unavailable(context: BehaviorTreeContext, exc: OCRUnavailableError):
    message = str(exc)
    context.blackboard["ocr_unavailable"] = message
    info_set = getattr(context.task, "info_set", None)
    if callable(info_set):
        info_set("OCR Error", message)


def _numeric_context_value(context: BehaviorTreeContext, params: dict, param_name: str, fallback_keys: tuple[str, ...]):
    direct_value = params.get(param_name)
    if direct_value not in (None, ""):
        return _parse_level_number(direct_value)

    key_value = params.get(f"{param_name}_key")
    keys = []
    if key_value:
        keys.extend(key_value if isinstance(key_value, list) else [key_value])
    keys.extend(fallback_keys)

    for key in keys:
        for source in (context.blackboard, getattr(context.task, "info", {})):
            if isinstance(source, dict) and key in source:
                parsed = _parse_level_number(source.get(key))
                if parsed is not None:
                    return parsed
        if hasattr(context.task, key):
            parsed = _parse_level_number(getattr(context.task, key))
            if parsed is not None:
                return parsed

    metadata = context.tree.get("metadata") or {}
    for key in keys:
        if isinstance(metadata, dict) and key in metadata:
            parsed = _parse_level_number(metadata.get(key))
            if parsed is not None:
                return parsed
    return None


def _parse_level_number(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value)
    match = re.search(r"\d+", text)
    return int(match.group(0)) if match else None


def _param_bool(value, default=False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("1", "true", "yes", "y", "on"):
            return True
        if text in ("0", "false", "no", "n", "off", ""):
            return False
    return bool(value)


def _force_foreground_for_action(context: BehaviorTreeContext, params: dict) -> None:
    if not _param_bool(params.get("force_foreground"), False):
        return
    try:
        context.task.ensure_in_front()
    except AttributeError:
        context.task.info_set("Force Foreground", "unavailable")
        return
    context.task.info_set("Force Foreground", "ok")
    wait = float(params.get("foreground_wait", 0.2) or 0)
    if wait > 0:
        context.task.sleep(wait)


def _action_click_template(context: BehaviorTreeContext, params: dict) -> bool:
    box = _find_template(context, params)
    if box is None:
        return False
    _force_foreground_for_action(context, params)
    relative_x = float(params.get("relative_x", 0.5))
    relative_y = float(params.get("relative_y", 0.5))
    after_sleep = float(params.get("after_sleep", 0))
    context.task.click_box(box, relative_x=relative_x, relative_y=relative_y, after_sleep=after_sleep)
    return True


def _action_click_template_until_gone(context: BehaviorTreeContext, params: dict) -> bool:
    if not _action_click_template(context, params):
        return False
    wait_params = dict(params)
    wait_params["time_out"] = params.get("gone_time_out", params.get("gone_timeout", params.get("time_out", 3)))
    wait_params["settle_time"] = params.get("gone_settle_time", params.get("settle_time", 0.2))
    wait_params["raise_if_still_visible"] = params.get("raise_if_still_visible", True)
    return _action_wait_template_gone(context, wait_params)


def _action_wait_template_gone(context: BehaviorTreeContext, params: dict) -> bool:
    template = _template_name(params)
    if not template:
        raise BehaviorTreeValidationError("wait_template_gone requires params.template")
    time_out = float(params.get("time_out", params.get("timeout", 10)) or 10)
    settle_time = float(params.get("settle_time", -1))

    def template_gone():
        return _find_template(context, params) is None

    result = context.task.wait_until(
        template_gone,
        time_out=time_out,
        settle_time=settle_time,
        raise_if_not_found=False,
    )
    gone = bool(result)
    context.task.info_set("Wait Template Gone", template)
    context.task.info_set("Wait Template Gone Result", "gone" if gone else "still_visible")
    if not gone and bool(params.get("raise_if_still_visible", params.get("raise_if_timeout", False))):
        raise BehaviorTreeValidationError(f"Template still visible after {time_out:g}s: {template}")
    return gone


def _action_relative_click(context: BehaviorTreeContext, params: dict) -> bool:
    x = float(params.get("x", 0.5))
    y = float(params.get("y", 0.5))
    after_sleep = float(params.get("after_sleep", 0))
    context.task.click_relative(x, y, after_sleep=after_sleep, name=params.get("name"))
    return True


def _action_click_ocr(context: BehaviorTreeContext, params: dict) -> bool:
    match = params.get("match") or params.get("text") or params.get("regex")
    if not match:
        raise BehaviorTreeValidationError("click_ocr requires params.match")
    if params.get("regex") and isinstance(match, str):
        match = re.compile(match)
    box, box_ready = _resolve_ocr_box(context, params)
    if not box_ready:
        return False
    try:
        result = context.task.wait_click_ocr(
            x=float(params.get("x", 0)),
            y=float(params.get("y", 0)),
            to_x=float(params.get("to_x", 1)),
            to_y=float(params.get("to_y", 1)),
            width=int(params.get("width", 0) or 0),
            height=int(params.get("height", 0) or 0),
            box=box,
            name=params.get("name"),
            match=match,
            threshold=float(params.get("threshold", 0) or 0),
            target_height=int(params.get("target_height", 0) or 0),
            time_out=float(params.get("time_out", params.get("timeout", 0)) or 0),
            raise_if_not_found=bool(params.get("raise_if_not_found", False)),
            recheck_time=float(params.get("recheck_time", 0) or 0),
            after_sleep=float(params.get("after_sleep", 0) or 0),
            log=bool(params.get("log", False)),
            screenshot=bool(params.get("screenshot", False)),
            settle_time=float(params.get("settle_time", -1)),
            lib=params.get("lib", "default"),
        )
    except OCRUnavailableError as exc:
        _handle_ocr_unavailable(context, exc)
        return False
    return result is not None and result is not False


def _action_click_level_up_confirm(context: BehaviorTreeContext, params: dict) -> bool:
    target_level = _numeric_context_value(
        context,
        params,
        "target_level",
        ("target_level", "Target Level"),
    )
    if target_level is None:
        pattern = r"确定\s*升至\s*\d+\s*级"
    else:
        pattern = rf"确定\s*升至\s*{target_level}\s*级"
    ocr_params = dict(params)
    ocr_params["match"] = pattern
    ocr_params["regex"] = True
    return _action_click_ocr(context, ocr_params)


def _action_drag_relative(context: BehaviorTreeContext, params: dict) -> bool:
    from_x = float(params.get("from_x", params.get("x1", 0.5)))
    from_y = float(params.get("from_y", params.get("y1", 0.5)))
    to_x = float(params.get("to_x", params.get("x2", 0.5)))
    to_y = float(params.get("to_y", params.get("y2", 0.5)))
    duration = float(params.get("duration", 0.5))
    settle_time = float(params.get("settle_time", 0))
    after_sleep = float(params.get("after_sleep", 0.1))
    context.task.swipe_relative(from_x, from_y, to_x, to_y, duration=duration, settle_time=settle_time)
    if after_sleep > 0:
        context.task.sleep(after_sleep)
    return True


def _action_drag_template_to_relative(context: BehaviorTreeContext, params: dict) -> bool:
    box = _find_template(context, params)
    if box is None:
        return False
    relative_x = float(params.get("relative_x", 0.5))
    relative_y = float(params.get("relative_y", 0.5))
    to_x = float(params.get("to_x", params.get("target_x", 0.5)))
    to_y = float(params.get("to_y", params.get("target_y", 0.5)))
    duration = float(params.get("duration", 0.5))
    settle_time = float(params.get("settle_time", 0))
    after_sleep = float(params.get("after_sleep", 0.1))
    from_x, from_y = box.relative_with_variance(relative_x, relative_y)
    context.task.swipe(
        from_x,
        from_y,
        int(context.task.width * to_x),
        int(context.task.height * to_y),
        duration=duration,
        after_sleep=after_sleep,
        settle_time=settle_time,
    )
    return True


def _action_drag_template_to_template(context: BehaviorTreeContext, params: dict) -> bool:
    source_template = params.get("source_template") or params.get("from_template") or params.get("template")
    target_template = params.get("target_template") or params.get("to_template")
    if not source_template or not target_template:
        raise BehaviorTreeValidationError("drag_template_to_template requires source_template and target_template")
    if bool(params.get("drag_all_targets", params.get("all_targets", False))):
        return _action_drag_template_to_all_targets(context, params, source_template, target_template)
    source_box = _find_template(context, _template_params(params, source_template))
    if source_box is None:
        return False
    target_box = _find_template(context, _template_params(params, target_template))
    if target_box is None:
        return False
    _drag_between_boxes(context, params, source_box, target_box)
    return True


def _action_drag_relative_to_template(context: BehaviorTreeContext, params: dict) -> bool:
    target_template = params.get("target_template") or params.get("to_template") or params.get("template")
    if not target_template:
        raise BehaviorTreeValidationError("drag_relative_to_template requires target_template")
    if bool(params.get("drag_all_targets", params.get("all_targets", False))):
        return _action_drag_relative_to_all_targets(context, params, target_template)
    target_box = _find_template(context, _template_params(params, target_template))
    if target_box is None:
        return False
    _drag_relative_to_box(context, params, target_box)
    return True


def _action_drag_template_to_all_targets(
        context: BehaviorTreeContext,
        params: dict,
        source_template: str,
        target_template: str,
) -> bool:
    max_drag_count = int(params.get("max_drag_count", params.get("repeat", 20)) or 20)
    target_recheck_sleep = float(params.get("target_recheck_sleep", 0) or 0)
    dragged_count = 0
    while max_drag_count <= 0 or dragged_count < max_drag_count:
        source_box = _find_template(context, _template_params(params, source_template))
        if source_box is None:
            return dragged_count > 0
        target_box = _find_template(context, _template_params(params, target_template))
        if target_box is None:
            break
        _drag_between_boxes(context, params, source_box, target_box)
        dragged_count += 1
        if target_recheck_sleep > 0:
            context.task.sleep(target_recheck_sleep)
    context.blackboard["last_drag_count"] = dragged_count
    return dragged_count > 0


def _action_drag_relative_to_all_targets(context: BehaviorTreeContext, params: dict, target_template: str) -> bool:
    max_drag_count = int(params.get("max_drag_count", params.get("repeat", 20)) or 20)
    target_recheck_sleep = float(params.get("target_recheck_sleep", 0) or 0)
    dragged_count = 0
    while max_drag_count <= 0 or dragged_count < max_drag_count:
        target_box = _find_template(context, _template_params(params, target_template))
        if target_box is None:
            break
        _drag_relative_to_box(context, params, target_box)
        dragged_count += 1
        if target_recheck_sleep > 0:
            context.task.sleep(target_recheck_sleep)
    context.blackboard["last_drag_count"] = dragged_count
    return dragged_count > 0


def _drag_between_boxes(context: BehaviorTreeContext, params: dict, source_box, target_box):
    source_relative_x = float(params.get("source_relative_x", params.get("relative_x", 0.5)))
    source_relative_y = float(params.get("source_relative_y", params.get("relative_y", 0.5)))
    target_relative_x = float(params.get("target_relative_x", 0.5))
    target_relative_y = float(params.get("target_relative_y", 0.5))
    duration = float(params.get("duration", 0.5))
    settle_time = float(params.get("settle_time", 0))
    after_sleep = float(params.get("after_sleep", 0.2))
    from_x, from_y = source_box.relative_with_variance(source_relative_x, source_relative_y)
    to_x, to_y = target_box.relative_with_variance(target_relative_x, target_relative_y)
    context.task.swipe(
        from_x,
        from_y,
        to_x,
        to_y,
        duration=duration,
        after_sleep=after_sleep,
        settle_time=settle_time,
    )


def _drag_relative_to_box(context: BehaviorTreeContext, params: dict, target_box):
    from_x = float(params.get("from_x", params.get("x1", 0.5)))
    from_y = float(params.get("from_y", params.get("y1", 0.5)))
    target_relative_x = float(params.get("target_relative_x", params.get("relative_x", 0.5)))
    target_relative_y = float(params.get("target_relative_y", params.get("relative_y", 0.5)))
    duration = float(params.get("duration", 0.5))
    settle_time = float(params.get("settle_time", 0))
    after_sleep = float(params.get("after_sleep", 0.2))
    to_x, to_y = target_box.relative_with_variance(target_relative_x, target_relative_y)
    context.task.swipe(
        int(context.task.width * from_x),
        int(context.task.height * from_y),
        to_x,
        to_y,
        duration=duration,
        after_sleep=after_sleep,
        settle_time=settle_time,
    )


def _action_detect_screen(context: BehaviorTreeContext, params: dict) -> bool:
    screens = context.tree.get("screens") or {}
    targets = params.get("screens") or params.get("screen") or list(screens.keys())
    if isinstance(targets, str):
        targets = [targets]
    for screen in targets:
        if _screen_matches(context, screen, params):
            context.blackboard["current_screen"] = screen
            context.task.info_set("Current Screen", screen)
            return True
    context.blackboard["current_screen"] = None
    context.task.info_set("Current Screen", "")
    return bool(params.get("allow_unknown", False))


def _action_wait(context: BehaviorTreeContext, params: dict) -> bool:
    seconds = float(params.get("seconds", params.get("duration", 1)))
    context.task.sleep(max(0, seconds))
    return True


def _action_screenshot(context: BehaviorTreeContext, params: dict) -> bool:
    name = params.get("name") or f"behavior_tree_{context.tree.get('uid', 'tree')}"
    frame = context.task.frame
    context.task.screenshot(name, frame=frame, show_box=bool(params.get("show_box", False)))
    path = save_behavior_tree_frame(context.task, name, frame)
    context.last_screenshot_name = name
    context.task.info_set("Last Screenshot", name)
    if path:
        context.task.info_set("Last Screenshot Path", path)
    communicate.behavior_tree_screenshot.emit(context.task, name, frame)
    return True


def save_behavior_tree_frame(task, name, frame):
    if frame is None:
        return None
    try:
        config = getattr(getattr(task, "executor", None), "config", {}) or {}
        root = config.get("screenshots_folder") or "screenshots"
        folder = os.path.join(root, "behavior_tree")
        os.makedirs(folder, exist_ok=True)
        timestamp = datetime.now().strftime("%H-%M-%S.%f")[:-3]
        file_name = sanitize_filename(f"{timestamp}_{name}.png")
        path = os.path.abspath(os.path.join(folder, file_name))
        success, buffer = cv2.imencode(".png", frame)
        if success:
            buffer.tofile(path)
            return path
    except Exception as exc:
        logger.warning(f"save behavior tree frame failed: {exc}")
    return None


default_behavior_tree_registry = BehaviorTreeRegistry()
default_behavior_tree_registry.register_condition(
    "template_visible",
    _condition_template_visible,
    params=TEMPLATE_PARAMS,
)
default_behavior_tree_registry.register_condition(
    "templates_visible",
    _condition_templates_visible,
    params=(
        BehaviorTreeParamSpec("templates", "template_list", "Template Annotations", [], True),
        BehaviorTreeParamSpec("threshold", "float", "Threshold", 0),
        BehaviorTreeParamSpec("box", "json", "Box", None),
        BehaviorTreeParamSpec("horizontal_variance", "float", "Horizontal Variance", 0),
        BehaviorTreeParamSpec("vertical_variance", "float", "Vertical Variance", 0),
        BehaviorTreeParamSpec("use_gray_scale", "bool", "Use Gray Scale", False),
    ),
)
default_behavior_tree_registry.register_condition(
    "screen_matches",
    _condition_screen_matches,
    params=SCREEN_PARAMS,
)
default_behavior_tree_registry.register_condition(
    "current_screen_is",
    _condition_current_screen_is,
    params=(
        BehaviorTreeParamSpec("screen", "screen", "Screen", "", True),
        BehaviorTreeParamSpec("detect", "bool", "Detect", True),
        BehaviorTreeParamSpec("threshold", "float", "Threshold", 0),
    ),
)
default_behavior_tree_registry.register_condition(
    "level_reached",
    _condition_level_reached,
    params=(
        BehaviorTreeParamSpec("target_level", "int", "Target Level", 30, True),
        BehaviorTreeParamSpec("current_level", "string", "Current Level", ""),
        BehaviorTreeParamSpec("current_level_key", "string", "Current Level Key", "current_level"),
        BehaviorTreeParamSpec("target_level_key", "string", "Target Level Key", "target_level"),
    ),
)
OCR_SCOPE_PARAMS = (
    BehaviorTreeParamSpec("box", "json", "OCR Box", None),
    BehaviorTreeParamSpec("box_template", "template", "OCR Box Template", ""),
    BehaviorTreeParamSpec("template_search_box", "json", "Template Search Box", None),
    BehaviorTreeParamSpec("template_threshold", "float", "Template Threshold", 0),
    BehaviorTreeParamSpec("box_padding", "int", "OCR Box Padding", 0),
)
OCR_MATCH_PARAMS = (
    BehaviorTreeParamSpec("match", "string", "OCR Match", "", True),
    BehaviorTreeParamSpec("regex", "bool", "Use Regex", False),
    *OCR_SCOPE_PARAMS,
    BehaviorTreeParamSpec("x", "float", "X", 0),
    BehaviorTreeParamSpec("y", "float", "Y", 0),
    BehaviorTreeParamSpec("to_x", "float", "To X", 1),
    BehaviorTreeParamSpec("to_y", "float", "To Y", 1),
    BehaviorTreeParamSpec("threshold", "float", "Threshold", 0),
    BehaviorTreeParamSpec("target_height", "int", "Target Height", 0),
    BehaviorTreeParamSpec("screenshot", "bool", "Screenshot", False),
)
default_behavior_tree_registry.register_condition(
    "ocr_visible",
    _condition_ocr_visible,
    params=OCR_MATCH_PARAMS,
)
default_behavior_tree_registry.register_action(
    "click_template",
    _action_click_template,
    params=(
        *TEMPLATE_PARAMS,
        BehaviorTreeParamSpec("relative_x", "float", "Relative X", 0.5),
        BehaviorTreeParamSpec("relative_y", "float", "Relative Y", 0.5),
        BehaviorTreeParamSpec("after_sleep", "float", "After Sleep", 0),
        BehaviorTreeParamSpec("force_foreground", "bool", "Force Foreground", False),
        BehaviorTreeParamSpec("foreground_wait", "float", "Foreground Wait", 0.2),
    ),
)
default_behavior_tree_registry.register_action(
    "click_template_until_gone",
    _action_click_template_until_gone,
    params=(
        *TEMPLATE_PARAMS,
        BehaviorTreeParamSpec("relative_x", "float", "Relative X", 0.5),
        BehaviorTreeParamSpec("relative_y", "float", "Relative Y", 0.5),
        BehaviorTreeParamSpec("after_sleep", "float", "After Sleep", 0),
        BehaviorTreeParamSpec("gone_time_out", "float", "Gone Timeout", 3),
        BehaviorTreeParamSpec("gone_settle_time", "float", "Gone Settle Time", 0.2),
        BehaviorTreeParamSpec("raise_if_still_visible", "bool", "Raise If Still Visible", True),
        BehaviorTreeParamSpec("force_foreground", "bool", "Force Foreground", False),
        BehaviorTreeParamSpec("foreground_wait", "float", "Foreground Wait", 0.2),
    ),
)
default_behavior_tree_registry.register_action(
    "wait_template_gone",
    _action_wait_template_gone,
    params=(
        *TEMPLATE_PARAMS,
        BehaviorTreeParamSpec("time_out", "float", "Timeout", 10),
        BehaviorTreeParamSpec("settle_time", "float", "Settle Time", -1),
        BehaviorTreeParamSpec("raise_if_still_visible", "bool", "Raise If Still Visible", False),
    ),
)
default_behavior_tree_registry.register_action(
    "relative_click",
    _action_relative_click,
    params=(
        BehaviorTreeParamSpec("x", "float", "X", 0.5),
        BehaviorTreeParamSpec("y", "float", "Y", 0.5),
        BehaviorTreeParamSpec("after_sleep", "float", "After Sleep", 0),
        BehaviorTreeParamSpec("name", "string", "Name", ""),
    ),
)
OCR_CLICK_PARAMS = (
    *OCR_MATCH_PARAMS[:-1],
    BehaviorTreeParamSpec("time_out", "float", "Timeout", 0),
    BehaviorTreeParamSpec("after_sleep", "float", "After Sleep", 0),
    OCR_MATCH_PARAMS[-1],
)
default_behavior_tree_registry.register_action(
    "click_ocr",
    _action_click_ocr,
    params=OCR_CLICK_PARAMS,
)
default_behavior_tree_registry.register_action(
    "click_level_up_confirm",
    _action_click_level_up_confirm,
    params=(
        BehaviorTreeParamSpec("target_level", "int", "Target Level", 0),
        *OCR_CLICK_PARAMS[2:],
    ),
)
default_behavior_tree_registry.register_action(
    "drag_relative",
    _action_drag_relative,
    params=(
        BehaviorTreeParamSpec("from_x", "float", "From X", 0.5),
        BehaviorTreeParamSpec("from_y", "float", "From Y", 0.8),
        BehaviorTreeParamSpec("to_x", "float", "To X", 0.5),
        BehaviorTreeParamSpec("to_y", "float", "To Y", 0.2),
        BehaviorTreeParamSpec("duration", "float", "Duration", 0.5),
        BehaviorTreeParamSpec("settle_time", "float", "Settle Time", 0),
        BehaviorTreeParamSpec("after_sleep", "float", "After Sleep", 0.1),
    ),
)
default_behavior_tree_registry.register_action(
    "drag_template_to_relative",
    _action_drag_template_to_relative,
    params=(
        *TEMPLATE_PARAMS,
        BehaviorTreeParamSpec("relative_x", "float", "Relative X", 0.5),
        BehaviorTreeParamSpec("relative_y", "float", "Relative Y", 0.5),
        BehaviorTreeParamSpec("to_x", "float", "To X", 0.5),
        BehaviorTreeParamSpec("to_y", "float", "To Y", 0.5),
        BehaviorTreeParamSpec("duration", "float", "Duration", 0.5),
        BehaviorTreeParamSpec("settle_time", "float", "Settle Time", 0),
        BehaviorTreeParamSpec("after_sleep", "float", "After Sleep", 0.1),
    ),
)
default_behavior_tree_registry.register_action(
    "drag_template_to_template",
    _action_drag_template_to_template,
    params=(
        BehaviorTreeParamSpec("source_template", "template", "Source Template", "", True),
        BehaviorTreeParamSpec("target_template", "template", "Target Template", "", True),
        BehaviorTreeParamSpec("drag_all_targets", "bool", "Drag All Targets", False),
        BehaviorTreeParamSpec("max_drag_count", "int", "Max Drag Count", 20),
        BehaviorTreeParamSpec("source_relative_x", "float", "Source Relative X", 0.5),
        BehaviorTreeParamSpec("source_relative_y", "float", "Source Relative Y", 0.5),
        BehaviorTreeParamSpec("target_relative_x", "float", "Target Relative X", 0.5),
        BehaviorTreeParamSpec("target_relative_y", "float", "Target Relative Y", 0.5),
        BehaviorTreeParamSpec("threshold", "float", "Threshold", 0),
        BehaviorTreeParamSpec("duration", "float", "Duration", 0.5),
        BehaviorTreeParamSpec("settle_time", "float", "Settle Time", 0),
        BehaviorTreeParamSpec("target_recheck_sleep", "float", "Target Recheck Sleep", 0),
        BehaviorTreeParamSpec("after_sleep", "float", "After Sleep", 0.2),
    ),
)
default_behavior_tree_registry.register_action(
    "drag_relative_to_template",
    _action_drag_relative_to_template,
    params=(
        BehaviorTreeParamSpec("from_x", "float", "From X", 0.5),
        BehaviorTreeParamSpec("from_y", "float", "From Y", 0.8),
        BehaviorTreeParamSpec("target_template", "template", "Target Template", "", True),
        BehaviorTreeParamSpec("drag_all_targets", "bool", "Drag All Targets", False),
        BehaviorTreeParamSpec("max_drag_count", "int", "Max Drag Count", 20),
        BehaviorTreeParamSpec("target_relative_x", "float", "Target Relative X", 0.5),
        BehaviorTreeParamSpec("target_relative_y", "float", "Target Relative Y", 0.5),
        BehaviorTreeParamSpec("threshold", "float", "Threshold", 0),
        BehaviorTreeParamSpec("duration", "float", "Duration", 0.5),
        BehaviorTreeParamSpec("settle_time", "float", "Settle Time", 0),
        BehaviorTreeParamSpec("target_recheck_sleep", "float", "Target Recheck Sleep", 0),
        BehaviorTreeParamSpec("after_sleep", "float", "After Sleep", 0.2),
    ),
)
default_behavior_tree_registry.register_action(
    "detect_screen",
    _action_detect_screen,
    params=(
        BehaviorTreeParamSpec("screens", "json", "Screens", None),
        BehaviorTreeParamSpec("threshold", "float", "Threshold", 0),
        BehaviorTreeParamSpec("allow_unknown", "bool", "Allow Unknown", False),
    ),
)
default_behavior_tree_registry.register_action(
    "wait",
    _action_wait,
    params=(BehaviorTreeParamSpec("seconds", "float", "Seconds", 1),),
)
default_behavior_tree_registry.register_action(
    "screenshot",
    _action_screenshot,
    params=(
        BehaviorTreeParamSpec("name", "string", "Name", "behavior_tree_screenshot"),
        BehaviorTreeParamSpec("show_box", "bool", "Show Box", False),
    ),
)


def register_behavior_tree_extensions(config: dict | None, registry: BehaviorTreeRegistry | None = None):
    """Import project extension modules and let them register named behavior tree functions."""
    registry = registry or default_behavior_tree_registry
    if not config:
        return registry
    entries = config.get("registry") or config.get("registries") or config.get("registry_modules") or []
    if isinstance(entries, (str, tuple)):
        entries = [entries]
    for entry in entries:
        if isinstance(entry, str):
            module_name = entry
            function_name = "register_behavior_tree"
        elif isinstance(entry, (list, tuple)) and len(entry) == 2:
            module_name, function_name = entry
        else:
            raise BehaviorTreeValidationError(f"Invalid behavior_tree registry entry: {entry}")
        try:
            module = importlib.import_module(module_name)
        except Exception as e:
            raise BehaviorTreeValidationError(f"Failed to import behavior tree registry module {module_name}: {e}") from e
        register = getattr(module, function_name, None)
        if register is None:
            raise BehaviorTreeValidationError(
                f"Behavior tree registry module {module_name} has no {function_name}(registry) function"
            )
        register(registry)
        logger.info(f"Registered behavior tree extensions from {module_name}.{function_name}")
    return registry


class BehaviorTreeRunner:
    COMPOSITE_NODES = {"selector", "sequence"}
    DECORATOR_NODES = {"repeat_until", "retry", "timeout"}
    LEAF_NODES = {"condition", "action", "wait", "screenshot", "subtree", "run_behavior_tree", "run_flow_chart", "subflow"}
    SUPPORTED_NODES = behavior_tree_supported_node_types()

    def __init__(
            self,
            task: BaseTask,
            tree: dict,
            registry: BehaviorTreeRegistry | None = None,
            subtree_resolver=None,
            flow_chart_resolver=None,
            blackboard: dict | None = None,
            tree_stack: list[str] | None = None,
            current_tree_path: str | None = None,
            execution_stack: VisualFlowExecutionStack | None = None,
    ):
        self.task = task
        self.tree = tree
        self.registry = registry or default_behavior_tree_registry
        self.subtree_resolver = subtree_resolver or getattr(task, "behavior_tree_loader", None)
        self.flow_chart_resolver = (
                flow_chart_resolver
                or getattr(task, "flow_chart_loader", None)
                or getattr(self.subtree_resolver, "flow_chart_resolver", None)
        )
        self.tree_stack = list(tree_stack or [])
        self.current_tree_path = current_tree_path or getattr(task, "tree_path", None)
        current_tree_key = self._tree_path_key(self.current_tree_path)
        if current_tree_key and current_tree_key not in self.tree_stack:
            self.tree_stack.append(current_tree_key)
        self.execution_stack = VisualFlowExecutionStack(execution_stack)
        self.execution_stack.push(VisualFlowExecutionFrame(
            FLOW_TYPE_BEHAVIOR_TREE,
            self.current_tree_path or "",
            tree.get("uid", ""),
        ))
        self.context = BehaviorTreeContext(
            task=task,
            tree=tree,
            blackboard=blackboard if blackboard is not None else copy.deepcopy(tree.get("blackboard") or {}),
            tree_path=self.current_tree_path,
            execution_stack=self.execution_stack,
        )

    def run(self) -> str:
        root = self.tree["root"]
        self.task.info_set("Behavior Tree", self.tree.get("name", ""))
        status = self.tick(root)
        self.task.info_set("Behavior Tree Result", status)
        return status

    def tick(self, node: dict) -> str:
        if not node.get("enabled", True):
            self.context.set_status(node, BehaviorTreeStatus.SKIPPED)
            return BehaviorTreeStatus.SKIPPED

        self.context.set_status(node, BehaviorTreeStatus.RUNNING)
        try:
            node_type = node.get("type")
            if node_type == "selector":
                status = self._selector(node)
            elif node_type == "sequence":
                status = self._sequence(node)
            elif node_type == "condition":
                status = self._condition(node)
            elif node_type == "action":
                status = self._action(node)
            elif node_type == "wait":
                status = self._call_action("wait", node)
            elif node_type == "screenshot":
                status = self._call_action("screenshot", node)
            elif node_type in {"subtree", "run_behavior_tree"}:
                status = self._subtree(node)
            elif node_type in {"run_flow_chart", "subflow"}:
                status = self._flow_chart(node)
            elif node_type == "retry":
                status = self._retry(node)
            elif node_type == "repeat_until":
                status = self._repeat_until(node)
            elif node_type == "timeout":
                status = self._timeout(node)
            else:
                raise BehaviorTreeValidationError(f"Unsupported behavior tree node type: {node_type}")
        except Exception as e:
            self.context.set_status(node, BehaviorTreeStatus.ERROR, str(e))
            raise

        self.context.set_status(node, status, result=status)
        return status

    def _children(self, node: dict) -> list[dict]:
        return list(node.get("children") or [])

    def _single_child(self, node: dict) -> dict:
        children = self._children(node)
        if len(children) != 1:
            raise BehaviorTreeValidationError(f"{node.get('type')} requires exactly one child")
        return children[0]

    def _selector(self, node: dict) -> str:
        saw_failure = False
        for child in self._children(node):
            status = self.tick(child)
            if status == BehaviorTreeStatus.SUCCESS:
                return BehaviorTreeStatus.SUCCESS
            if status == BehaviorTreeStatus.ERROR:
                return status
            if status == BehaviorTreeStatus.FAILURE:
                saw_failure = True
        if not saw_failure:
            return BehaviorTreeStatus.SKIPPED
        return BehaviorTreeStatus.FAILURE

    def _sequence(self, node: dict) -> str:
        saw_runnable = False
        for child in self._children(node):
            status = self.tick(child)
            if status == BehaviorTreeStatus.SKIPPED:
                continue
            saw_runnable = True
            if status != BehaviorTreeStatus.SUCCESS:
                return status
            if not child.get("instant", True):
                self.task.sleep(float(child.get("params", {}).get("tick_interval", 0.1)))
        if not saw_runnable:
            return BehaviorTreeStatus.SKIPPED
        return BehaviorTreeStatus.SUCCESS

    def _condition(self, node: dict) -> str:
        params = node.get("params") or {}
        name = params.get("condition") or params.get("name")
        if not name:
            raise BehaviorTreeValidationError("condition node requires params.condition")
        ok = self.registry.condition(name)(self.context, params)
        return BehaviorTreeStatus.SUCCESS if ok else BehaviorTreeStatus.FAILURE

    def _action(self, node: dict) -> str:
        params = node.get("params") or {}
        name = params.get("action") or params.get("name")
        if not name:
            raise BehaviorTreeValidationError("action node requires params.action")
        return self._call_action(name, node)

    def _call_action(self, name: str, node: dict) -> str:
        params = node.get("params") or {}
        ok = self.registry.action(name)(self.context, params)
        return BehaviorTreeStatus.SUCCESS if ok is not False else BehaviorTreeStatus.FAILURE

    def _subtree(self, node: dict) -> str:
        params = node.get("params") or {}
        subtree_path = params.get("tree_path") or params.get("path")
        if not subtree_path:
            raise BehaviorTreeValidationError("subtree node requires params.tree_path")
        subtree_key = self._tree_path_key(subtree_path)
        if subtree_key in self.tree_stack:
            raise BehaviorTreeValidationError(f"Recursive behavior subtree reference: {subtree_path}")

        subtree_task = self._resolve_subtree_task(subtree_path)
        if subtree_task is None:
            raise BehaviorTreeValidationError(f"Unknown behavior subtree path: {subtree_path}")

        subtree_data = copy.deepcopy(subtree_task.tree_data)
        runner = BehaviorTreeRunner(
            self.task,
            subtree_data,
            self.registry,
            subtree_resolver=self.subtree_resolver,
            flow_chart_resolver=self.flow_chart_resolver,
            blackboard=self.context.blackboard,
            tree_stack=self.tree_stack,
            current_tree_path=getattr(subtree_task, "tree_path", subtree_path),
            execution_stack=self.execution_stack,
        )
        self.task.info_set("Subtree", getattr(subtree_task, "name", subtree_path))
        return runner.run()

    def _flow_chart(self, node: dict) -> str:
        params = node.get("params") or {}
        flow_path = params.get("flow_path") or params.get("path")
        if not flow_path:
            raise BehaviorTreeValidationError("run_flow_chart node requires params.flow_path")
        flow_key = self._flow_path_key(flow_path)
        if flow_key in self.tree_stack:
            raise BehaviorTreeValidationError(f"Recursive flow chart reference: {flow_path}")
        flow_task = self._resolve_flow_chart_task(flow_path)
        if flow_task is None:
            raise BehaviorTreeValidationError(f"Unknown flow chart path: {flow_path}")

        from ok.task.flow_chart import FlowChartRunner
        runner = FlowChartRunner(
            self.task,
            copy.deepcopy(flow_task.flow_data),
            self.registry,
            behavior_tree_resolver=self.subtree_resolver,
            flow_chart_resolver=self.flow_chart_resolver,
            blackboard=self.context.blackboard,
            flow_stack=[flow_key],
            current_flow_path=getattr(flow_task, "flow_path", flow_path),
            execution_stack=self.execution_stack,
        )
        self.task.info_set("Flow Chart", getattr(flow_task, "name", flow_path))
        return runner.run()

    def _resolve_subtree_task(self, subtree_path: str):
        resolver = self.subtree_resolver
        if resolver is None:
            return None
        if callable(resolver):
            return resolver(subtree_path)
        if hasattr(resolver, "task_by_path"):
            return resolver.task_by_path(subtree_path)
        tasks_by_path = getattr(resolver, "tasks_by_path", None)
        if tasks_by_path:
            target_path = self._tree_path_key(subtree_path)
            for task in tasks_by_path.values():
                if self._tree_path_key(getattr(task, "tree_path", "")) == target_path:
                    return task
        return None

    def _resolve_flow_chart_task(self, flow_path: str):
        resolver = self.flow_chart_resolver
        if resolver is None:
            return None
        if callable(resolver):
            return resolver(flow_path)
        if hasattr(resolver, "task_by_path"):
            return resolver.task_by_path(flow_path)
        return None

    def _tree_path_key(self, tree_path: str | None) -> str:
        if not tree_path:
            return ""
        resolver = self.subtree_resolver
        if resolver is not None and hasattr(resolver, "tree_path_key"):
            return resolver.tree_path_key(tree_path)
        return os.path.normcase(os.path.normpath(tree_path))

    def _flow_path_key(self, flow_path: str | None) -> str:
        if not flow_path:
            return ""
        resolver = self.flow_chart_resolver
        if resolver is not None and hasattr(resolver, "flow_path_key"):
            return resolver.flow_path_key(flow_path)
        return os.path.normcase(os.path.normpath(flow_path))

    def _retry(self, node: dict) -> str:
        params = node.get("params") or {}
        times = max(1, int(params.get("times", params.get("count", 1))))
        interval = max(0, float(params.get("interval", 0)))
        child = self._single_child(node)
        last_status = BehaviorTreeStatus.FAILURE
        for index in range(times):
            self.task.info_set("Retry", f"{index + 1}/{times}")
            last_status = self.tick(child)
            if last_status == BehaviorTreeStatus.SUCCESS:
                return last_status
            if interval:
                self.task.sleep(interval)
        return last_status

    def _repeat_until(self, node: dict) -> str:
        params = node.get("params") or {}
        until = params.get("until", BehaviorTreeStatus.SUCCESS)
        max_times = int(params.get("max_times", params.get("times", 1)))
        timeout_seconds = float(params.get("timeout_seconds", params.get("timeout", 0)) or 0)
        interval = max(0, float(params.get("interval", 0)))
        child = self._single_child(node)
        start = time.time()
        count = 0
        success_count = 0
        min_successes = max(0, int(params.get("min_successes", 0) or 0))
        last_status = BehaviorTreeStatus.FAILURE
        while True:
            count += 1
            self.task.info_set("Repeat", str(count))
            last_status = self.tick(child)
            if last_status == BehaviorTreeStatus.SUCCESS:
                success_count += 1
            if last_status == until:
                if success_count < min_successes:
                    self.task.info_set("Repeat Successes", f"{success_count}/{min_successes}")
                    return BehaviorTreeStatus.FAILURE
                return BehaviorTreeStatus.SUCCESS
            if max_times > 0 and count >= max_times:
                return BehaviorTreeStatus.FAILURE
            if timeout_seconds > 0 and time.time() - start >= timeout_seconds:
                return BehaviorTreeStatus.FAILURE
            if interval:
                self.task.sleep(interval)

    def _timeout(self, node: dict) -> str:
        params = node.get("params") or {}
        timeout_seconds = float(params.get("seconds", params.get("timeout", 1)))
        interval = max(0, float(params.get("interval", 0.1)))
        child = self._single_child(node)
        start = time.time()
        last_status = BehaviorTreeStatus.FAILURE
        while time.time() - start <= timeout_seconds:
            last_status = self.tick(child)
            if last_status == BehaviorTreeStatus.SUCCESS:
                return last_status
            if interval:
                self.task.sleep(interval)
        return last_status if last_status == BehaviorTreeStatus.SUCCESS else BehaviorTreeStatus.FAILURE


class BehaviorTreeTask(BaseTask):
    def __init__(self, tree_path: str, tree_data: dict, registry: BehaviorTreeRegistry | None = None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tree_path = tree_path
        self.tree_data = tree_data
        self.tree_uid = tree_data.get("uid")
        self.name = tree_data.get("name") or os.path.splitext(os.path.basename(tree_path))[0]
        self.description = tree_data.get("description", "")
        self.visible = behavior_tree_visible_in_task_list(tree_data)
        self.icon = FluentIcon.CODE
        self.registry = registry or default_behavior_tree_registry
        self.behavior_tree_loader = None
        self.subtree_config_key_to_uid = {}
        self.refresh_subtree_task_config()

    def load_config(self):
        self.refresh_subtree_task_config()
        self.config = BehaviorTreeJsonConfig(self)

    def refresh_subtree_task_config(self):
        self.subtree_config_key_to_uid = {}
        used_keys = set()
        defaults = {}
        descriptions = {}
        for node in iter_subtree_nodes(self.tree_data):
            key = self._subtree_config_key(node, used_keys)
            uid = node.get("uid")
            if not uid:
                continue
            self.subtree_config_key_to_uid[key] = uid
            defaults[key] = bool(node.get("enabled", True))
            subtree_path = (node.get("params") or {}).get("tree_path") or (node.get("params") or {}).get("path") or ""
            descriptions[key] = subtree_path
        self.default_config = defaults
        self.config_description = descriptions
        self.config_type = {}

    def _subtree_config_key(self, node, used_keys):
        base = node.get("name") or (node.get("params") or {}).get("tree_path") or node.get("uid") or "Subtree"
        key = str(base)
        if key in used_keys:
            key = f"{base} ({node.get('uid')})"
        used_keys.add(key)
        return key

    def subtree_node_by_config_key(self, key):
        uid = self.subtree_config_key_to_uid.get(key)
        if not uid:
            return None
        for node in iter_subtree_nodes(self.tree_data):
            if node.get("uid") == uid:
                return node
        return None

    def write_tree_json(self):
        if not self.tree_path:
            return
        with open(self.tree_path, "w", encoding="utf-8") as f:
            json.dump(self.tree_data, f, ensure_ascii=False, indent=2)
            f.write("\n")

    def run(self):
        runner = BehaviorTreeRunner(
            self,
            self.tree_data,
            self.registry,
            current_tree_path=self.tree_path,
        )
        status = runner.run()
        if status != BehaviorTreeStatus.SUCCESS:
            failure_name = f"{os.path.splitext(os.path.basename(self.tree_path))[0]}_failed"
            try:
                self.screenshot(failure_name, frame=self.frame, show_box=True)
                self.info_set("Last Screenshot", failure_name)
                failure_path = save_behavior_tree_frame(self, failure_name, self.frame)
                if failure_path:
                    self.info_set("Last Screenshot Path", failure_path)
            except Exception as e:
                logger.error(f"Failed to save behavior tree failure screenshot {failure_name}: {e}")
            raise RuntimeError(f"Behavior tree failed: {status}")
        return True

    def run_from_config_button(self):
        from ok import og
        og.app.start_controller.start(self)


class BehaviorTreeJsonConfig(dict):
    def __init__(self, task: BehaviorTreeTask):
        self.task = task
        self.config_file = task.tree_path
        super().__init__(self._current_values())
        self.default = dict(task.default_config)

    def _current_values(self):
        values = {}
        for key in self.task.default_config:
            node = self.task.subtree_node_by_config_key(key)
            values[key] = bool(node.get("enabled", True)) if node else self.task.default_config[key]
        return values

    def has_user_config(self):
        return bool(self.task.default_config)

    def get_default(self, key):
        return self.default.get(key)

    def reset_to_default(self):
        for key, value in self.default.items():
            self[key] = value

    def save_file(self):
        self.task.write_tree_json()

    def __setitem__(self, key, value):
        bool_value = bool(value)
        node = self.task.subtree_node_by_config_key(key)
        if node is not None:
            node["enabled"] = bool_value
            self.task.write_tree_json()
        super().__setitem__(key, bool_value)


class BehaviorTreeLoader(VisualFlowJsonLoader):
    folder_attr = "tree_folder"

    def __init__(
            self,
            task_executor,
            app,
            scene=None,
            tree_folder: str | None = None,
            registry: BehaviorTreeRegistry | None = None,
    ):
        super().__init__(
            task_executor,
            app,
            scene,
            folder=tree_folder or os.path.join(os.getcwd(), "ok_tasks", "trees"),
        )
        self.registry = registry or default_behavior_tree_registry

    def load(self, path: str, emit=True) -> BehaviorTreeTask | None:
        norm_path = self.normalize_path(path)
        try:
            data = self.read_json(norm_path)
            if ensure_tree_uid(data, repair_duplicates=False):
                self._write_tree(norm_path, data)
            validate_behavior_tree(data, self.registry)

            old_task = self.tasks_by_path.get(norm_path)
            if old_task:
                old_task.tree_data = data
                old_task.tree_uid = data.get("uid")
                old_task.name = data.get("name") or old_task.name
                old_task.description = data.get("description", "")
                old_task.visible = behavior_tree_visible_in_task_list(data)
                old_task.behavior_tree_loader = self
                old_task.refresh_subtree_task_config()
                old_task.config = BehaviorTreeJsonConfig(old_task)
                return self.accept_task(norm_path, old_task)

            task = BehaviorTreeTask(norm_path, data, self.registry, executor=self.task_executor, app=self.app)
            task.behavior_tree_loader = self
            task.is_behavior_tree = True
            task.after_init(executor=self.task_executor, scene=self.scene)
            task.post_init()
            return self.register_task(norm_path, task, emit=emit)
        except Exception as e:
            self.unload_failed_task(norm_path, emit=emit)
            self.errors[norm_path] = str(e)
            logger.error(f"Error loading behavior tree {norm_path}: {e}")
            return None

    def task_by_path(self, tree_path: str) -> BehaviorTreeTask | None:
        return super().task_by_path(tree_path)

    def tree_path_key(self, tree_path: str) -> str:
        return self.path_key(tree_path)

    def _write_tree(self, path: str, data: dict):
        self.write_json(path, data)


def ensure_tree_uid(data: dict, repair_duplicates=True):
    changed = False
    if not data.get("uid"):
        data["uid"] = str(uuid.uuid4())
        changed = True
    if "schemaVersion" not in data:
        data["schemaVersion"] = 1
        changed = True

    seen = set()

    def visit(node: dict):
        nonlocal changed
        uid = node.get("uid")
        if not uid or (repair_duplicates and uid in seen):
            node["uid"] = str(uuid.uuid4())
            changed = True
        seen.add(node["uid"])
        for child in node.get("children") or []:
            visit(child)

    if isinstance(data.get("root"), dict):
        visit(data["root"])
    return changed


def validate_behavior_tree(data: dict, registry: BehaviorTreeRegistry | None = None):
    registry = registry or default_behavior_tree_registry
    if not isinstance(data, dict):
        raise BehaviorTreeValidationError("Behavior tree JSON root must be an object")
    if data.get("schemaVersion") != 1:
        raise BehaviorTreeValidationError("Only behavior tree schemaVersion 1 is supported")
    if not data.get("name"):
        raise BehaviorTreeValidationError("Behavior tree requires name")
    if not isinstance(data.get("root"), dict):
        raise BehaviorTreeValidationError("Behavior tree requires root node")
    seen = set()

    def validate_node(node: dict):
        if not isinstance(node, dict):
            raise BehaviorTreeValidationError("Behavior tree node must be an object")
        uid = node.get("uid")
        if not uid:
            raise BehaviorTreeValidationError("Behavior tree node requires uid")
        if uid in seen:
            raise BehaviorTreeValidationError(f"Duplicate behavior tree node uid: {uid}")
        seen.add(uid)
        node_type = node.get("type")
        if node_type not in BehaviorTreeRunner.SUPPORTED_NODES:
            raise BehaviorTreeValidationError(f"Unsupported behavior tree node type: {node_type}")
        children = node.get("children") or []
        if node_type in BehaviorTreeRunner.COMPOSITE_NODES and not isinstance(children, list):
            raise BehaviorTreeValidationError(f"{node_type} children must be a list")
        if node_type in BehaviorTreeRunner.DECORATOR_NODES and len(children) != 1:
            raise BehaviorTreeValidationError(f"{node_type} requires exactly one child")
        if node_type in BehaviorTreeRunner.LEAF_NODES and children:
            raise BehaviorTreeValidationError(f"{node_type} cannot have children")
        params = node.get("params") or {}
        if node_type == "condition":
            registry.condition(params.get("condition") or params.get("name"))
        if node_type == "action":
            registry.action(params.get("action") or params.get("name"))
        if node_type in {"subtree", "run_behavior_tree"} and not (params.get("tree_path") or params.get("path")):
            raise BehaviorTreeValidationError(f"{node_type} node requires params.tree_path")
        if node_type in {"run_flow_chart", "subflow"} and not (params.get("flow_path") or params.get("path")):
            raise BehaviorTreeValidationError(f"{node_type} node requires params.flow_path")
        for child in children:
            validate_node(child)

    validate_node(data["root"])


def create_default_behavior_tree(name="新行为树任务") -> dict:
    return {
        "schemaVersion": 1,
        VISUAL_FLOW_TYPE_KEY: FLOW_TYPE_BEHAVIOR_TREE,
        "uid": str(uuid.uuid4()),
        "name": name,
        "description": "",
        VISIBLE_IN_TASK_LIST_KEY: True,
        "root": {
            "uid": str(uuid.uuid4()),
            "type": "sequence",
            "name": "根节点",
            "comment": "",
            "children": [
                {
                    "uid": str(uuid.uuid4()),
                    "type": "screenshot",
                    "name": "截图",
                    "comment": "",
                    "params": {
                        "name": "behavior_tree_start"
                    }
                }
            ]
        }
    }
