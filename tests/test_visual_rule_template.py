import json
from types import SimpleNamespace

import cv2
import numpy as np
from PySide6.QtWidgets import QApplication

from ok import og
from ok.feature.Box import Box
from ok.feature.Feature import Feature
from ok.feature.FeatureSet import FeatureSet
from ok.feature.VisualRuleTemplate import template_names_with_visual_rules, visual_rule_name_for_template
from ok.gui.tasks.BehaviorTreeTab import BehaviorTreeTab
from ok.gui.tasks.VideoTemplateTab import PreviewMatchWorker
from ok.gui.visual_flow.flow_chart_tab import FlowChartTab
from ok.task.behavior_tree import default_behavior_tree_registry


def app():
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication([])
    return instance


class DummyTaskManager:
    def __init__(self, tmp_path):
        self.behavior_tree_loader = SimpleNamespace(
            tree_folder=str(tmp_path / "trees"),
            errors={},
            registry=default_behavior_tree_registry,
            tasks_by_path={},
        )
        self.flow_chart_loader = SimpleNamespace(
            flow_folder=str(tmp_path / "flows"),
            errors={},
            tasks_by_path={},
        )

    def refresh_behavior_tree_tasks(self, emit=True):
        return []

    def refresh_flow_chart_tasks(self, emit=True):
        return []


def test_visual_rule_name_uses_last_underscore():
    assert visual_rule_name_for_template("任务图标_A") == "任务图标"
    assert visual_rule_name_for_template("1_2_3_4") == "1_2_3"
    assert visual_rule_name_for_template("NoSuffix") is None
    assert template_names_with_visual_rules(["任务图标_A", "任务图标_B", "OnlyOne_A"]) == [
        "OnlyOne_A",
        "任务图标",
        "任务图标_A",
        "任务图标_B",
    ]


def test_feature_set_finds_visual_rule_template_from_sample_group(tmp_path):
    image = np.zeros((80, 120, 3), dtype=np.uint8)
    _draw_rule_sample(image, 10, (255, 80, 80))
    _draw_rule_sample(image, 65, (80, 120, 255))
    image_path = tmp_path / "screen.png"
    cv2.imwrite(str(image_path), image)

    coco_path = tmp_path / "coco_annotations.json"
    coco_path.write_text(json.dumps({
        "images": [{"id": 1, "file_name": image_path.name, "width": 120, "height": 80}],
        "annotations": [
            {"id": 1, "image_id": 1, "category_id": 1, "bbox": [10, 20, 36, 36]},
            {"id": 2, "image_id": 1, "category_id": 2, "bbox": [65, 20, 36, 36]},
        ],
        "categories": [
            {"id": 1, "name": "TaskIcon_A", "supercategory": ""},
            {"id": 2, "name": "TaskIcon_B", "supercategory": ""},
        ],
    }, ensure_ascii=False), encoding="utf-8")

    frame = np.zeros((80, 120, 3), dtype=np.uint8)
    _draw_rule_sample(frame, 38, (80, 255, 120))
    feature_set = FeatureSet(False, str(coco_path), 1, 1, default_threshold=0.75)

    boxes = feature_set.find_feature(frame, "TaskIcon", threshold=0.65, limit=1)

    assert "TaskIcon" in feature_set.template_names()
    assert boxes
    assert boxes[0].name == "TaskIcon"
    assert boxes[0].confidence >= 0.65


def test_feature_set_rebuilds_visual_rules_when_coco_source_changes(tmp_path):
    image_path = tmp_path / "screen.png"
    image = np.zeros((80, 120, 3), dtype=np.uint8)
    _draw_rule_sample(image, 5, (255, 80, 80))
    _draw_rule_sample(image, 65, (80, 120, 255))
    cv2.imwrite(str(image_path), image)
    coco_path = tmp_path / "coco_annotations.json"

    _write_rule_coco(coco_path, image_path.name, "TaskIcon_B")
    feature_set = FeatureSet(False, str(coco_path), 1, 1)

    assert "TaskIcon" in feature_set.template_names()

    _write_rule_coco(coco_path, image_path.name, "OtherIcon_B")

    assert "TaskIcon" not in feature_set.template_names()
    assert "OtherIcon" not in feature_set.template_names()


def test_feature_set_template_names_survive_duplicate_annotation_names(tmp_path):
    image = np.zeros((80, 120, 3), dtype=np.uint8)
    image[20:40, 70:90] = (90, 180, 240)
    image_path = tmp_path / "screen.png"
    cv2.imwrite(str(image_path), image)
    coco_path = tmp_path / "coco_annotations.json"
    coco_path.write_text(json.dumps({
        "images": [{"id": 1, "file_name": image_path.name, "width": 120, "height": 80}],
        "annotations": [
            {"id": 1, "image_id": 1, "category_id": 1, "bbox": [5, 20, 20, 20]},
            {"id": 2, "image_id": 1, "category_id": 1, "bbox": [30, 20, 20, 20]},
            {"id": 3, "image_id": 1, "category_id": 2, "bbox": [70, 20, 20, 20]},
        ],
        "categories": [
            {"id": 1, "name": "DuplicateTemplate", "supercategory": ""},
            {"id": 2, "name": "TaskIcon", "supercategory": ""},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    feature_set = FeatureSet(False, str(coco_path), 1, 1)

    assert "DuplicateTemplate" in feature_set.template_names()
    assert "TaskIcon" in feature_set.template_names()
    assert feature_set.get_feature_by_name(image, "TaskIcon") is not None


def test_feature_set_duplicate_template_name_searches_alternative_local_samples(tmp_path):
    source = np.zeros((80, 140, 3), dtype=np.uint8)
    sample = np.zeros((20, 20, 3), dtype=np.uint8)
    cv2.circle(sample, (10, 10), 8, (40, 180, 240), thickness=-1)
    cv2.line(sample, (4, 10), (16, 10), (240, 240, 80), thickness=2)
    source[20:40, 5:25] = sample
    source[20:40, 95:115] = sample
    source_path = tmp_path / "source.png"
    cv2.imwrite(str(source_path), source)
    coco_path = tmp_path / "coco_annotations.json"
    coco_path.write_text(json.dumps({
        "images": [{"id": 1, "file_name": source_path.name, "width": 140, "height": 80}],
        "annotations": [
            {"id": 1, "image_id": 1, "category_id": 1, "bbox": [5, 20, 20, 20]},
            {"id": 2, "image_id": 1, "category_id": 1, "bbox": [95, 20, 20, 20]},
        ],
        "categories": [
            {"id": 1, "name": "RepeatedButton", "supercategory": ""},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    frame = np.zeros((80, 140, 3), dtype=np.uint8)
    frame[20:40, 95:115] = sample
    feature_set = FeatureSet(False, str(coco_path), 0.02, 0.02, default_threshold=0.9)

    boxes = feature_set.find_feature(frame, "RepeatedButton", threshold=0.9, limit=1)

    assert boxes
    assert boxes[0].x >= 90


def test_feature_set_duplicate_template_name_keeps_local_search(tmp_path):
    source = np.zeros((80, 140, 3), dtype=np.uint8)
    sample = np.zeros((20, 20, 3), dtype=np.uint8)
    cv2.circle(sample, (10, 10), 8, (40, 180, 240), thickness=-1)
    cv2.line(sample, (4, 10), (16, 10), (240, 240, 80), thickness=2)
    source[20:40, 5:25] = sample
    source[20:40, 95:115] = sample
    source_path = tmp_path / "source.png"
    cv2.imwrite(str(source_path), source)
    coco_path = tmp_path / "coco_annotations.json"
    coco_path.write_text(json.dumps({
        "images": [{"id": 1, "file_name": source_path.name, "width": 140, "height": 80}],
        "annotations": [
            {"id": 1, "image_id": 1, "category_id": 1, "bbox": [5, 20, 20, 20]},
            {"id": 2, "image_id": 1, "category_id": 1, "bbox": [95, 20, 20, 20]},
        ],
        "categories": [
            {"id": 1, "name": "RepeatedButton", "supercategory": ""},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    frame = np.zeros((80, 140, 3), dtype=np.uint8)
    frame[50:70, 58:78] = sample
    feature_set = FeatureSet(False, str(coco_path), 0.02, 0.02, default_threshold=0.9)

    boxes = feature_set.find_feature(frame, "RepeatedButton", threshold=0.9, limit=1)

    assert not boxes


def test_feature_set_full_load_reads_each_coco_image(tmp_path):
    first = np.zeros((80, 140, 3), dtype=np.uint8)
    first[20:40, 5:25] = (20, 20, 220)
    second = np.zeros((80, 140, 3), dtype=np.uint8)
    sample = np.zeros((20, 24, 3), dtype=np.uint8)
    sample[:, :] = (30, 180, 230)
    cv2.line(sample, (4, 4), (20, 16), (240, 240, 240), thickness=2)
    second[50:70, 90:114] = sample
    first_path = tmp_path / "first.png"
    second_path = tmp_path / "second.png"
    cv2.imwrite(str(first_path), first)
    cv2.imwrite(str(second_path), second)
    coco_path = tmp_path / "coco_annotations.json"
    coco_path.write_text(json.dumps({
        "images": [
            {"id": 1, "file_name": first_path.name, "width": 140, "height": 80},
            {"id": 2, "file_name": second_path.name, "width": 140, "height": 80},
        ],
        "annotations": [
            {"id": 1, "image_id": 1, "category_id": 1, "bbox": [5, 20, 20, 20]},
            {"id": 2, "image_id": 2, "category_id": 2, "bbox": [90, 50, 24, 20]},
        ],
        "categories": [
            {"id": 1, "name": "FirstButton", "supercategory": ""},
            {"id": 2, "name": "SecondButton", "supercategory": ""},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    frame = np.zeros((80, 140, 3), dtype=np.uint8)
    frame[50:70, 90:114] = sample
    feature_set = FeatureSet(False, str(coco_path), 0.02, 0.02, default_threshold=0.9)
    feature_set.template_names()

    boxes = feature_set.find_feature(frame, "SecondButton", threshold=0.9, limit=1)

    assert boxes
    assert boxes[0].x == 90
    assert feature_set.get_feature_by_name(frame, "SecondButton").mat.std() == sample.std()


def test_feature_set_target_loads_multiple_names_from_same_image(tmp_path):
    image = np.zeros((80, 120, 3), dtype=np.uint8)
    image[20:40, 10:30] = (90, 180, 240)
    image[20:40, 70:90] = (240, 180, 90)
    image_path = tmp_path / "screen.png"
    cv2.imwrite(str(image_path), image)
    coco_path = tmp_path / "coco_annotations.json"
    coco_path.write_text(json.dumps({
        "images": [{"id": 1, "file_name": image_path.name, "width": 120, "height": 80}],
        "annotations": [
            {"id": 1, "image_id": 1, "category_id": 1, "bbox": [10, 20, 20, 20]},
            {"id": 2, "image_id": 1, "category_id": 2, "bbox": [70, 20, 20, 20]},
        ],
        "categories": [
            {"id": 1, "name": "StartButton", "supercategory": ""},
            {"id": 2, "name": "SettingsButton", "supercategory": ""},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    feature_set = FeatureSet(False, str(coco_path), 1, 1)

    assert feature_set.get_feature_by_name(image, "SettingsButton") is not None
    assert feature_set.get_feature_by_name(image, "StartButton") is not None


def test_behavior_tree_and_flow_chart_dropdowns_use_feature_set_template_names(tmp_path):
    app()
    feature_set = SimpleNamespace(
        feature_dict={"Start": object()},
        template_names=lambda: ["Start", "TaskIcon"],
    )
    og.executor = SimpleNamespace(feature_set=feature_set, current_task=None)
    og.task_manager = DummyTaskManager(tmp_path)
    og.config = {"template_matching": {"coco_feature_json": str(tmp_path / "missing.json")}}

    behavior_tab = BehaviorTreeTab()
    behavior_tab.reload_templates()
    flow_tab = FlowChartTab()

    assert "TaskIcon" in behavior_tab.property_scroll.template_choices()
    assert "TaskIcon" in flow_tab.template_choices()


def test_preview_match_worker_uses_feature_set_template_names_for_all_templates():
    class FakeFeatureSet:
        def __init__(self):
            self.seen_names = []

        def template_names(self):
            return ["Start", "TaskIcon"]

        def find_feature(self, frame, names, threshold=0, limit=0, target_height=0):
            self.seen_names.append(names)
            return []

    feature_set = FakeFeatureSet()
    worker = PreviewMatchWorker(1, feature_set, np.zeros((12, 12, 3), dtype=np.uint8))

    worker.run()

    assert feature_set.seen_names == ["Start", "TaskIcon"]


def test_preview_match_worker_does_not_drop_late_template_names():
    names = [f"Template_{index:03d}" for index in range(240)] + ["StartSettings"]

    class FakeFeatureSet:
        def __init__(self):
            self.seen_names = None
            self.seen_threshold = None

        def template_names(self):
            return names

        def find_feature(self, frame, names, threshold=0, limit=0, target_height=0):
            self.seen_names = names
            self.seen_threshold = threshold
            return []

    feature_set = FakeFeatureSet()
    worker = PreviewMatchWorker(1, feature_set, np.zeros((12, 12, 3), dtype=np.uint8), confidence_threshold=0.5)

    worker.run()

    assert "StartSettings" in feature_set.seen_names
    assert feature_set.seen_threshold == 0.5


def test_preview_match_worker_falls_back_when_one_template_breaks_batch():
    class FakeFeatureSet:
        def __init__(self):
            self.calls = []

        def template_names(self):
            return ["DuplicateTemplate", "TaskIcon"]

        def find_feature(self, frame, names, threshold=0, limit=0, target_height=0):
            self.calls.append(names)
            if isinstance(names, list):
                raise ValueError("Multiple boxes found for category DuplicateTemplate")
            if names == "DuplicateTemplate":
                raise ValueError("Multiple boxes found for category DuplicateTemplate")
            return [SimpleNamespace(name=names)]

    finished = []
    failed = []
    worker = PreviewMatchWorker(2, FakeFeatureSet(), np.zeros((12, 12, 3), dtype=np.uint8))
    worker.signals.finished.connect(lambda seq, boxes: finished.append((seq, boxes)))
    worker.signals.failed.connect(lambda seq, message: failed.append((seq, message)))

    worker.run()

    assert not failed
    assert finished
    assert finished[0][0] == 2
    assert [box.name for box in finished[0][1]] == ["TaskIcon"]


def test_preview_match_worker_rejects_high_confidence_roi_mismatch():
    template = np.zeros((20, 20, 3), dtype=np.uint8)
    template[:, :] = (20, 160, 220)
    cv2.line(template, (4, 4), (16, 16), (240, 240, 240), thickness=2)
    frame = np.zeros((60, 80, 3), dtype=np.uint8)
    frame[10:30, 10:30] = template
    frame[10:30, 45:65] = (20, 160, 220)

    class FakeFeatureSet:
        def template_names(self):
            return ["RealButton", "WrongButton"]

        def find_feature(self, frame, names, threshold=0, limit=0, target_height=0):
            if names == "RealButton":
                return [Box(10, 10, 20, 20, 1.0, "RealButton")]
            return [Box(45, 10, 20, 20, 1.0, "WrongButton")]

        def get_feature_by_name(self, frame, name):
            return Feature(template, 0, 0)

    finished = []
    worker = PreviewMatchWorker(3, FakeFeatureSet(), frame, min_roi_similarity=0.95, max_boxes=0)
    worker.signals.finished.connect(lambda seq, boxes: finished.append((seq, boxes)))

    worker.run()

    assert [box.name for box in finished[0][1]] == ["RealButton"]


def test_preview_match_worker_keeps_multiple_matches_for_same_template():
    template = np.full((10, 10, 3), (40, 180, 230), dtype=np.uint8)
    frame = np.zeros((30, 50, 3), dtype=np.uint8)
    frame[5:15, 5:15] = template
    frame[5:15, 30:40] = template

    class FakeFeatureSet:
        def template_names(self):
            return ["TaskCircle"]

        def find_feature(self, frame, names, threshold=0, limit=0, target_height=0):
            assert limit == 0
            return [
                Box(5, 5, 10, 10, 1.0, "TaskCircle"),
                Box(30, 5, 10, 10, 0.99, "TaskCircle"),
            ]

        def get_feature_by_name(self, frame, name):
            return Feature(template, 0, 0)

    finished = []
    worker = PreviewMatchWorker(4, FakeFeatureSet(), frame, min_roi_similarity=0.95)
    worker.signals.finished.connect(lambda seq, boxes: finished.append((seq, boxes)))

    worker.run()

    assert [(box.x, box.y, box.name) for box in finished[0][1]] == [
        (5, 5, "TaskCircle"),
        (30, 5, "TaskCircle"),
    ]


def test_preview_match_worker_deduplicates_overlapping_matches():
    template = np.full((10, 10, 3), (40, 180, 230), dtype=np.uint8)
    frame = np.zeros((30, 60, 3), dtype=np.uint8)
    frame[5:15, 5:15] = template
    frame[5:15, 25:35] = template

    class FakeFeatureSet:
        def template_names(self):
            return ["TaskCircle"]

        def find_feature(self, frame, names, threshold=0, limit=0, target_height=0):
            return [
                Box(5, 5, 10, 10, 1.0, "TaskCircle"),
                Box(6, 5, 10, 10, 0.98, "TaskCircle"),
                Box(25, 5, 10, 10, 0.96, "TaskCircle"),
            ]

        def get_feature_by_name(self, frame, name):
            return Feature(template, 0, 0)

    finished = []
    worker = PreviewMatchWorker(6, FakeFeatureSet(), frame, min_roi_similarity=0.95)
    worker.signals.finished.connect(lambda seq, boxes: finished.append((seq, boxes)))

    worker.run()

    assert [(box.x, box.y, box.name) for box in finished[0][1]] == [
        (5, 5, "TaskCircle"),
        (25, 5, "TaskCircle"),
    ]


def test_preview_match_worker_can_prefer_visual_rule_over_same_named_template():
    template = np.full((10, 10, 3), (40, 180, 230), dtype=np.uint8)
    frame = np.zeros((30, 70, 3), dtype=np.uint8)
    frame[5:15, 30:40] = template
    visual_feature = Feature(template, 30, 5)
    rule = SimpleNamespace(feature=visual_feature)

    class FakeFeatureSet:
        def __init__(self):
            self.feature_dict = {"Farm": Feature(np.full((10, 10, 3), 10, dtype=np.uint8), 5, 5)}
            self.visual_rule_dict = {"Farm": rule}
            self.calls = []

        def template_names(self):
            return ["Farm", "Farm_1", "Farm_2"]

        def find_feature(self, frame, names, threshold=0, limit=0, target_height=0, template=None, mask_function=None):
            self.calls.append((names, template is visual_feature.mat, callable(mask_function)))
            if template is visual_feature.mat:
                return [Box(30, 5, 10, 10, 1.0, "Farm")]
            return [Box(5, 5, 10, 10, 1.0, "Farm")]

        def get_feature_by_name(self, frame, name):
            return visual_feature

    feature_set = FakeFeatureSet()
    finished = []
    worker = PreviewMatchWorker(
        5,
        feature_set,
        frame,
        selected_names=["Farm"],
        min_roi_similarity=0.95,
        prefer_visual_rules=True,
    )
    worker.signals.finished.connect(lambda seq, boxes: finished.append((seq, boxes)))

    worker.run()

    assert [(box.x, box.y, box.name) for box in finished[0][1]] == [(30, 5, "Farm")]
    assert feature_set.calls == [("Farm", True, True)]


def test_preview_match_worker_matches_visual_rule_samples_as_candidates():
    rule_template = np.full((10, 10, 3), (10, 10, 10), dtype=np.uint8)
    sample_template = np.full((10, 10, 3), (40, 180, 230), dtype=np.uint8)
    frame = np.zeros((30, 60, 3), dtype=np.uint8)
    frame[5:15, 5:15] = sample_template
    rule_feature = Feature(rule_template, 0, 0)
    sample_feature = Feature(sample_template, 5, 5)
    rule = SimpleNamespace(feature=rule_feature, sample_names=["Farm_1"])

    class FakeFeatureSet:
        def __init__(self):
            self.feature_dict = {"Farm_1": sample_feature}
            self.visual_rule_dict = {"Farm": rule}

        def template_names(self):
            return ["Farm"]

        def find_feature(self, frame, names, threshold=0, limit=0, target_height=0, template=None, mask_function=None):
            if template is rule_template:
                return []
            if template is sample_template:
                return [Box(5, 5, 10, 10, 1.0, "Farm_1")]
            return []

    finished = []
    worker = PreviewMatchWorker(
        7,
        FakeFeatureSet(),
        frame,
        selected_names=["Farm"],
        min_roi_similarity=0.95,
        prefer_visual_rules=True,
    )
    worker.signals.finished.connect(lambda seq, boxes: finished.append((seq, boxes)))

    worker.run()

    assert [(box.x, box.y, box.name) for box in finished[0][1]] == [(5, 5, "Farm")]


def test_validation_template_name_uses_empty_text_over_stale_combo_data():
    app()
    from PySide6.QtWidgets import QComboBox

    combo = QComboBox()
    combo.setEditable(True)
    combo.addItem("规则模板  Farm", "Farm")
    combo.setCurrentIndex(0)

    assert PreviewMatchWorker is not None
    from ok.gui.tasks.VideoTemplateTab import EditVideoTemplatePage

    assert EditVideoTemplatePage.validation_combo_template_name(combo) == "Farm"
    combo.setEditText("")

    assert EditVideoTemplatePage.validation_combo_template_name(combo) == ""


def test_export_prefers_generated_rule_name_for_validation_combo():
    from ok.gui.tasks.VideoTemplateTab import EditVideoTemplatePage

    assert EditVideoTemplatePage.template_name_to_validate_from_rules(["Farm_1", "Farm_2"], {"Farm"}) == "Farm"
    assert EditVideoTemplatePage.template_name_to_validate_from_rules(["SingleTemplate"], {"Farm"}) == "SingleTemplate"


def test_preview_match_worker_reports_progress():
    template = np.full((10, 10, 3), (40, 180, 230), dtype=np.uint8)
    frame = np.zeros((20, 30, 3), dtype=np.uint8)
    frame[5:15, 5:15] = template

    class FakeFeatureSet:
        def template_names(self):
            return ["Missing", "Hit"]

        def find_feature(self, frame, names, threshold=0, limit=0, target_height=0):
            if names == "Hit":
                return [Box(5, 5, 10, 10, 1.0, "Hit")]
            return []

        def get_feature_by_name(self, frame, name):
            return Feature(template, 0, 0)

    progress = []
    worker = PreviewMatchWorker(4, FakeFeatureSet(), frame, min_roi_similarity=0.95)
    worker.signals.progress.connect(
        lambda seq, current, total, matched, name, elapsed: progress.append((seq, current, total, matched, name))
    )

    worker.run()

    assert progress[0] == (4, 0, 2, 0, "")
    assert progress[-1] == (4, 2, 2, 1, "Hit")


def _draw_rule_sample(image, x, inner_color):
    center = (x + 18, 38)
    cv2.circle(image, center, 16, (40, 180, 90), thickness=-1)
    cv2.circle(image, center, 16, (230, 240, 220), thickness=3)
    cv2.rectangle(image, (x + 12, 32), (x + 24, 44), inner_color, thickness=-1)


def _write_rule_coco(coco_path, image_name, second_category_name):
    coco_path.write_text(json.dumps({
        "images": [{"id": 1, "file_name": image_name, "width": 120, "height": 80}],
        "annotations": [
            {"id": 1, "image_id": 1, "category_id": 1, "bbox": [5, 20, 36, 36]},
            {"id": 2, "image_id": 1, "category_id": 2, "bbox": [65, 20, 36, 36]},
        ],
        "categories": [
            {"id": 1, "name": "TaskIcon_A", "supercategory": ""},
            {"id": 2, "name": second_category_name, "supercategory": ""},
        ],
    }, ensure_ascii=False), encoding="utf-8")
