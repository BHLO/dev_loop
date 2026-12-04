# dev-loop 使用手册

面向使用者，不解释内部实现。想看某个规定的理由，去 `references/` 下对应的手册。

- 版本：1.16.0
- 适用：任何 git 仓库里的功能开发、bug 修复、代码审查
- 依赖：Python 3.9+、git（无需联网，报告不依赖 CDN）

---

## 1. 装好就能用

把整个目录放到 `~/.workbuddy/skills/dev-loop`（或任意位置），命令统一用：

```bash
DL=~/.workbuddy/skills/dev-loop/scripts/devloop.py
python $DL --version        # devloop 1.16.0
```

首次进项目，先扫一次画像（后面所有阶段都读它）：

```bash
cd <你的项目>
python $DL scan --root .
```

可选：装提交钩子（防止绕过工具直接 commit，改了清单没重新确认）：

```bash
python $DL install-hook --root .
```

---

## 2. 五分钟跑一轮

以「退款支持部分退款」为例。**每一步都要停下来等用户确认**，下面的 `--note` 写的是用户原话，不是你的总结。

```bash
# S0 需求澄清：生成问答表骨架，然后用弹窗把四类问题问完，答案填进表
python $DL stage --root . --stage S0
python $DL check --root . --stage S0            # 改稿时反复自检，不登记
python $DL gate  --root . --stage S0 --files src/api/refund.py --doc .devloop/S0-需求澄清.md
# 把 看板-S0.html 给用户看 → 用户确认后：
python $DL gate  --root . --stage S0 --approve --note "需求和约束 K1-K4 都确认，按这个做"
# 确认原话必须提到「约束」或 K 编号；确认后约束即冻结

# S1 影响面与方案：先生成素材，再写方案（评价维度+候选打分、约束核对、架构图、改造清单）
python $DL stage --root . --stage S1 --base HEAD
python $DL gate  --root . --stage S1 --files a.py,b.vue --doc .devloop/S1-影响面与方案.md
python $DL gate  --root . --stage S1 --approve --note "按 B 方案来，四个文件都改"

# S2 实现：先写失败测试留红色输出，再实现到绿，最后出《用户验收单》
python $DL split --root . --max 3 --check        # 能拆就并行（见 §5）
python $DL stage --root . --stage S2 --base HEAD # 把 S0 验收标准抄进映射表
# ... 改代码、填红绿证据、跑 split --verify --cmd "..." ...
python $DL verify --root . --cmd "python -m pytest -q"   # 必须有「通过」的验证报告
python $DL gate  --root . --stage S2 --files a.py,b.vue --doc .devloop/S2-实现.md
python $DL gate  --root . --stage S2 --approve --note "验收单看了，AC3 我自己测，其余通过"

# S3 审计：一条命令出对账、质量、盲区、UI
python $DL stage --root . --stage S3 --base HEAD
python $DL gate  --root . --stage S3 --approve --note "越界那个是测试文件，没问题"

# S4-S6 按需：文档同步 / 健康检查 / 缺陷定位
python $DL stage --root . --stage S4
python $DL gate  --root . --stage S4 --skip --note "本次无文档变更"
python $DL gate  --root . --stage S5 --skip --note "本轮不做全量体检"
python $DL gate  --root . --stage S6 --skip --note "无缺陷"

# S7 提交：出清单 → 用户过目 → 才执行
python $DL verify --root . --cmd "python -m unittest discover -s tests"
python $DL commit --root . --message "feat: 支持部分退款" --bump minor
python $DL commit --root . --message "feat: 支持部分退款" \
  --apply --rollback "revert 本提交；迁移 0031 执行 DOWN" --tag v1.2.0 --push
```

每步的产物都在 `.devloop/`，`gate` 会自动生成 `看板.html` 和 `看板-<阶段>.html`——**给用户看页面，不要贴 Markdown 源码**。

---

## 3. 六种常见场景

### 3.1 新需求 / 需求变更

从 S0 开始。已经是第二轮就先重置：

```bash
python $DL state --root . --round "退款支持部分退款"
```

`--round` 会把上一轮产物归档到 `.devloop/归档/第NN轮/`，并清空全部确认记录。

### 3.2 只想做提交前审查

跳过前面，直接进 S3：

```bash
python $DL stage --root . --stage S3 --base HEAD
python $DL report --root .          # 生成看板
```

S3 会按 S1 清单对账；没有清单时退回用 `gate --files` 记录过的文件集合。

### 3.3 线上报错要定位

```bash
python $DL stage --root . --stage S6 --log error.log
```

它会把栈帧映射到 `文件:行`；报告要求「现象 → 根因 → 证据 → 修复 → 回归」，缺根因不收。

### 3.4 只检查前端 UI

```bash
python $DL ui --root .                       # 查本次改动的文件
python $DL ui --root . --files web/src/A.vue # 指定文件
```

P0（紫蓝渐变、`transition: all`、图片无 alt）返回 1，必须先改。

### 3.5 换个会话接手

```bash
python $DL resume              # 在项目里（子目录也行）：自动认当前项目
python $DL resume --all        # 记不清是哪个：列出全部
python $DL resume --root "C:\work\shop"   # 直接用路径
```

输出会说清：哪个项目、哪一轮、门禁到哪、停在哪个门、该打开哪一页。
「继续」「好的」不算确认——`gate` 会返回 4，要求先重放报告再确认。

### 3.6 并行实现

```bash
python $DL split --root . --max 3 --check      # 拆车道，校验零冲突
# 同一条消息里同时发起 N 个子代理，prompt 用 S2-并行方案.json 的 dispatch[i].prompt
python $DL split --root . --verify --cmd "npm test"
```

`--verify` 会查：越界、漏改、整条车道没动，并跑一次合并后的全量测试。
子代理必须在 `.devloop/回执/<车道>.md` 交「命令 / 红 / 绿」，否则 S2 门不过。

---

## 4. 命令参考

| 命令 | 用途 | 关键参数 |
|---|---|---|
| `scan` | 项目画像（语言、测试命令、目录） | `--root` |
| `next` | 看下一步该做什么 | `--root` |
| `state` | 阶段状态：设置/开新一轮/加或关未闭环项 | `--set S3`、`--round "需求"`、`--add "C1 \| 文件 \| 动作 \| 理由"`、`--close C1` |
| `stage` | 一条命令跑完某阶段的分析与登记 | `--stage S0..S7`、`--base`、`--files`、`--log` |
| `check` | 只校验报告是否达标，不登记 | `--stage` |
| `gate` | 登记 / 确认 / 退回 / 标记不适用 | `--files`、`--doc`、`--approve`、`--skip`、`--revise`、`--note`、`--show`、`--user-said "用户原话"` |
| `report` | 渲染看板 | `--focus S1`（单阶段）、`--history` |
| `resume` | 跨会话续跑 | `--root`、`--all` |
| `split` | 拆并行车道 / 事后对账 | `--max`、`--check`、`--verify`、`--allow`、`--cmd`、`--timeout` |
| `ui` | 业务前端 UI 检查 | `--files`、`--base` |
| `quality` | 实现质量（只看新增行） | `--base`、`--files` |
| `blind` | 静态盲区（反射/DI/动态路由） | `--base`、`--files` |
| `audit` | 清单与 diff 对账 | `--base`、`--scope code\|docs\|all` |
| `sensitive` | 敏感文件预检 | `--files` |
| `drift` | 文档漂移（文档里写的路径/符号还在不在） | `--changed` |
| `baseline` | 文档基线：记录或复核 | `--files`、`--check` |
| `graph` | 改造清单依赖图 | `--files` |
| `verify` | 跑测试 + 生成自测清单 | `--cmd`、`--timeout`、`--dry-run` |
| `commit` | 出提交清单；`--apply` 才真提交 | `--message`、`--bump`、`--tag`、`--push`、`--rollback "怎么退"` |
| `install-hook` | 装 commit-msg 钩子 | `--root` |

所有命令都支持 `--root`，默认当前目录。

---

## 5. 产物都在 `.devloop/`

```
项目画像.json        状态.json          确认记录.json      确认状态.md
看板.html            看板-<阶段>.html   看板历史/          历史版本/
S0-需求澄清.md       S1-影响面与方案.md  S2-实现.md         S3-变更审计.md
S4-文档同步.md       S5-健康检查.md      S6-缺陷定位.md     S7-提交清单.md
影响面.md            依赖图.md/.mmd      静态盲区.md        实现质量.md
约束基线.json        约束快照（确认时冻结，改它要用户开口）
UI质量.md            敏感文件预检.md     代码对账.md        文档对账.md
文档漂移.md          文档基线.md         基线复核.md        验证报告.md
S1-架构图.svg        回执/               归档/第NN轮/
```

- `.devloop/` 建议加进 `.gitignore`，不要提交
- `看板.html` 与 `看板-<阶段>.html` 是给人看的；`.md` 是源
- `历史版本/` 保留最近 10 份看板快照，回答「上周批的是什么」

---

## 6. 八道门禁速查

| 门 | 必须有 | 会被拒的典型情况 |
|---|---|---|
| S0 | 需求原话、≥4 行问答、约束清单、四列验收 | 答案写「待定/待填」；AC 没反例或只有空话；硬约束被降级 |
| S1 | 评价维度、候选打分、约束核对、架构图、改造清单、成立条件、风险 | 权重不闭合；采纳非最高分；候选缺一类；说复用没写 `文件::函数`；改造点挂不上 AC；跨端没写契约 |
| S2 | 映射表、测试结果、用户验收单、验证报告 | 测试文件不存在；红绿雷同；断言没命中期望值；没跑 verify；验收单漏 AC；未验没写处置 |
| S3 | 漏改 / 越界 / 实现质量 | 手写报告凑不出这三节 |
| S4 | 文档三分类 ≥1 | 只写「建议补充文档」 |
| S5 | 问题清单 | 泛泛建议、无定位 |
| S6 | 根因 + 修复方案 | 跳过证据直接给修复 |
| S7 | 提交清单 + 回滚方式 | 没给用户过目就 `--apply`；有验收链却没写 `--rollback`；AC 未通过且未接受 |

**阶段不能跳**：`gate` 和 `state` 都会检查前置阶段；报告确认后被改过，指纹失效，要重新登记。
确认记录被手改（`pending→approved`）会对不上确认凭证，进入下一阶段时被拒。

---

## 7. 规则与检查（详细在 references/）

| 内容 | 文件 |
|---|---|
| 业务前端 UI 规范、起步模板 | `references/ui-quality.md` |
| 报告页样式八条 | `references/ui-rules.md` |
| 实现质量分级（12 条） | `references/quality-rules.md` |
| 敏感文件清单与分级 | `references/sensitive-files.md` |
| 影响面判定规则 | `references/impact-rules.md` |
| 并行拆活与派发纪律 | `references/parallel-playbook.md` |
| 需求追问话术与阶梯 | `references/clarify-playbook.md` |
| 缺陷定位流程 | `references/diagnosis-playbook.md` |
| 各阶段报告样例 | `references/example-output.md` |

业务前端检查 18 条规则、P0 阻断，用 `python $DL ui --help` 或看 `ui-quality.md` 第八节。

---

## 8. 返回码

| 码 | 含义 | 怎么处理 |
|---|---|---|
| 0 | 通过 | — |
| 1 | 检查发现 P0（quality / ui） | 改完再跑 |
| 2 | 报告不合格、必填缺失 | 按提示补小节，`check` 反复验 |
| 3 | 阶段链未确认 / 报告被改过 / 并行不成立 / 高危敏感 | 回到对应阶段重新登记或确认 |
| 4 | 薄原话不算确认 / 中危敏感待确认 | 重放报告，问到有内容的答复 |

---

## 9. 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `gate` 说报告不达标 | 缺小节、条目不够、架构图不是 mermaid | 按逐条提示补；`check` 反复验不产生登记 |
| 「在你确认之后又被改过」 | 确认后改了报告，指纹对不上 | 重新 `gate` 登记，再给用户看一遍 |
| 「只表示往下走」 | 用了「继续/好的/下一步」当确认 | 重放报告，问一句具体的，把答复原话写进 `--note` |
| hook 拒绝提交 | 出清单后改了内容或措辞 | 重新 `commit --message ...` 生成清单，再过目 |
| `verify` 说 NOT RUN | 没检测到测试命令 | `--cmd` 指定，或补项目测试脚本 |
| 测试没跑起来（未安装框架） | 环境问题，不是代码问题 | 先装依赖；`verify` 会区分这两种 |
| 看板图不显示 | 用了不支持的 mermaid 语法 | 只支持 `flowchart/graph`；其余保留源码 |
| 中文文件名对账错乱 | git 转义 | 工具已加 `core.quotepath=false`，旧版本请升级 |
| `resume` 说没记录过项目 | 项目还没跑过任何命令 | 先 `state --root . --round "..."` 或任意 `gate` |
| `split` 只出 1 条车道 | 文件互相引用，拆开必打架 | 就串行做，别硬并行 |
| `split --verify` 报「计划已变」 | 清单加了文件但没重算车道 | 重跑 `split --max 3 --check` |

---

## 10. 边界：它不做什么

- 不替你决定需求，也不替你点头（「继续」不算确认）
- 不改你没让它改的文件；越界会列出来，但要你判断
- 不做全量代码审查，只看本次新增行
- 不替代人看界面：`ui` 查不出「配色是否和谐、留白是否舒服、文案是否得体」
- 不自动并代码：并行只是拆活与对账，合并在工作区自然完成
- 静态分析看不见反射、DI、动态路由、跨服务调用——这些必须人工确认

---

## 11. 升级

```bash
python $DL --version
```

升级包解压覆盖即可，`.devloop/` 里的历史会自动迁移（旧英文产物名 → 中文名，旧确认记录 schema 自动后移）。

> 1.17.0 起：旧确认记录没有确认凭证，进入下一阶段时会被要求**重新让用户确认一次**；
> 旧项目也没有约束基线，做 S1 前需要重新确认一次 S0。
`SKILL.md` 末尾有版本变更摘要，`CHANGELOG.md` 有完整记录。
