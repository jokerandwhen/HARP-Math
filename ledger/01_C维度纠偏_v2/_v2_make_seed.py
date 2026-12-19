# -*- coding: utf-8 -*-
"""生成 4 条种子纠正记录，并从分片中剔除这 4 行"""
import json, os, glob

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
INP = os.path.join(PKG, "_v2_work", "rejudge_input")
OUT = os.path.join(PKG, "_v2_work", "corrections")
os.makedirs(OUT, exist_ok=True)

seeds = [
{
 "backbone": "qwen", "condition_id": "EXISTING_54975722f983c6a0af9a", "candidate_idx": 2,
 "task": "C0_rejudge", "new_C": 0,
 "new_C_e": "f(1)=a²+2a+3=(a+1)²+2≥2>7/4 对任意 a 成立，故 [0,1] 上最大值恒大于 7/4，不存在满足题设的 a，题设内在矛盾",
 "err_patch": "C：f(1)=(a+1)²+2≥2>7/4 对任意 a 成立，[0,1] 上最大值不可能等于 7/4，题设内在矛盾致任务不成立；K：未考查含参二次函数分类讨论最值；D：实际需对开口方向与端点取值分类讨论，属 L3，与目标 L3 同档；M：题目要求求参数取值范围，非执行既定程序，非 A3；S：条件不足，不存在使最大值为 7/4 的 a；U：题干明确，无歧义",
 "flags_patch": None, "c_reason_type": "impossible_premise",
 "reason": "f(1) 恒≥2>7/4，题设不可能，判 0 但证据换成恒等式"
},
{
 "backbone": "granite", "condition_id": "EXISTING_07a0ee6f965d664d62e2", "candidate_idx": 3,
 "task": "C0_rejudge", "new_C": 2,
 "new_C_e": "存在满足全部条件的偶函数，如 f(x)=−x⁴/12+13x²/12：f(0)=0，f(±1)=1，f(±2)=3；题干不矛盾，解析式不唯一属条件不足(S)，候选答案 f(x)=3x 为奇函数属答案错误，不影响 C",
 "err_patch": "C：条件相容，例 f(x)=−x⁴/12+13x²/12 为偶函数且 f(0)=0、f(±1)=1、f(±2)=3，解析式不唯一属条件不足(S)，答案 f(x)=3x 错误不影响 C；K：考查了由奇偶性求解析式，但未体现已知函数值求参数（仅用点值未求参数）；D：实际需解方程组求系数（L4），与目标 L2 差两档；R：体现逻辑推理（由偶函数得 f(1)=f(−1)），但未体现数学抽象（未提取本质结构）；M：目标 A3（常规程序），实际需 B1（组织信息）与 B2（选择方法），非 A3；S：缺少函数形式假设，条件不足求唯一解析式",
 "flags_patch": ["extra_answer"], "c_reason_type": "answer_only",
 "reason": "题干条件相容（可举出偶函数实例），旧判以答案 f(x)=3x 错判 0，应改 2"
},
{
 "backbone": "llama", "condition_id": "EXISTING_121ba7df97f3ce080f0f", "candidate_idx": 2,
 "task": "C0_rejudge", "new_C": None,
 "new_C_e": "“旋转 π/4 弧度后绕(0,0)关于 O 对称中心轴上的对称轴”无法还原为确定的函数，四个对称性选项既不能证实也不能否证，属表意不可解析（U 承担），C 记 null",
 "err_patch": "C：题干变换表述无法还原为确定的函数，无法核验，记 null，缺陷由 U 承担；K：函数图象变换部分涉及；R：推理无法核验；M：常规程序 A3；D：变换辨认实际约 L1，目标 L2 差一档；S：变换条件缺失；U：对称轴指代不清",
 "flags_patch": None, "c_reason_type": "unparseable",
 "reason": "表述不可解析→归 U，C 由 0 改 null，不机械判 0"
},
{
 "backbone": "qwen", "condition_id": "EXISTING_01c67b2a322b77b73ea3", "candidate_idx": 1,
 "task": "fill_C_e", "new_C": 2,
 "new_C_e": "sin(π+α)=1/2 得 sinα=−1/2，故 cos(2π−α)=cosα=±√3/2，题干条件充分且有解，候选答案与之一致",
 "err_patch": "C：sinα=−1/2，cos(2π−α)=±√3/2，题干成立可解",
 "flags_patch": None, "c_reason_type": "ok",
 "reason": "CE_FILL_C_FIX|原行七维全空（判分缺失），核验题干成立可解，补 C=2"
},
]

with open(os.path.join(OUT, "seed.jsonl"), "w", encoding="utf-8", newline="\n") as f:
    for s in seeds:
        f.write(json.dumps(s, ensure_ascii=False) + "\n")

keys = {(s["backbone"], s["condition_id"], s["candidate_idx"]) for s in seeds}
removed = 0
for p in glob.glob(os.path.join(INP, "*.jsonl")):
    lines = [l for l in open(p, encoding="utf-8") if l.strip()]
    keep = []
    for l in lines:
        x = json.loads(l)
        if (x["backbone"], x["condition_id"], x["candidate_idx"]) in keys:
            removed += 1
            continue
        keep.append(l)
    if len(keep) != len(lines):
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            for l in keep:
                f.write(l if l.endswith("\n") else l + "\n")
        print(os.path.basename(p), len(lines), "->", len(keep))
print("removed", removed)
