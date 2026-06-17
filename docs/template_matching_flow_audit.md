# Template Matching Flow Audit

This audit is organized by flow node rather than by template name, because a
template can be visually valid but still wrong for the current operation state.

## Fixed In Current Pass

### Level 1 Plant / Harvest

- `flow-l01-003-eguide-farm-1`
  - Before: directly dragged wheat seed to `农田_空农田`.
  - Problem: seed bar is not guaranteed to be open.
  - Fix: inserted `flow-l01-003-eguide-farm-1-pre-click` using `农田_点击`.

- `flow-l01-003-eguide-farm-1`
  - Before: `农田_空农田` bbox covered the whole 6-tile field.
  - Problem: drag target landed near the field center instead of a specific empty tile.
  - Fix: narrowed `农田_空农田` bbox to the highlighted single tile in `31.png`: `[887, 483, 145, 101]`.

- `flow-l01-007-eharvesting-wheat`
  - Before: drag target could resolve to the pre-click mature field template.
  - Problem: source and target represented different UI states.
  - Fix: inserted `flow-l01-007-eharvesting-wheat-pre-click`, then drag `农田_点击拖拽镰刀到小麦成熟的农田上` to `农田_小麦成熟的农田`.

- `flow-l01-008-eharvesting-wheat-other`
  - Before: directly dragged wheat seed again.
  - Problem: seed bar may have closed after harvest.
  - Fix: inserted a second `种植前：点击农田` pre-click.

### Simple Multi-Step Click Chains

- `flow-l03-002-eorder-task-1` / `flow-l03-004-eorder-task-2`
  - Before: clicked `订单_订单可以交付`, which is a state/list template.
  - Fix: click `订单_交付订单` as the executable action.

- `flow-l02-008-eguide-givegift`
  - Before: only clicked `礼物_赠送礼物`.
  - Fix: expanded into `礼物_赠送礼物 -> 礼物_选择礼物 -> 礼物_确定赠送的礼物`.
  - Remaining risk: `礼物_选择礼物` bbox is low-confidence because it covers multiple gifts/blank area.

- `flow-l02-009-esleep`
  - Before: only clicked `休息_休息到明天`.
  - Fix: expanded into `休息_休息到明天 -> 休息_确定休息`.

- Shop purchase patterns
  - Before: a node could click `商店_点击要购买的商品` without confirmation.
  - Fix: when both templates are present, expand into `商店_点击要购买的商品 -> 商店_确认购买`.

### COCO Data Fixes

- `docs/ok_template_screenshots/ok_templates/coco_annotations.json`
  - `1.png` metadata height fixed from `1032` to `1080`.
  - `关闭公告` bbox moved from `[1735, 59, 94, 88]` to `[1810, 20, 90, 90]`.

### Production / Product Placeholders

- Production/Product nodes that only had task-complete or speed-up templates are now disabled placeholders.
  - Before: several nodes could use `加速_点击正在建造的建筑` or task reward labels as if they were production actions.
  - Problem: this skipped the real automation chain: open building, choose product, drag/place into slot, wait/speed up, collect, then claim reward.
  - Fix: generated nodes are disabled with `confidence: low` until operation-level screenshots are supplied.

### Level 1 Planting Speed-Up

- `flow-l01-004-eguide-farm-1-jumpstep-farm-target`
  - Before: expanded into `加速_点击正在建造的建筑 -> 加速_点击加速 -> 加速_确定加速建造建筑`.
  - Problem: `77.png` is a tent/building speed-up screen; the first bbox targets a building/construction object area, not a farm planting timer.
  - Fix: changed the first step to click a non-empty farm tile: `农田_点击小麦成熟的农田`, then continue with `加速_点击加速 -> 加速_确定加速建造建筑`.
  - Remaining risk: current non-empty farm template is mature wheat; a dedicated planting-countdown tile would be more accurate.

## Confirmed Issues To Fix Next

### Preflight

- `delete_save_flowchart.json`
  - Current state: screenshot -> branch on `删除存档` visibility -> click settings if needed -> click delete -> confirm -> screenshot.
  - Remaining risk: if the settings panel animates slowly, the runtime executor should retry or wait on `删除存档` before the click.

### Level 2 Build / Production

- `flow-l02-001-eguide-mill-1`
  - Problem: only clicks `磨坊_修复`, which is closer to a task/jump entry than a complete repair chain.
  - Suggested fix: split into task jump, click mill ruin, click repair, confirm/build, optional speedup/complete.

- `flow-l02-002-eproduction-flour-1`
  - Current good part: drag `磨坊_点击拖拽面粉到磨坊的栏位上` to `磨坊_磨坊的栏位`.
  - Missing: explicit open/enter mill production UI before drag, and completion/speedup/collect after drag.

- `flow-l02-003-eguide-bakery-1`
  - Problem: uses generic `建造_点击选择建筑`; `建造_确认建造` is only visual metadata, not an action node.
  - Suggested fix: use bakery-specific repair templates or at least split select building and confirm building into separate action nodes.

- `flow-l02-004-eproduction-bread-1`
  - Current state: disabled placeholder.
  - Suggested fix: add bread production templates: open bakery, drag bread product to slot, finish/collect, then claim task reward.

### Generic Build / Production Fallbacks

- Many `Build` nodes use only `建造_点击选择建筑`.
  - Problem: this does not confirm construction and may not target the intended building.
  - Suggested fix: do not treat multi-template fallbacks as a single click. Expand them into ordered action nodes or mark them disabled until a building-specific chain exists.

- Many `Production` / `Product` nodes are disabled placeholders.
  - Reason: generic speed-up and task-complete labels are not production operations.
  - Suggested fix: add product-specific templates and keep each product as a subflow when the chain repeats.

## Template Confidence Design

The audit now treats template confidence as a property of the flow node, not just
the COCO label:

- `1.0`: executable template chain is semantically aligned with the node.
- `0.8`: template exists but is semantically generic or incomplete, for example `建造_点击选择建筑` for a specific building repair.
- `0.6`: template is executable but bbox/content is low-confidence, for example `礼物_选择礼物` covering multiple gifts.
- `0.0-0.5`: missing template, disabled placeholder, or action uses a state-only template as a click target.

Rules implemented by `scripts/audit_template_annotations.py`:

- Structural checks: missing image, invalid bbox, out-of-bounds bbox, extreme aspect ratio, over-large/over-small bbox.
- Label risk checks: known low-confidence labels such as `礼物_选择礼物`, `订单_订单可以交付`, `活动_签到`, fishing upgrade buttons.
- Flow semantic checks:
  - `Build` + `建造_点击选择建筑` is low-confidence because it lacks confirmation and building-specific repair steps.
  - `Production` / `Product` + `加速_点击正在建造的建筑` is low-confidence because it is not a real production operation.
  - state-like labels such as `完成/可以/已/空农田/成熟的农田` are suspicious when used as a direct click action.

The generated reports are:

- `_work/template_audit/annotation_audit.md`
- `_work/template_audit/flow_template_confidence.md`
- `_work/template_audit/annotation_audit.json`
- `_work/template_audit/flow_template_confidence.json`

### Level 5-10 Semantic Mismatches

- `flow-l05-003-eguide-adventureflag-1`
  - Problem: repair adventure camp uses `冒险_点击开始冒险`.
  - Suggested fix: split repair camp from start-adventure action.

- `flow-l08-002-eguide-wishingpool-1`
  - Problem: repair wishing pool uses `许愿_点击许愿1次`.
  - Suggested fix: use repair/build templates for `EGuide_WishingPool_1`; reserve wishing action for `EGuide_WishingPool_2`.

- `flow-l10-001-eguide-gymnasium-1`
  - Problem: repair gymnasium uses `运动会_开始比赛`.
  - Suggested fix: use gym repair templates; reserve start-match for the next gameplay event.

## Generated Audit Artifacts

- `_work/template_audit/annotation_audit.md`
- `_work/template_audit/contact_sheets/runtime_assets_01.jpg`
- `_work/template_audit/contact_sheets/runtime_assets_02.jpg`
- `_work/template_audit/contact_sheets/runtime_assets_03.jpg`
- `_work/template_audit/contact_sheets/runtime_assets_04.jpg`
- `_work/template_audit/contact_sheets/runtime_assets_05.jpg`
