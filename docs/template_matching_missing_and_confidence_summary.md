# Template Matching Missing And Confidence Summary

## Current Disabled Placeholders

The generated flow now disables nodes that do not have a real operation-level
template chain. These are intentionally not clickable until the missing
screenshots/COCO boxes are supplied.

- `flow-l02-004-eproduction-bread-1` Level 2 `EProduction_Bread_1`: bread production.
- `flow-l04-002-eproduction-fishfeed-1` Level 4 `EProduction_FishFeed_1`: fish feed production.
- `flow-l04-004-eproduction-fish-1` Level 4 `EProduction_Fish_1`: fish farming.
- `flow-l05-002-eproduction-oil-1` Level 5 `EProduction_Oil_1`: oil production.
- `flow-l06-001-eproduction-tofu-1` Level 6 `EProduction_Tofu_1`: tofu production.
- `flow-l07-001-evilforces-1` Level 7 `EvilForces_1`: no mapped template yet.
- `flow-l07-004-eproduction-catcake-1` Level 7 `EProduction_CatCake_1`: cat cake production.
- `flow-l08-006-eproduction-sugar-1` Level 8 `EProduction_Sugar_1`: sugar production.
- `flow-l09-001-eproduction-biscuit-1` Level 9 `EProduction_Biscuit_1`: biscuit production.
- `flow-l10-006-eproduction-popsicle-1` Level 10 `EProduction_Popsicle_1`: popsicle production.
- `flow-l11-004-eproduction-applejuice-1` Level 11 `EProduction_AppleJuice_1`: apple juice production.
- `flow-l12-001-eproduction-caviar-1` Level 12 `EProduction_Caviar_1`: caviar production.
- `flow-l13-001-eproduction-watertofu-1` Level 13 `EProduction_WaterTofu_1`: water tofu production.
- `flow-l14-004-eproduction-frenchfries-1` Level 14 `EProduction_FrenchFries_1`: fries production.
- `flow-l15-002-eproduction-fisheggroll-1` Level 15 `EProduction_FishEggRoll_1`: fish egg roll production.
- `flow-l16-001-eproduction-soybeanmilk-1` Level 16 `EProduction_SoybeanMilk_1`: apple jam/soybean milk row needs source data review.
- `flow-l17-004-eproduction-cake-1` Level 17 `EProduction_Cake_1`: chiffon cake production.
- `flow-l18-001-eproduction-pearjuice-1` Level 18 `EProduction_PearJuice_1`: pear juice production.
- `flow-l19-001-eproduction-potatocake-1` Level 19 `EProduction_PotatoCake_1`: potato cake production.
- `flow-l20-004-eproduction-milk-1` Level 20 `EProduction_Milk_1`: milk production.
- `flow-l21-001-product-eggtarts` Level 21 `Product_EggTarts`: egg tart production.
- `flow-l22-001-eproduction-cereals-1` Level 22 `EProduction_Cereals_1`: cereal production.
- `flow-l23-001-product-frieddoughsticks` Level 23 `Product_FriedDoughSticks`: fried dough stick production.
- `flow-l24-002-product-riceflour` Level 24 `Product_RiceFlour`: rice flour production.
- `flow-l25-004-product-cloudcake` Level 25 `Product_CloudCake`: cloud cake production.
- `flow-l26-001-product-cream` Level 26 `Product_Cream`: cream production.
- `flow-l27-001-product-creamcake` Level 27 `Product_CreamCake`: cream cake production.
- `flow-l28-001-product-brownsugar` Level 28 `Product_BrownSugar`: brown sugar production.
- `flow-l29-001-product-beancandy` Level 29 `Product_BeanCandy`: bean candy production.
- `flow-l30-004-product-beefeed` Level 30 `Product_BeeFeed`: bee feed production.
- `flow-l30-005-product-bees` Level 30 `Product_Bees`: honey/bees production.

For every production/product placeholder, the missing chain is: open the target
building, select the product, drag/place it into a slot, wait/accelerate if the
level demands it, collect/complete, then claim task/order reward when needed.

For `EGuide_Farm_1_JumpStep`, the flow is now executable as:
click a non-empty farm tile -> click the detected speed-up button -> confirm
speed-up. The first step currently uses `农田_点击小麦成熟的农田` as the available
non-empty farm template. If a more accurate planting-timer farm screenshot is
added later, replace this first template with that dedicated label.

## Fixed Annotation Problems

- `关闭公告`
  - File: `1.png`
  - Fixed image metadata height: `1080`.
  - Fixed bbox: `[1810, 20, 90, 90]`.

- `农田_空农田`
  - File: `31.png`
  - Fixed bbox: `[887, 483, 145, 101]`.
  - Reason: old bbox covered the whole 6-tile field; the new bbox targets the highlighted single empty tile.

- `开拓地块_点击废墟地块`
  - File: `manual_open_plot_click.png`.
  - Added from the user-supplied level 1 screenshot.
  - Used before `点击移除废墟按钮`, so level 1 opens the plot/ruin before trying to remove it.

## Low-Confidence Groups Still Requiring Review

- Generic building repair nodes using `建造_点击选择建筑`
  - Missing: building-specific ruin click, repair/confirm, completion or speed-up chain.

- `flow-l02-001-eguide-mill-1`
  - Current template: `磨坊_修复`.
  - Risk: this may be only the task/jump entry, not the full mill repair operation.

- `flow-l02-002-eproduction-flour-1`
  - Current executable part: drag `磨坊_点击拖拽面粉到磨坊的栏位上` to `磨坊_磨坊的栏位`.
  - Missing: explicit open/enter mill production UI before drag, and completion/collect after drag.

- `flow-l01-004-eguide-farm-1-jumpstep-farm-target`
  - Current executable part: click `农田_点击小麦成熟的农田` as a non-empty farm tile.
  - Risk: the current template is mature wheat, not a dedicated planting countdown tile.
  - Needed: a specific non-empty/planting-in-progress farm screenshot if available.

- `礼物_选择礼物`
  - Problem: bbox covers multiple gift items/blank area.
  - Needed: one reliable selectable gift bbox or a subflow that chooses a valid gift by availability.

- `订单_订单可以交付`
  - Safe as condition/state check.
  - Unsafe as click target. Executable order nodes now click `订单_交付订单`.

- Activity/fishing/shop generic page-switch labels
  - Problem: labels are too generic for flow planning.
  - Needed: rename or duplicate into specific labels such as exact page tab / exact button.

## Generated Audit Files

- `_work/template_audit/annotation_audit.md`
- `_work/template_audit/flow_template_confidence.md`
- `_work/template_audit/flow_template_confidence.json`
- `_work/template_audit/contact_sheets/runtime_assets_01.jpg`
- `_work/template_audit/contact_sheets/runtime_assets_02.jpg`
- `_work/template_audit/contact_sheets/runtime_assets_03.jpg`
- `_work/template_audit/contact_sheets/runtime_assets_04.jpg`
- `_work/template_audit/contact_sheets/runtime_assets_05.jpg`

Regenerate with:

```powershell
$py = if (Test-Path .\.venv\Scripts\python.exe) { '.\.venv\Scripts\python.exe' } else { 'python' }
& $py scripts\generate_panghu_level30_flow.py
& $py scripts\audit_template_annotations.py
```
