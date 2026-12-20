---
name: 同据工作台
description: 从现有 v0.1.2 源码提取的紧凑本地材料核对界面
colors:
  canvas: "#ffffff"
  surface: "#ffffff"
  sidebar: "#fafafa"
  panel: "#f7f7f7"
  soft: "#f2f2f2"
  soft-2: "#ebebeb"
  line: "#e5e5e5"
  line-dark: "#d4d4d4"
  ink: "#171717"
  ink-2: "#333333"
  muted: "#666666"
  faint: "#707070"
  blue: "#0068d9"
  blue-deep: "#0058b7"
  blue-soft: "#edf5ff"
  black: "#171717"
  on-black: "#ffffff"
  black-hover: "#333333"
  teal: "#16734a"
  teal-soft: "#edf7f0"
  danger: "#b3261e"
  danger-soft: "#fff0ef"
  amber: "#845000"
  amber-soft: "#fff5df"
  dark-canvas: "#111111"
  dark-surface: "#111111"
  dark-sidebar: "#151515"
  dark-panel: "#191919"
  dark-soft: "#222222"
  dark-soft-2: "#2b2b2b"
  dark-line: "#303030"
  dark-line-dark: "#484848"
  dark-ink: "#ededed"
  dark-ink-2: "#d4d4d4"
  dark-muted: "#a8a8a8"
  dark-faint: "#999999"
  dark-blue: "#82b6ff"
  dark-blue-deep: "#a8cbff"
  dark-blue-soft: "#192d48"
  dark-black: "#ededed"
  dark-on-black: "#171717"
  dark-black-hover: "#ffffff"
  dark-teal: "#83d2a1"
  dark-teal-soft: "#153225"
  dark-danger: "#ffaaa3"
  dark-danger-soft: "#3d211e"
  dark-amber: "#ebc17d"
  dark-amber-soft: "#382c16"
typography:
  title:
    fontFamily: "'Segoe UI Variable','Segoe UI','Microsoft YaHei UI','Microsoft YaHei',sans-serif"
    fontSize: "22px"
    fontWeight: 650
    lineHeight: 1.5
    letterSpacing: "0"
  evidence:
    fontFamily: "'Segoe UI Variable','Segoe UI','Microsoft YaHei UI','Microsoft YaHei',sans-serif"
    fontSize: "18px"
    fontWeight: 550
    lineHeight: 1.6
  body:
    fontFamily: "'Segoe UI Variable','Segoe UI','Microsoft YaHei UI','Microsoft YaHei',sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "'Segoe UI Variable','Segoe UI','Microsoft YaHei UI','Microsoft YaHei',sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.6
  meta:
    fontFamily: "'Segoe UI Variable','Segoe UI','Microsoft YaHei UI','Microsoft YaHei',sans-serif"
    fontSize: "11px"
    fontWeight: 400
    lineHeight: 1.6
rounded:
  control: "6px"
  panel: "8px"
spacing:
  space-1: "4px"
  space-2: "8px"
  space-3: "12px"
  space-4: "16px"
  space-6: "24px"
components:
  button-primary:
    backgroundColor: "{colors.black}"
    textColor: "{colors.on-black}"
    rounded: "{rounded.control}"
    padding: "6px 12px"
    height: "34px"
  button-primary-hover:
    backgroundColor: "{colors.black-hover}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "6px 12px"
    height: "34px"
  input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "7px 10px"
  evidence-container:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink-2}"
    rounded: "{rounded.control}"
    padding: "14px"
---

# Design System: 同据工作台

## Overview

**Creative North Star: “以证据为中心的紧凑工作台”**

这里记录同据现有工作台的视觉系统。灰阶背景、普通任务按钮、清楚的材料行和原文证据承担界面主体；AI 是核对工具栏中的一个动作。它延续已确认的中性产品身份，本次不建立新的品牌世界。

依据为 `web/styles.css`、`web/index.html`、`web/app.js` 和 [当前实现契约](design-specs/design-spec-workbench.md)。主参考是 Geist 的控件层级与 Entity 文件行，补充参考是 Fluent 的任务工具栏分组；这些是设计适配依据，当前源码才是本文件的提取依据。

**Key Characteristics:**

- 普通控件与文字信息优先，证据及人工复核构成主要阅读区域。
- 明暗主题以同名语义角色切换；前置令牌的 `dark-` 条目对应深色覆盖值。
- 控件紧凑、边界克制，动态效果用于反馈状态。

## Colors

### Primary

`blue` 系列用于链接、焦点、当前差异选择和 AI 来源文字；普通主要按钮使用 `black/on-black` 对。深色主题中的 `black` 是沿用源码的角色名，实际为浅色按钮底，不能把它理解为固定黑色。

### Neutral

`canvas/surface` 承担页面和内容，`sidebar/panel` 区分导航及辅助分区，`soft/soft-2` 承担悬停和选中层。边框取 `line/line-dark`，正文、次级与辅助文字依次取 `ink/ink-2/muted/faint`。深色主题覆盖全部角色，不能只反转页面背景。

### Semantic states

`teal` 用于连接和保存成功，`amber` 用于待确认、部分覆盖和提示，`danger` 用于确认需修改和危险动作；对应的 `-soft` 色用于状态背景。状态同时保留文字，不以颜色独自传达结果。

**The Role Pair Rule.** 前置令牌为规范值；组件按语义角色引用，明暗主题成对替换背景与文字。

## Typography

使用本机系统无衬线字体，中文回退到微软雅黑。不加载远程字体，也不把 Geist 商用字体或等宽英文当成中文界面的装饰。

项目标题使用 `title`；证据主值使用 `evidence`；正文、文件名和普通动作主要使用 `body`；辅助说明使用 `label`；来源、版本等元信息使用 `meta`。普通按钮字重为 500，分区标题为 600。详情标题（18px、600）与项目标题形成层级，窄屏项目标题缩到 20px，详情标题为 17px。

数字比较使用 `font-variant-numeric:tabular-nums`。说明与原文可使用更松的行高（1.9）；详情说明最大行宽为 75ch。功能性辅助文字最低为 11px，此值是本项目质量约束，不代表 WCAG 存在统一字号下限。

## Layout

桌面应用采用侧栏和主工作区，展开侧栏为 208px，折叠为 60px；侧栏不做逐帧宽度动画。工作区最大宽度为 1660px，内边距为 24px；顶部栏高 48px。空间节奏取前置的 4/8/12/16/24 阶梯。

主区域依次为项目标题、任务工具栏、可展开材料、文字核对摘要、差异与复核。已有分析的材料组在切换进入时收起材料列表，添加材料时展开。无分析的组展开导入区域。摘要是普通文字及覆盖详情，不使用指标卡。

结果工作区在桌面为 220px 差异列表与自适应详情两栏，差异列表独立滚动；证据内部是等宽双列，多份证据继续向下排列。文件名与位置在上，主值独立占下一行左对齐，避免长文件名挤碎金额。

- 1100px 及以下：差异栏为 195px，证据改为单列，部分次要帮助文字隐藏。
- 900px 及以下：侧栏为 180px（折叠状态仍为 60px），工作区边距为 16px，差异栏为 175px，筛选换行。
- 700px 及以下：侧栏成为顶部项目导航，项目可横向浏览；结果为上方差异列表、下方证据与复核。差异列表最大高 240px，证据单列；顶部栏高 42px。
- 长项目名允许换行，侧栏项目名最多两行；长文件名与原文允许断行。保持主值的阅读完整性；避免整页横向溢出。

## Elevation & Depth

普通工作区通过背景色与单层边界分组，不为常驻面板添加投影。菜单、原生对话框和消息提示使用投影表示覆盖关系，覆盖层自身不再叠加描边。精确投影、遮罩与动效记录在 `.impeccable/design.json`。

**The Work Surface Rule.** 常驻内容使用清楚边界，浮层使用覆盖层次，不把每段内容包装成悬浮卡片。

## Shapes

普通按钮、输入、材料导入区和证据容器采用轻微圆角（control）；结果工作区及覆盖层采用 panel 圆角。菜单条目与状态标签局部使用小圆角（4px），不把局部值升级为新增全局令牌。导航连接点和真实任务 spinner 可以保留圆形；禁止恢复巨型圆形 AI 操作、装饰轨道或环形主视觉。

## Components

### Buttons

主要动作采用中性实底，次要动作采用表面色与描边，圆角均为 control。普通按钮默认最小高 34px，人工复核按钮为 32px；窄屏任务按钮最小高 38px。AI 辅助核对与规则核对同处工具栏，以颜色和顺序区分优先级，不放大为独立视觉装置。

按钮悬停与按下使用背景变化；禁用态透明度为 .45，禁止重复任务。图标按钮通常为 30px 方形。焦点是可见的双像素强调色轮廓，按钮的 focus-visible 外偏移为 3px；输入焦点外偏移为 1px。

### Task toolbar and materials

工具栏按导入、两种核对、导出分组，组间以细分隔线表达任务关系。材料使用原生 details 折叠，展示文件名、类型与提取元信息；删除组位于页尾危险动作区。无材料时导入区最小高 96px，已有材料时缩到 48px。

### Finding list and evidence

差异行保留字段、比较值、状态和来源。当前选择使用强调色浅底。详情先解释线索，再展示每份材料的原文、定位和来源，随后提供备注与人工复核动作。内容不足、没有筛选匹配、停止、部分完成及失败使用明确文字，不伪装为完成。

### Inputs and overlays

搜索、筛选与备注使用表面底和较深边框。原文以原生 dialog 展示，保留关闭动作、定位和搜索；提示使用 aria-live 区域。对话框和消息提示入场为短透明度反馈，不增加弹簧或层层进场编排。

### Motion

CSS 反馈为 120ms，缓动为 `cubic-bezier(.16,1,.3,1)`。仅差异选择切换使用 Web Animations API：140ms，透明度从 .75 到 1，快速切换取消上一段；正文始终可见。不增加动画依赖。对话框与 toast 使用 CSS 140ms 透明度反馈；spinner 仅指示真实运行任务（.8s 线性旋转）。

系统偏好减少动态效果时关闭非必要 CSS 动画/过渡，差异切换直接更新。主题与布局即时切换，不动画 grid、width 或面板高度。

## Do's and Don'ts

### Do:

- **Do** 保持当前轻量本机工作台身份，使用同名语义色与系统字体。
- **Do** 将真实差异、引用、覆盖限制及人工复核置于阅读中心。
- **Do** 同时检查普通内容与长标题、多文件、深色、窄屏和减少动态效果。
- **Do** 区分源码规则、当前电脑浏览器证据与未验证设备。

### Don't:

- **Don't** 恢复巨型圆形 AI 按钮、装饰轨道、四张指标卡或营销 hero。
- **Don't** 复制参考站商标、专属字体或未经接入的 React 组件代码。
- **Don't** 为视觉节奏增加持续装饰动效、悬停位移或布局宽度动画。
- **Don't** 将本机浏览器验收宣称为真实手机实测、核对准确率或完整无障碍认证。

