# -*- coding: utf-8 -*-
"""盲判抽检后的定点修正（只动 4 条，其余原样）"""
import json, glob, re

FIX = {
 ("qwen", "EXISTING_49a3d1f215968eba3cd9", 2): dict(
    new_C=0, reason_type="multi_correct_option",
    C="t∈(0,2) 时 1+2t>0，x(1+2t)≥3 得 x≥3/(1+2t)，y=tx≥3t/(1+2t) 取得最小值，A 成立；t=2 同法得 y≥6/5，B 亦成立；t>2 时 y 上无界、无最大值，C 不成立，D 亦不成立；单选出现多个正确项（A、B）",
    C_err="t∈(0,2) 时 y=tx≥3t/(1+2t) 取到最小值，A 成立；t=2 时 y≥6/5 亦取到最小值，B 成立，单选同时有 A、B 两个正确项",
    reason="A、B 两选项在同一条件下均成立，单选出现多个正确项"),
 ("granite", "EXISTING_251cbf4825136b2c8e38", 1): dict(
    new_C=2, reason_type="ok",
    C="f(0)=2^{−3}=1/8，log₂f(0)=−3∈ℤ，按整数分支得 a=−3；若走 a∉ℤ 分支要求 −1=−3 不成立，故 a=−3 唯一，题干可核验",
    C_err="f(0)=2^{−3}=1/8，log₂f(0)=−3∈ℤ，故 a=−3，自指条件唯一确定，题干成立",
    reason="自指条件可唯一解出 a=−3，题干成立"),
 ("granite", "EXISTING_4b90d383d6f0823e8880", 3): dict(
    new_C=0, reason_type="impossible_premise",
    C="f(f(x))=3(3x−1)−1=9x−4，与 x 仅在 x=1/2 单点相等，恒等式不成立；且一次函数不存在对称轴，题设内在矛盾，任务不成立",
    C_err="f(f(x))=9x−4，仅 x=1/2 单点等于 x，题设恒等式不成立；一次函数亦无对称轴，题设内在矛盾",
    reason="复合式 9x−4 不恒等于 x，题设矛盾；一次函数无对称轴"),
 ("llama", "EXISTING_270af9be459d63059c7e", 3): dict(
    new_C=2, reason_type="answer_only",
    C="A={−2±√2}，均含于 B；B 由 1/x≤2 得 (−∞,0)∪[1/2,+∞)，故 A∪B 为无限集，|A∪B|=+∞，题干可答；候选给出有限数 5 属答案层面，候选答案错误不影响 C",
    C_err="A={−2±√2} 落在 B=(−∞,0)∪[1/2,+∞) 内，A∪B 为无限集，|A∪B|=+∞，题干可解",
    reason="并集为无限集，可答 +∞；候选给 5 属答案错误"),
}

CSEG = re.compile(r"^C：[^；]*(?=；|$)")
done = set()
for p in sorted(glob.glob("_v2_work/corrections/*.jsonl")):
    lines = [l for l in open(p, encoding="utf-8") if l.strip()]
    out, touched = [], False
    for l in lines:
        r = json.loads(l)
        key = (r["backbone"], r["condition_id"], r["candidate_idx"])
        if key in FIX:
            f = FIX[key]
            r["new_C"] = f["new_C"]
            r["new_C_e"] = f["C"]
            r["c_reason_type"] = f["reason_type"]
            r["reason"] = f["reason"]
            err = r.get("err_patch")
            if err:
                m = CSEG.match(err)
                r["err_patch"] = ("C：" + f["C_err"]) + err[m.end():] if m else err
            done.add(key)
            touched = True
        out.append(json.dumps(r, ensure_ascii=False))
    if touched:
        open(p, "w", encoding="utf-8", newline="\n").write("\n".join(out) + "\n")

print("patched", len(done), "missing", [k for k in FIX if k not in done])
