# ok-NIKKE

ok-NIKKE 是基于 [ok-script](https://github.com/vb2250158/ok-script) 的 NIKKE 自动化项目仓库。
本仓库保留 ok-script 框架作为底座，并用于放置 NIKKE 专用的行为树、模板和启动脚本。

## ok-script 底座

* ok-script 是基于图像识别技术, 纯Python实现的, 支持Windows窗口和模拟器的自动化测试框架。
* 框架包含UI, 截图, 输入, 设备控制, OCR, 模板匹配, 框框Debug浮层, 基于Github Action的测试, 打包, 升级/降级。
* 基于开发一个工业级的自动化软件仅需几百行代码。

## 优势

1. 纯Python实现, 免费开源, 依赖库均为开源方案
2. 支持pip install任何第三方库, 可以方便整合yolo等框架
3. 一套代码即可支持Windows安卓模拟器/ADB连接的虚拟机, Windows客户端游戏
4. 自适应分辨率
5. 使用coco管理图片匹配素材, 仅需一个分辨率下的截图就, 支持不同分辨率自适应
6. 可打包离线/在线安装setup.exe, 支持通过Pip/Git国内镜像在线增量更新. 在线安装包仅3M
7. 支持Github Action一键构建
8. 支持多语言国际化

## [使用基于ok-script的按键精灵, 快速学习和开始](https://github.com/ok-oldking/ok-py)

**API列表, 脚本录制**
![image_scripting](docs/ok_py/image_scripting.png)

**支持多种截图以及交互方式**
![image_screenshot](docs/ok_py/image_capture.png)

**标注管理 (Template Matching)**
![image_template](docs/ok_py/image_template.png)
![image_markup](docs/ok_py/image_markup.png)

### 使用 推荐使用Python 3.12

* 在你的项目中通过pip依赖使用
```commandline
pip install ok-script
```

* 编译国际化文件
```commandline
compile_i18n.cmd
```

## 与主分支的关系

本仓库基于 `ok-oldking/ok-script:master` 扩展，主分支原有能力仍然保留：

* Windows 窗口、安卓模拟器和 ADB 设备自动化
* 截图、输入、设备控制、OCR、模板匹配和 Debug 浮层
* COCO 标注素材管理和多分辨率模板匹配
* PySide GUI、任务列表、配置项、日志和测试框架
* 国际化、打包、在线更新和 GitHub Action 构建流程

本分支的重点不是重写主分支，而是在这些基础上增加“可视化流程编排”：把原来散在 Python 代码、模板名和人工说明里的自动化步骤，整理成可以在 GUI 中查看、编辑、运行和调试的流程图与行为树。

## 本分支新增：可视化流程

可视化流程用于描述“识别当前界面 -> 判断可执行动作 -> 点击/拖拽/等待 -> 继续分流”的 UI 自动化过程。它面向模板驱动的自动化项目，尤其适合流程长、分支多、需要频繁调整素材和点击路线的场景。

主要能力：

* 在 GUI 左侧新增 `可视化流程` 页面，统一管理流程图和行为树 JSON。
* 流程图文件默认放在 `ok_tasks/flows/*.json`，行为树文件默认放在 `ok_tasks/trees/*.json`。
* 中间节点画布支持平移、缩放、选中、连线展示、自动布局和运行状态高亮。
* 右侧属性面板支持编辑节点名称、类型、备注、参数、模板引用和子流程引用。
* 节点可以直接复用 ok-script 的模板匹配、相对点击、拖拽、截图诊断和界面识别能力。
* 运行时会把 `running`、`success`、`failure`、`error`、`skipped` 等状态回传到编辑器，方便定位卡住的节点。
* 流程图支持子流程、运行前守卫和配置开关，便于把大流程拆成可维护的小流程。
* 行为树继续适合表达 selector、sequence、retry、timeout、repeat_until 等决策结构。

典型使用方式：

1. 先用原有 Templates/COCO 流程维护截图模板和标注。
2. 在 `可视化流程` 页面中新建或打开流程图/行为树。
3. 用节点引用已有模板，组合点击、拖拽、等待、截图和界面识别动作。
4. 保存后刷新任务列表；`visibleInTaskList` 未关闭的流程会像普通一次性任务一样运行。
5. 运行时观察节点高亮、任务日志和截图预览，再回到图上调整分支或参数。

## 流程图和行为树

可视化流程包含两种互补的执行模型：

* 流程图适合表达主线步骤、分支跳转、子流程复用和运行前守卫。它更接近“自动化流程图”，适合把长流程拆成多个可维护的小图。
* 行为树适合表达 selector、sequence、retry、timeout、repeat_until 等决策结构。它更接近“当前界面可做什么就做什么”的响应式判断。

两者都以 JSON 保存，都可以在 `可视化流程` 页面中查看、编辑、刷新和运行，也可以互相引用：流程图节点可以运行行为树，行为树节点也可以运行流程图。

默认目录：

```text
ok_tasks/flows/*.json
ok_tasks/trees/*.json
```

程序启动后，每个合法 JSON 会被加载为一个普通的一次性任务；也可以通过 `visibleInTaskList` 隐藏只作为子流程/子树复用的文件。内置行为树节点包括：

* `selector` / `sequence`
* `repeat_until` / `retry` / `timeout`
* `condition` / `action`
* `wait` / `screenshot`

内置条件和动作覆盖常见图像自动化流程，例如模板可见判断、界面识别、点击模板、相对坐标点击、相对坐标拖拽、拖拽模板到指定位置和截图诊断。项目也可以通过 `behavior_tree.registry` 注册自己的 condition/action。

详细说明：

* [行为树任务文档](docs/behavior_tree_tasks.md)
* [行为树 JSON 示例](docs/examples/behavior_tree_task.json)

## 文档和示例代码

* [游戏自动化入门](docs/intro_to_automation/README.md)
  - [1、基本原理：计算机如何“玩”游戏](docs/intro_to_automation/README.md#一基本原理计算机如何玩游戏)
    - [核心循环：三步走](docs/intro_to_automation/README.md#核心循环三步走)
    - [图像分析：从像素到决策](docs/intro_to_automation/README.md#图像分析从像素到决策)
        - [传统图色算法 (OpenCV 库)](docs/intro_to_automation/README.md#1-传统图色算法-opencv-库)
        - [神经网络推理 (Inference)](docs/intro_to_automation/README.md#2-神经网络推理-inference)
    - [2、编程语言选择](docs/intro_to_automation/README.md#二编程语言选择)
        - [常用库概览](docs/intro_to_automation/README.md#常用库概览)
    - [3、开发工具](docs/intro_to_automation/README.md#三开发工具)
* [快速开始](docs/quick_start/README.md)
* [API文档](docs/api_doc/README.md)
  - [Box](docs/api_doc/README.md#box)
  - [BaseTask](docs/api_doc/README.md#basetask)
    - [截图 (Screenshot)](docs/api_doc/README.md#截图-screenshot)
    - [输入 (Input)](docs/api_doc/README.md#输入-input)
    - [OCR](docs/api_doc/README.md#ocr)
    - [找图 (Image finding)](docs/api_doc/README.md#找图-image-finding)
* [进阶使用](docs/after_quick_start/README.md)
  - [1. 模板匹配 (Template Matching)](docs/after_quick_start/README.md#1-模板匹配-template-matching)
  - [2. 多语言国际化 (i18n)](docs/after_quick_start/README.md#2-多语言国际化-i18n)
  - [3. 自动化测试](docs/after_quick_start/README.md#3-自动化测试)
  - [4. 使用 GitHub Action 自动化打包与发布](docs/after_quick_start/README.md#4-使用-github-action-自动化打包与发布)
* [流程图和行为树](docs/behavior_tree_tasks.md)
  - [JSON结构](docs/behavior_tree_tasks.md#json-结构)
  - [内置注册项](docs/behavior_tree_tasks.md#内置注册项)
  - [可视化编辑](docs/behavior_tree_tasks.md#可视化编辑)
  - [行为树 JSON 示例](docs/examples/behavior_tree_task.json)
* 开发者群: 938132715
* pip [https://pypi.org/project/ok-script](https://pypi.org/project/ok-script)


## 使用ok-script的项目：

* 鸣潮 [https://github.com/ok-oldking/ok-wuthering-wave](https://github.com/ok-oldking/ok-wuthering-waves)
* 原神(不在维护,
  但是后台过剧情可用) [https://github.com/ok-oldking/ok-genshin-impact](https://github.com/ok-oldking/ok-genshin-impact)
* 少前2 [https://github.com/ok-oldking/ok-gf2](https://github.com/ok-oldking/ok-gf2)
* 星铁 [https://github.com/Shasnow/ok-starrailassistant](https://github.com/Shasnow/ok-starrailassistant)
* 星痕共鸣 [https://github.com/Sanheiii/ok-star-resonance](https://github.com/Sanheiii/ok-star-resonance)
* 二重螺旋 [https://github.com/BnanZ0/ok-duet-night-abyss](https://github.com/BnanZ0/ok-duet-night-abyss)
* 白荆回廊(停止更新) [https://github.com/ok-oldking/ok-baijing](https://github.com/ok-oldking/ok-baijing)
* 终末地 [https://github.com/AliceJump/ok-end-field](https://github.com/AliceJump/ok-end-field)
* 异环 [https://github.com/BnanZ0/ok-nte](https://github.com/BnanZ0/ok-nte)
