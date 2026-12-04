#!/usr/bin/env python3
"""验收与选型的实质检查（S0/S1/S2/S3/S7 共用）。

为什么单独一个模块：devloop 原有的门禁只查「小节非空、行数够」，于是
「验收写能跑、路线凑两条、盲区写无」就能全链通过。这里查的是**论证是否成立**：

- S0：验收标准必须可判定（场景 / 期望可观察 / 反例）；用户答案拆成硬约束与优先级
- S1：先定评价维度与权重，再按维度打分，脚本复算加权分，采纳的必须是最高分；
      硬约束一票否决，不参与加权——否则高分会给违规开脱
- S2：测试必须真实存在、红绿证据不雷同、断言必须命中 AC 的期望值；
      《用户验收单》每条 AC 都要上单，用户只统一确认一次
- S3：除了对账 S1 清单，还要对账 S0 硬约束——S1 漏检不能一路继承下去
- S7：有「未通过且未被用户接受」的 AC 就不出提交清单

机器只能保证「按你定的判据算过、算对、结论一致」。判据选得对不对、
用户原话是不是编的，仍然要人看——所以所有「人」的确认都只走阶段门一次。
"""
from __future__ import annotations

import re
from pathlib import Path

HEADING = re.compile(r"^(#{1,6})\s*(.+?)\s*$")
SEP = re.compile(r"^\|[\s:\-|]+\|$")

EMPTY = {"", "-", "—", "无", "待定", "待填", "n/a", "N/A"}
# 这些词不是验收标准，是感觉。带了数字也不算数：「接口能正常返回 200」
# 里的 200 不是断言，只是顺手写的状态码。
VAGUE = ("正常", "可用", "没问题", "能跑", "不报错", "符合预期", "功能正确")
OBSERVABLE = re.compile(r"\d|=|≤|≥|「|`|HTTP|码")
HARD_TYPES = ("禁止", "必须", "范围")
SOFT_TYPES = ("偏好", "建议")
# 明显是否定式的表述：默认按硬约束处理。边界从严，宁可让用户说一句「这条可以商量」
STRONG_NEGATION = re.compile(r"禁止|不许|不准|不得|不能动|不许动|不准动|严禁")

MANUAL_TEST = ("手测", "手工", "人工验证", "人工")
PLACEHOLDER = ("待填", "待补", "todo", "tbd", "（待", "(待")


def filled(body: str) -> bool:
    """这一节是不是真写了内容：只有引用说明或「（待填）」等于没写。"""
    lines = [l.strip() for l in (body or "").splitlines()
             if l.strip() and not l.strip().startswith(">")]
    if not lines:
        return False
    text = " ".join(lines).lower()
    return not any(p in text for p in PLACEHOLDER)


# ------------------------------------------------------------------ 基础解析

def section(text: str, *keys: str) -> str:
    """取标题含关键词的小节正文，到下一个标题为止。"""
    lines = (text or "").splitlines()
    for i, line in enumerate(lines):
        m = HEADING.match(line.strip())
        if m and any(k in m.group(2) for k in keys):
            body = []
            for nxt in lines[i + 1:]:
                if HEADING.match(nxt.strip()):
                    break
                body.append(nxt)
            return "\n".join(body)
    return ""


def table(body: str) -> tuple[list[str], list[list[str]]]:
    """解析小节里的第一张 Markdown 表。"""
    rows = [l.strip() for l in body.splitlines() if l.strip().startswith("|")]
    rows = [r for r in rows if not SEP.match(r)]
    if not rows:
        return [], []
    cells = [[c.strip() for c in r.strip("|").split("|")] for r in rows]
    return cells[0], cells[1:]


def col(header: list[str], *keys: str) -> int | None:
    for i, h in enumerate(header):
        if any(k in h for k in keys):
            return i
    return None


def get(row: list[str], idx: int | None) -> str:
    return row[idx] if idx is not None and idx < len(row) else ""


def ac_rows(s0: str) -> list[dict]:
    header, rows = table(section(s0, "验收标准"))
    out = []
    for r in rows:
        item = {
            "id": get(r, col(header, "编号")) or get(r, 0),
            "scene": get(r, col(header, "场景")),
            "expect": get(r, col(header, "期望")),
            "counter": get(r, col(header, "反例")),
        }
        if re.fullmatch(r"AC\d+", item["id"]):
            out.append(item)
    return out


def constraints(s0: str) -> list[dict]:
    header, rows = table(section(s0, "约束清单"))
    out = []
    for r in rows:
        item = {
            "id": get(r, col(header, "编号")) or get(r, 0),
            "type": get(r, col(header, "类型")),
            "text": get(r, col(header, "内容")),
            "quote": get(r, col(header, "原话")),
            "anchor": get(r, col(header, "锚点")),
        }
        if re.fullmatch(r"K\d+", item["id"]):
            out.append(item)
    return out


# ------------------------------------------------------------------ S0

def check_s0(s0: str, prev_s0: str = "", user_note: str = "") -> list[str]:
    """验收标准可判定 + 约束来源可靠。

    prev_s0 是上一轮已确认的版本：约束的「禁止/偏好」无法从自然语言推断
    （「别再加库了」和「对账表别动」长一样），所以降级只能跟历史比对——
    同一条约束由硬变软而用户原话没变，就是 agent 在悄悄放松边界。
    """
    problems = []
    acs = ac_rows(s0)
    if not acs:
        problems.append("验收标准：没有 AC 行（需要 编号/场景/期望/反例 四列）")
    for a in acs:
        tag = a["id"]
        if not OBSERVABLE.search(a["expect"]):
            problems.append(f"{tag}：期望没有可观察值（数值 / 状态 / 字段 / 错误码）")
        elif any(v in a["expect"] for v in VAGUE) and not re.search(r"=|≤|≥", a["expect"]):
            problems.append(f"{tag}：期望是空话「{a['expect'][:24]}」，要写成 字段=值 的断言")
        if a["counter"].strip() in EMPTY:
            problems.append(f"{tag}：没有反例——写不出「不满足时长什么样」，这条标准就不可判定")
        if a["scene"].strip() in EMPTY:
            problems.append(f"{tag}：没有场景（什么输入、什么操作）")

    prev = {c["id"]: c for c in constraints(prev_s0)} if prev_s0 else {}
    for c in constraints(s0):
        old = prev.get(c["id"])
        # 用户明确要求改这条（点了 K 编号，或原话里提到这条约束）就不算「偷偷降级」
        authorized = _authorizes(c, user_note or "")
        if (old and not authorized and old["type"] in HARD_TYPES and c["type"] in SOFT_TYPES
                and old["quote"].strip() == c["quote"].strip()):
            problems.append(f"{c['id']}：上一轮是「{old['type']}」，这轮变成「{c['type']}」，"
                            "用户原话却没变——约束被降级，必须回 S0 拿到用户的新原话")
        if not c["quote"].strip():
            problems.append(f"{c['id']}：缺用户原话，约束来源不成立")
        soft_ok = authorized and re.search(r"偏好|可商量|可以商量|建议", user_note or "")
        if c["type"] in SOFT_TYPES and not soft_ok and STRONG_NEGATION.search(c["text"] + c["quote"]):
            problems.append(f"{c['id']}：表述是硬性禁止，却标成「{c['type']}」——"
                            "默认按硬约束处理；确实是偏好，请在用户原话里说明可协商")
        if c["type"] and c["type"] not in HARD_TYPES + SOFT_TYPES:
            problems.append(f"{c['id']}：类型只能是 禁止/必须/范围（硬约束）或 偏好/建议（进评分）")
    return problems


# ------------------------------------------------------------------ 约束冻结

FIELD_NAMES = {"type": "类型", "text": "内容", "quote": "用户原话", "anchor": "锚点"}


def _authorizes(item: dict, note: str) -> bool:
    """用户这句话是不是在说这条约束。

    真人不会说「K1 改成偏好」，只会说「对账表也可以动」。所以除了 K 编号，
    还认内容/原话里的词：只要有一个两字词出现在授权原话里，就算对上。
    """
    if not note:
        return False
    if item.get("id") and item["id"] in note:
        return True
    blob = f"{item.get('text', '')}{item.get('quote', '')}"
    grams = {blob[i:i + 2] for i in range(len(blob) - 1)
             if re.fullmatch(r"[\u4e00-\u9fff]{2}", blob[i:i + 2])}
    return any(g in note for g in grams)


def constraint_baseline(s0: str) -> dict:
    """用户确认时的约束快照。确认之后，它就是边界本身。"""
    items = [{"id": c["id"], "type": c["type"], "text": c["text"],
              "quote": c["quote"], "anchor": c["anchor"]} for c in constraints(s0)]
    blob = "|".join(f"{i['id']}{i['type']}{i['text']}{i['quote']}{i['anchor']}" for i in items)
    return {"hash": _sha(blob), "items": items}


def _sha(text: str) -> str:
    import hashlib
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16]


def check_constraint_immutability(s0: str, baseline: dict, user_note: str = "") -> list[str]:
    """已确认的约束不许改、不许删、不许加——除非用户在指令里点了名。

    「禁止」降级成「偏好」、把用户原话改软、悄悄删掉一条，都属于改边界。
    机器判不了语义，但能判「和用户确认过的那份不一样」；不一样就必须有
    用户明确指令（提到该 K 编号），否则拒收。
    """
    old = {i["id"]: i for i in baseline.get("items", [])}
    if not old:
        return []
    new = {c["id"]: c for c in constraints(s0)}
    problems = []
    for kid, o in old.items():
        if kid not in new:
            if not _authorizes(o, user_note):
                problems.append(f"{kid} 被删除了，但没有记录到用户的明确要求"
                                "（用户说过就加 --user-said \"原话\"）")
            continue
        n = new[kid]
        for field, label in FIELD_NAMES.items():
            if (o.get(field) or "").strip() != (n.get(field) or "").strip():
                if not _authorizes(o, user_note):
                    problems.append(
                        f"{kid} 的{label}被改（「{o.get(field)}」→「{n.get(field)}」），"
                        "但没有记录到用户的明确要求——约束是用户的边界，不能由 agent 单方面改。"
                        "用户说过就加 --user-said \"用户原话\" 重新登记")
    for kid in new:
        if kid not in old and not _authorizes(new[kid], user_note):
            problems.append(f"{kid} 是新增约束：需要用户明确同意，并用 --user-said 记录原话")
    return problems


# ------------------------------------------------------------------ S1

SCORE = re.compile(r"^([1-5])\s*[（(]\s*(.+?)\s*[）)]$")
REUSE = re.compile(r"复用|扩展现有|现有入口|现有实现|不改结构|沿用")
# 复用不是形容词：必须写清「哪个文件的哪个函数」，否则按新建算
REUSE_ANCHOR = re.compile(r"([\w./-]+\.\w{1,5})::([A-Za-z_]\w*)")
NEWABS = re.compile(r"新增|新建|引入|拆分|独立")


def weighted_total(row: list[str], header: list[str], dims: list[str], weights: dict) -> tuple[float, list[str]]:
    total, problems = 0.0, []
    for d in dims:
        cell = get(row, col(header, d))
        m = SCORE.match(cell)
        if not m:
            problems.append(f"「{d}」这一格要写成 分数（依据），现在是「{cell or '空'}」")
            continue
        total += int(m.group(1)) * weights.get(d, 0) / 100
    return total, problems


def agent_dimensions(s1: str) -> list[str]:
    """agent 自拟的评分维度：不拦登记，但确认时要逐条点名，防止用自定权重导向想要的方案。"""
    dh, drows = table(section(s1, "评价维度"))
    out = []
    for r in drows:
        name = get(r, col(dh, "维度"))
        if name and not re.search(r"K\d+", get(r, col(dh, "来源"))):
            out.append(name)
    return out


def check_s1(s1: str, s0: str, root: Path | None = None) -> list[str]:
    problems = []
    dh, drows = table(section(s1, "评价维度"))
    known_k = {c["id"] for c in constraints(s0)}
    dims, weights, user_weight, agent_dims = [], {}, 0.0, []
    for r in drows:
        name = get(r, col(dh, "维度")) or get(r, 0)
        if not name:
            continue
        dims.append(name)
        try:
            w = float(get(r, col(dh, "权重")).rstrip("%"))
        except ValueError:
            problems.append(f"维度 {name}：权重不是数字")
            continue
        weights[name] = w
        if get(r, col(dh, "判据")).strip() in EMPTY | {"好", "差", "高", "低", "快", "慢", "稳定", "可靠"}:
            problems.append(f"维度 {name}：判据不可判定，要写「怎样算好」")
        src = get(r, col(dh, "来源"))
        m = re.search(r"K\d+", src)
        if m and m.group(0) not in known_k:
            # 不存在的 K 编号 = 伪造用户偏好，60% 主导权会被这一招架空
            problems.append(f"维度 {name}：来源 {m.group(0)} 在 S0 约束清单里不存在，不能算作用户来源")
        elif m:
            user_weight += w
        else:
            agent_dims.append(name)
    if len(dims) < 3:
        problems.append(f"评价维度只有 {len(dims)} 个，至少 3 个（否则「最优」只是单一视角）")
    if weights and abs(sum(weights.values()) - 100) > 0.01:
        problems.append(f"权重合计 {sum(weights.values()):g}%，必须闭合到 100%")
    if weights and user_weight < 60:
        problems.append(f"来自用户选择的权重只有 {user_weight:g}%（要求 ≥60%），"
                        f"agent 自拟维度 {'、'.join(agent_dims) or '无'} 占比过高——"
                        "评分标准必须是 S0 用户选择的延伸")

    ch, crows = table(section(s1, "候选对比", "技术路线"))
    adopted, totals, kinds = [], [], set()
    for r in crows:
        name = get(r, col(ch, "路线")) or get(r, 0)
        if not name:
            continue
        total, probs = weighted_total(r, ch, dims, weights)
        problems += [f"{name}：{p}" for p in probs]
        if root is not None:
            # 依据里的 `文件:行` 必须真的存在：编一个路径来撑分数，是最省力的造假
            cited = {m.group(1) for d in dims
                     for m in [re.search(r"([\w./-]+\.\w{1,5}):\d+", get(r, col(ch, d)))] if m}
            for path in cited:
                if not (root / path).exists():
                    problems.append(f"{name}：打分依据引用的 {path} 不存在，依据不成立")
        stated = get(r, col(ch, "加权分"))
        try:
            if abs(float(stated) - total) > 0.15:
                problems.append(f"{name}：加权分写 {stated}，按权重算是 {total:.2f}——"
                                "分数和结论必须对得上")
        except ValueError:
            problems.append(f"{name}：加权分不是数字")
        verdict = get(r, col(ch, "结论"))
        if "采纳" in verdict:
            adopted.append((name, total))
        totals.append((name, total))
        how = name + get(r, col(ch, "做法"))
        anchor = REUSE_ANCHOR.search(how)
        anchor_ok = bool(anchor) and (root is None or (root / anchor.group(1)).exists())
        if REUSE.search(how):
            if anchor_ok:
                kinds.add("扩展现有能力")
            else:
                # 名字写「复用」但没落到具体文件/函数：按新建算，并明确告诉他为什么
                kinds.add("新增抽象")
                problems.append(
                    f"{name}：说复用但没写清复用哪个文件的哪个函数——"
                    "写成 `文件::函数`（如 src/api/refund.py::create_refund），否则按新建算")
        if NEWABS.search(how) and not REUSE.search(how):
            kinds.add("新增抽象")
        if "否决" in verdict and not re.search(r"失分|输|不达标|不满足|冲突", verdict):
            problems.append(f"{name}：否决了却没写输在哪个维度")
    if len(crows) < 2:
        problems.append("候选少于 2 条，谈不上选最优")
    if len(adopted) != 1:
        problems.append(f"采纳了 {len(adopted)} 条，必须恰好 1 条——不选等于没定")
    elif totals:
        top = max(v for _, v in totals)
        if adopted[0][1] < top - 0.001:
            problems.append(f"采纳的 {adopted[0][0]}（{adopted[0][1]:.2f}）不是最高分 {top:.2f}")
    if len(kinds) < 2:
        problems.append(f"候选只覆盖「{'、'.join(kinds) or '无'}」，"
                        "必须同时评估「扩展现有能力」与「新增抽象」，否则不是在全空间里选最优")

    # 硬约束逐条核对：冲突即不可用，与得分无关
    kh, krows = table(section(s1, "约束核对"))
    checked = set()
    for r in krows:
        kid = get(r, col(kh, "约束")) or get(r, 0)
        checked.add(re.search(r"K\d+", kid).group(0) if re.search(r"K\d+", kid) else kid)
        if "冲突" in get(r, col(kh, "结论")):
            problems.append(f"{kid}：与方案冲突。硬约束不参与加权，只能改方案，"
                            "或回 S0 由用户变更约束（S0 升版）")
    for c in constraints(s0):
        if c["type"] in HARD_TYPES and c["id"] not in checked:
            problems.append(f"硬约束 {c['id']}（{c['text'][:20]}）没有在 S1 逐条核对")

    # 改造点必须挂到 AC 或约束：挂不上就是镀金
    ah, arows = table(section(s1, "改造清单"))
    ac_ids = {a["id"] for a in ac_rows(s0)}
    sup_idx = col(ah, "支撑")
    if ah and sup_idx is None:
        # 缺列和「挂不上 AC」是两件事：按名字找不到列时，下面每行都会报成后者，
        # 把人引去删改造点、回 S0 补 AC，真正该做的是把表头改回来
        problems.append("改造清单缺「支撑」列：表头要有一列叫「支撑」，值填 AC/K 编号；"
                        "没有这一列就判不了改造点是否超出验收范围")
    for r in arows:
        item = get(r, col(ah, "编号")) or get(r, 0)
        if not item or item.startswith("（"):
            continue
        if sup_idx is None:
            continue        # 列都没有，逐行再报一遍「挂不到 AC」只会把话带偏
        support = get(r, sup_idx)
        if not re.search(r"AC\d+|K\d+", support):
            problems.append(f"改造点 {item}：挂不到任何 AC 或约束，属于超出验收范围——"
                            "要么删掉，要么回 S0 补一条验收标准")
        for ac in re.findall(r"AC\d+", support):
            if ac not in ac_ids:
                problems.append(f"改造点 {item}：支撑的 {ac} 在 S0 里不存在")
    if not filled(section(s1, "成立条件")):
        problems.append("缺「最优解的成立条件」：假设是什么、假设不成立改选哪条、信息缺口")
    if not filled(section(s1, "代价与风险")):
        problems.append("缺「代价与风险」：失败模式 / 爆炸半径 / 回滚方式 / 不可逆操作")
    return problems


# ------------------------------------------------------------------ S2

FAIL_SIGNAL = re.compile(r"Error|Exception|assert|期望|实际|未抛|500|404|失败码|不通过")
SUPPORT_FILE = re.compile(r"(helper|conftest|fixture|util|common|base)", re.I)


def expected_tokens(expect: str) -> set[str]:
    """AC 里的关键期望值：=右边的值、错误码、「」与反引号内容。

    不抓任意数字：`refund(100, 30)` 的入参里就有 30，命中入参不等于断言了结果。
    """
    # 等号后面可以是中文值（状态=部分退款）；「等于/为/是」只认数字，
    # 否则「金额等于订单金额」会把整句话当成期望值，反而不准
    keys = set(re.findall(r"=\s*(\d+(?:\.\d+)?|[A-Za-z_一-鿿][\w一-鿿]*)", expect))
    keys |= set(re.findall(r"(?:等于|为|是|变成)\s*(\d+(?:\.\d+)?)", expect))
    keys |= set(re.findall(r"[A-Z_]{4,}", expect))
    keys |= set(re.findall(r"「([^」]+)」", expect))
    keys |= set(re.findall(r"`([^`]+)`", expect))
    return {k for k in keys if k}


ASSERT_LINE = re.compile(
    r"\bassert\b|\bexpect\s*\(|should\.|toBe|toEqual|toStrictEqual|assert_eq|assertEquals|"
    r"assertThat|==|!=|>=|<=")
ASSIGN_LINE = re.compile(r"^\s*([A-Za-z_]\w*)\s*(?::[^=]+)?=\s*(.+)$")


def evidence_text(root: Path, test_path: str) -> str:
    """证据只看「断言行」与「被断言引用的常量赋值」。

    整份文件里搜期望值等于给注释开后门：`# 金额=1` + `assert True` 也能命中。
    helper 里的常量是正常写法，所以额外收「名字出现在断言里的赋值行」。
    """
    f = root / test_path
    if not f.is_file():
        return ""
    texts = [f.read_text(encoding="utf-8", errors="replace")]
    try:
        siblings = sorted(f.parent.iterdir())[:60]
    except OSError:
        siblings = []
    for sib in siblings:
        if (sib.is_file() and sib != f and SUPPORT_FILE.search(sib.name)
                and sib.stat().st_size < 400_000):
            texts.append(sib.read_text(encoding="utf-8", errors="replace"))

    assert_lines, assign_lines = [], []
    for text in texts:
        for line in text.splitlines():
            if ASSERT_LINE.search(line):
                assert_lines.append(line)
            m = ASSIGN_LINE.match(line)
            if m:
                assign_lines.append((m.group(1), line))
    used = {name for name, _ in assign_lines
            if any(re.search(rf"\b{re.escape(name)}\b", l) for l in assert_lines)}
    kept = list(assert_lines) + [line for name, line in assign_lines if name in used]
    return "\n".join(kept)


def check_s2(s2: str, s0: str, root: Path) -> tuple[list[str], dict]:
    """返回 (问题清单, 信息)。信息里带每条 AC 的结论，供 S7 与看板使用。"""
    problems: list[str] = []
    s0_acs = {a["id"]: a for a in ac_rows(s0)}
    mh, mrows = table(section(s2, "映射"))
    seen, weak = {}, set()
    for r in mrows:
        aid = get(r, col(mh, "#")) or get(r, 0)
        if not re.fullmatch(r"AC\d+", aid):
            continue
        seen[aid] = get(r, col(mh, "验收标准"))
        test = get(r, col(mh, "测试"))
        red = get(r, col(mh, "先红", "红"))
        green = get(r, col(mh, "后绿", "绿"))
        if any(k in test for k in MANUAL_TEST):
            # 手测项没有自动化证据，由验收单的实测结果与手测步骤兜底
            continue
        path = test.split("::")[0].strip().strip("`")
        if not path or not (root / path).is_file():
            problems.append(f"{aid}：测试文件不存在（{path or '空'}）——编一个测试名不算证据")
            continue
        if not FAIL_SIGNAL.search(red):
            problems.append(f"{aid}：红列没有具体失败信号（如 期望 30 实际 100）")
        if red.strip() and red.strip() == green.strip():
            problems.append(f"{aid}：红绿两列一字不差，证据雷同")
        toks = expected_tokens(s0_acs.get(aid, {}).get("expect", ""))
        if toks:
            body = evidence_text(root, path)
            miss = [t for t in toks if t not in body]
            if miss:
                weak.add(aid)
                problems.append(f"{aid}：测试里没有断言期望值 {miss}，这条只能标「未验」，不能标通过")

    if set(seen) != set(s0_acs):
        problems.append(f"AC 集合与 S0 不一致：S0={sorted(s0_acs)}，S2={sorted(seen)}。"
                        "实现时不许增删验收标准，要改必须回 S0 升版")
    for aid, expect in seen.items():
        if aid in s0_acs and expect.strip() and expect.strip() != s0_acs[aid]["expect"].strip():
            problems.append(f"{aid}：验收标准被改写了（S0 是「{s0_acs[aid]['expect'][:24]}」），"
                            "改标准必须回 S0 升版")

    uh, urows = table(section(s2, "用户验收单", "验收单"))
    listed, verdicts = set(), {}
    for r in urows:
        aid = get(r, col(uh, "AC")) or get(r, 0)
        m = re.search(r"AC\d+", aid)
        if not m:
            continue
        aid = m.group(0)
        listed.add(aid)
        verdict = get(r, col(uh, "结论"))
        verdicts[aid] = verdict
        if verdict not in ("通过", "未通过", "未验"):
            problems.append(f"{aid}：结论只能是 通过 / 未通过 / 未验")
        if verdict == "通过":
            if not get(r, col(uh, "实测")).strip():
                problems.append(f"{aid}：标了通过却没有实测结果")
            if aid in weak:
                problems.append(f"{aid}：断言没命中期望值，却标了通过")
    missing = set(s0_acs) - listed
    if missing:
        problems.append(f"验收单漏了 {sorted(missing)}——只挑通过的写不算验收")

    pending = {a for a, v in verdicts.items() if v in ("未通过", "未验")}
    if pending:
        ph, prows = table(section(s2, "未通过与未验"))
        handled = set()
        for r in prows:
            aid = get(r, col(ph, "AC")) or get(r, 0)
            m = re.search(r"AC\d+", aid)
            if m and get(r, col(ph, "处置")).strip() not in EMPTY:
                handled.add(m.group(0))
        for aid in sorted(pending - handled):
            problems.append(f"{aid} 是未通过/未验，必须在「未通过与未验」里写原因、影响与处置")
    info = {"verdicts": verdicts, "weak": sorted(weak), "missing": sorted(missing)}
    return problems, info


def acceptance_status(s0: str, s2: str, root: Path, confirmed: bool = False) -> dict:
    """AC 四态：未定义 / 未验证 / 待确认 / 已闭环（含接受未验）。

    S0 看「未定义」，S2 看「待确认」，S7 看有没有「未通过且未接受」。
    """
    status = {}
    _, info = check_s2(s2, s0, root) if s2 else ([], {"verdicts": {}})
    verdicts = info.get("verdicts", {})
    s0_problems = check_s0(s0)
    for a in ac_rows(s0):
        aid = a["id"]
        if any(p.startswith(aid + "：") for p in s0_problems):
            status[aid] = "未定义"
        elif aid not in verdicts:
            status[aid] = "未验证"
        elif not confirmed:
            status[aid] = "待确认"
        elif verdicts[aid] == "通过":
            status[aid] = "已闭环"
        elif verdicts[aid] == "未通过":
            status[aid] = "未通过"
        else:
            status[aid] = "未验"
    return {"ac": status, "verdicts": verdicts}


def check_s7(verdicts: dict, accepted: set[str]) -> list[str]:
    blocked = sorted(a for a, v in verdicts.items() if v == "未通过" and a not in accepted)
    return [f"{a} 未通过且未被用户接受，不生成提交清单" for a in blocked]


# ------------------------------------------------------------------ S3

def check_s3(s3: str, s0: str, diff_files: list[str]) -> tuple[list[str], list[str]]:
    """双向对账之外，再拿 S0 硬约束直接核 diff——S1 漏检不能一路继承。

    返回 (问题, 需人工核对的约束)。没有锚点的业务约束机器判不了，
    必须显式标成「人工核对」，不能假装已经自动通过。
    """
    problems, notes = [], []
    for c in constraints(s0):
        if c["type"] not in ("禁止", "范围"):
            continue
        if not c["anchor"].strip():
            notes.append(f"{c['id']}「{c['text'][:24]}」没有路径/符号锚点，机器核不了，需人工核对")
            continue
        try:
            hit = [f for f in diff_files if re.search(c["anchor"], f)]
        except re.error:
            notes.append(f"{c['id']}：锚点不是合法正则，需人工核对")
            continue
        if hit:
            problems.append(f"P0 {c['id']}：硬约束「{c['text'][:24]}」被 diff 违反：{'、'.join(hit[:4])}")
    ih, irows = table(section(s3, "一致性"))
    for r in irows:
        if "否" in get(r, col(ih, "是否一致")):
            action = get(r, col(ih, "处置"))
            if "更好" in action or "更优" in action:
                problems.append("实现时自行换了「更好」的方案：最优只在 S1 选一次，"
                                "这里必须回 S1 重新选型，相关 AC 打回、验收单升版重签")
            elif not action.strip():
                problems.append("存在与选定方案不一致的项，但没写处置")
    if not filled(section(s3, "残余风险", "未覆盖")):
        problems.append("缺「残余风险与未覆盖」：没测的路径、跳过的用例，各写为什么不测、怎么补")
    return problems, notes


# ------------------------------------------------------------------ 级联失效

def s0_fingerprint(s0: str) -> str:
    """S0 的实质内容：约束（含类型）+ AC（含期望）。改错别字不算变更。"""
    acs = "|".join(f"{a['id']}{a['scene']}{a['expect']}{a['counter']}" for a in ac_rows(s0))
    ks = "|".join(f"{c['id']}{c['type']}{c['text']}{c['quote']}{c['anchor']}"
                  for c in constraints(s0))
    return acs + "#" + ks


def s1_fingerprint(s1: str) -> str:
    """S1 的实质内容：维度权重 + 候选打分与结论 + 约束核对 + 改造清单。"""
    parts = []
    for keys in (("评价维度",), ("候选对比", "技术路线"), ("约束核对",), ("改造清单",),
                 ("成立条件",), ("代价与风险",)):
        header, rows = table(section(s1, *keys))
        parts.append(",".join(header))
        parts += ["|".join(r) for r in rows]
    return "\n".join(parts)


def stale_downstream(stage: str, old_text: str, new_text: str, gates: dict,
                     order: list[str]) -> list[str]:
    """上游实质变更 → 下游已确认的阶段作废。

    只改文字不作废：否则用户会被反复要求重签同一份方案。
    """
    fp = s0_fingerprint if stage == "S0" else s1_fingerprint
    if fp(old_text) == fp(new_text):
        return []
    if stage not in order:
        return []
    stale = []
    for st in order[order.index(stage) + 1:]:
        g = gates.get(st)
        if isinstance(g, dict) and g.get("status") == "approved":
            g["status"] = "pending"
            g["stale"] = True
            g["stale_reason"] = f"{stage} 的实质内容已变更，需要重新过目"
            stale.append(st)
    return stale
