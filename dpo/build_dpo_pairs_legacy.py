#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""【历史版本，非最终数据来源】用 GLM-5.3-flash 改写解析构造偏好对。

该脚本生成的是"改错解析"型 rejected（保留题干、伪造错误解析），
与论文 HVR-DPO 的"保留原始缺陷候选、另写修订稿作 chosen"不是同一流程，
仅用于复现 2026-11 之前的早期批次。最终 1,500 对的构建流程见 build_final_pairs.py。

输入: HARP_Math_Handoff_20261107/outputs/07_records/generation_gpu{6,7}.jsonl
      27,410 条 = 5,482 个 condition × 5 候选（模型 qwen_sft_seed42_checkpoint700）

流程（每个 condition 内部提前退出）:
  A. 让 flash 判题干是否自洽可解，并写标准分步解析 + 答案 + 自检
  B. 比对 flash 答案与模型原答案: 不同 => 模型答错，可成对
  C. 让 flash 写一份等长的“错误解析”，推导落在模型那个错答案上
  D. chosen = 原题干 + 正确解析 + 正确答案; rejected = 原题干 + 错误解析 + 模型答案

用法:
    set ZHIPU_API_KEYS=key1,key2
    python build_dpo_pairs.py --limit 100        # 冒烟 100 个条件
    python build_dpo_pairs.py --limit 4000       # 目标 3000~5000 对
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = [
    HERE / "HARP_Math_Handoff_20261107/outputs/07_records/generation_gpu6.jsonl",
    HERE / "HARP_Math_Handoff_20261107/outputs/07_records/generation_gpu7.jsonl",
]
ENDPOINT = os.environ.get(
    "DPO_ENDPOINT",
    "https://open.bigmodel.cn/api/paas/v4/chat/completions")
MODEL = os.environ.get("DPO_MODEL", "glm-5.3-flash")
LOCK = threading.Lock()
GATE = None  # 并发闸门，由 main() 初始化


class DynamicGate:
    """可动态收窄的并发闸门：失败率超标时自动降速，避免限流雪崩。"""

    def __init__(self, limit, floor):
        self.limit = limit
        self.floor = floor
        self.active = 0
        self.ok = 0
        self.bad = 0
        self.degraded_at = None
        self.cv = threading.Condition()

    def acquire(self):
        with self.cv:
            while self.active >= self.limit:
                self.cv.wait()
            self.active += 1

    def release(self):
        with self.cv:
            self.active -= 1
            self.cv.notify()

    def record(self, success):
        with self.cv:
            if success:
                self.ok += 1
            else:
                self.bad += 1

    def snapshot(self):
        with self.cv:
            s = (self.ok, self.bad)
            self.ok = self.bad = 0
            return s

    def shrink(self):
        with self.cv:
            if self.limit > self.floor:
                self.limit = self.floor
                self.degraded_at = time.strftime("%Y-%m-%d %H:%M:%S")
                self.cv.notify_all()
                return True
            return False

    def current(self):
        with self.cv:
            return self.limit


SOLVE_SYS = """你是资深高中数学教研员，负责校验模型自动生成的题目。
你只输出 JSON，不要输出任何解释文字。"""

SOLVE_TPL = """请校验下面这道由模型生成的题目。

【命题条件】
{cond}

【模型生成的题目与答案】
{raw}

请依次完成:
1. 只针对题干本身判断: 条件是否充分、有无内在矛盾、选择题四个选项是否齐全；答案是否唯一确定。这一步不要考虑模型给的答案对不对。
2. 若题干成立，写出完整解题过程，必须分步骤、可逐步核验，禁止跳步、禁止“显然”“易得”这类空转。
3. 给出你自己算出的最终答案。
4. 写出自检: 把答案代回原条件验证的一段话。
5. 再判断模型给出的答案在数学上是否与你的答案等价。

只输出如下 JSON:
{{"stem_ok": true/false,
 "stem_issues": ["若题干不成立，列出具体问题，如 条件不足/选项不唯一/条件矛盾/答案不唯一"],
 "question_type": "选择题|填空题|解答题",
 "steps": ["步骤1", "步骤2", "步骤3"],
 "check": "把答案代回验证的一段话",
 "answer": "你自己算出的最终答案",
 "model_answer_correct": true/false}}

硬性要求:
- stem_ok 只看题干，绝不因为“模型答案错了”就把 stem_ok 判成 false。答案错但题干成立时，stem_ok 必须为 true。
- 你的 steps 必须是纯粹的解题过程，禁止出现“模型答案”“原答案”“题目给的答案不成立”这类点评文字。
- 每条 step 直接写内容，不要自带“(1)”“步骤一”之类序号，序号由程序加。
- answer 要写成完整、明确、可与别家答案比对的形式（多问用 (1)(2)(3) 分条）。
- model_answer_correct 只在把模型答案与你的 answer 逐项比对后填写；若你的 answer 不确定，填 false。"""

WRONG_SYS = """你是资深高中数学教研员，擅长还原学生的典型错误解法。
你只输出 JSON，不要输出任何解释文字。"""

WRONG_TPL = """下面是一道题的正确解法，以及模型给出的错误答案。
请写一份“看起来合理、但在某一步出错”的解题过程，使推导最终落到模型那个错误答案上。

【题目】
{stem}

【正确解法】
{steps}

【正确答案】
{right}

【模型给出的错误答案】
{wrong}

要求:
1. 步骤数与正确解法基本一致（允许 ±1 步）。
2. 前几步与正确解法一致，从某一中间步骤开始偏离，偏离要自然、像常见的学生错误。
3. 把整套步骤的总字数控制在 {target} 字左右，误差不超过 15%。
4. 不要出现“我这里算错了”“错误做法”之类的自我暴露。
5. 最后一步推出模型的错误答案。

只输出 JSON:
{{"steps": ["步骤1", "步骤2", "步骤3"], "answer": "{wrong}"}}"""


def enc(x):
    return json.dumps(x, ensure_ascii=False)


def load_keys():
    raw = (os.environ.get("DPO_API_KEYS")
           or os.environ.get("ZHIPU_API_KEYS", "")).strip()
    keys = [k.strip() for k in raw.split(",") if k.strip()]
    if not keys:
        for env in ("DPO_API_KEY", "ZHIPU_API_KEY"):
            if os.environ.get(env, "").strip():
                keys.append(os.environ[env].strip())
                break
    return keys


def call(payload, key, timeout=600):
    req = urllib.request.Request(
        ENDPOINT,
        data=enc(payload).encode("utf-8"),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def ask(system, user, keys, args, seed):
    """带重试与双 key 轮询的调用，返回解析后的 dict。"""
    last = None
    GATE.acquire()
    try:
        for attempt in range(6):
            key = keys[(seed + attempt) % len(keys)]
            payload = {
                "model": MODEL,
                "thinking": {"type": "enabled"},
                "reasoning_effort": args.effort,
                "max_tokens": args.max_tokens,
                "temperature": 0.2,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}],
            }
            try:
                resp = call(payload, key, args.timeout)
                choice = resp["choices"][0]
                if choice.get("finish_reason") != "stop":
                    raise ValueError("JUDGE_LENGTH")
                text = (choice["message"].get("content") or "").strip()
                if text.startswith("```"):
                    text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
                out = json.loads(text)
                GATE.record(True)
                return out
            except Exception as e:  # noqa: BLE001
                last = e
                msg = str(e)
                try:
                    with open("dpo_errors.log", "a", encoding="utf-8") as f:
                        f.write(f"{time.strftime('%H:%M:%S')} try{attempt + 1} {msg[:160]}\n")
                except Exception:
                    pass
                if "429" in msg or "1113" in msg or "Too Many" in msg:
                    time.sleep([5, 10, 20, 30, 45][min(attempt, 4)])
                else:
                    time.sleep(2)
        GATE.record(False)
        try:
            with open("dpo_errors.log", "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')} {last}\n")
        except Exception:
            pass
        raise RuntimeError(f"FAILED {last}")
    finally:
        GATE.release()


# ---------- 文本抽取 ----------

def split_output(raw):
    """从模型输出中切出题干与答案。"""
    text = (raw or "").strip()
    m = re.search(r"答案\s*[：:]", text)
    if m:
        stem, ans = text[:m.start()], text[m.end():]
    else:
        stem, ans = text, ""
    stem = re.sub(r"^\s*题干\s*[：:]", "", stem.strip())
    stem = stem.replace("【命题结束】", "").strip()
    ans = ans.replace("【命题结束】", "").strip()
    ans = re.split(r"\n\s*解析\s*[：:]", ans)[0].strip()
    return stem, ans


def clean_steps(raw_steps):
    """去掉序号与前缀，并剔除点评式文字。"""
    out = []
    for s in raw_steps:
        t = strip_prefix(s)
        if re.search(r"模型答案|原答案|原题答案|题干给的答案|给出的答案不", t):
            continue
        if len(t) < 4:
            continue
        out.append(t)
    return out


def strip_prefix(s):
    t = str(s).strip()
    t = re.sub(r"^[（(]\s*\d+\s*[）)]\s*", "", t)
    t = re.sub(r"^(步骤|第)\s*[一二三四五六七八九十\d]+\s*(步)?\s*[：:、.]?\s*", "", t)
    return t.strip()


def condition_text(prompt):
    keep = []
    for line in (prompt or "").splitlines():
        if re.match(r"^(知识点|难度|数学素养|MATH任务类别)\s*[：:]", line.strip()):
            keep.append(line.strip())
    if keep:
        return "\n".join(keep)
    head = (prompt or "").split("请给出")[0].split("只生成")[0]
    return head.strip()


def build_chosen(stem, steps, check, answer):
    body = "\n".join(f"({i}) {s}" for i, s in enumerate(steps, 1))
    return (f"题干：{stem}\n解析：\n{body}\n自检：{check}\n答案：{answer}\n【命题结束】")


def build_rejected(stem, steps, answer):
    body = "\n".join(f"({i}) {s}" for i, s in enumerate(steps, 1))
    return f"题干：{stem}\n解析：\n{body}\n答案：{answer}\n【命题结束】"


# ---------- 主流程 ----------

def load_conditions():
    groups = {}
    for p in SRC:
        if not p.exists():
            sys.exit(f"缺少输入: {p}")
        for line in p.open(encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            groups.setdefault(r["condition_id"], []).append(r)
    for v in groups.values():
        v.sort(key=lambda x: x.get("sample_index", 0))
    print(f"条件 {len(groups)}  候选 {sum(len(v) for v in groups.values())}", flush=True)
    return groups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 个条件，0=全部")
    ap.add_argument("--per-cond-max", type=int, default=3, help="每个条件最多试几个候选")
    ap.add_argument("--concurrency", type=int, default=int(os.environ.get("DPO_CONCURRENCY", "40")))
    ap.add_argument("--concurrency-floor", type=int,
                    default=int(os.environ.get("DPO_CONCURRENCY_FLOOR", "30")),
                    help="失败率超标时自动降到的并发下限")
    ap.add_argument("--effort", default=os.environ.get("DPO_EFFORT", "high"))
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--db", default="dpo_pairs.sqlite3")
    ap.add_argument("--out", default="dpo_pairs.jsonl")
    ap.add_argument("--target", type=int, default=5000, help="凑够多少对就停")
    ap.add_argument("--retry-bad", action="store_true", help="把上次失败的 BAD 记录重置后重跑")
    args = ap.parse_args()

    keys = load_keys()
    if not keys:
        sys.exit("缺少 ZHIPU_API_KEYS")

    global GATE
    GATE = DynamicGate(args.concurrency, args.concurrency_floor)

    groups = load_conditions()
    cids = list(groups)[: args.limit] if args.limit else list(groups)
    if args.limit:
        print(f"限制前 {len(cids)} 个条件", flush=True)

    db = sqlite3.connect(args.db, check_same_thread=False, timeout=60)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS solves(
        cid TEXT, idx INTEGER, status TEXT DEFAULT 'PENDING',
        result TEXT, PRIMARY KEY(cid, idx));
    CREATE TABLE IF NOT EXISTS pairs(
        cid TEXT PRIMARY KEY, chosen TEXT, rejected TEXT, meta TEXT);
    """)
    db.commit()

    if args.retry_bad:
        n = db.execute("DELETE FROM solves WHERE status='BAD'").rowcount
        db.commit()
        print(f"已重置 {n} 条失败记录待重跑", flush=True)

    stats = {"cond_done": 0, "pair": 0, "no_pair": 0, "unsolvable": 0,
             "err_solve": 0, "err_wrong": 0, "err_steps": 0, "err_len": 0,
             "err_short": 0}
    stop = threading.Event()
    out = Path(args.out).open("a", encoding="utf-8")

    def get_solve(cid, rec, idx, seed):
        row = db.execute("SELECT status,result FROM solves WHERE cid=? AND idx=?",
                         (cid, idx)).fetchone()
        if row and row[0] == "DONE":
            return json.loads(row[1])
        if row and row[0] == "BAD":
            raise RuntimeError("cached BAD")
        stem, ans = split_output(rec["raw_output"])
        user = SOLVE_TPL.format(cond=condition_text(rec["prompt"]),
                                raw=f"题干：{stem}\n答案：{ans}")
        try:
            r = ask(SOLVE_SYS, user, keys, args, seed)
        except Exception:
            with LOCK:
                db.execute("INSERT OR REPLACE INTO solves(cid,idx,status) VALUES(?,?,'BAD')",
                           (cid, idx))
                db.commit()
            raise
        with LOCK:
            db.execute("INSERT OR REPLACE INTO solves(cid,idx,status,result) VALUES(?,?,'DONE',?)",
                       (cid, idx, enc(r)))
            db.commit()
        return r

    def handle(cid):
        if stop.is_set():
            return
        cands = groups[cid][: args.per_cond_max]
        first_bad = None
        for idx, rec in enumerate(cands):
            if stop.is_set():
                return
            try:
                sol = get_solve(cid, rec, idx, seed=hash(cid) % 97)
            except Exception:
                with LOCK:
                    stats["err_solve"] += 1
                continue
            if not sol.get("stem_ok"):
                with LOCK:
                    stats["unsolvable"] += 1
                continue
            steps = clean_steps(sol.get("steps") or [])
            right = str(sol.get("answer") or "").strip()
            stem, model_ans = split_output(rec["raw_output"])
            if len(steps) < 2 or not right or not stem:
                with LOCK:
                    stats["err_short"] += 1
                continue
            if sol.get("model_answer_correct") is True:
                continue  # 模型这条答对了，换下一个候选
            first_bad = (rec, stem, model_ans, steps, right, str(sol.get("check") or ""))
            break

        if not first_bad:
            with LOCK:
                stats["no_pair"] += 1
            return

        rec, stem, model_ans, steps, right, check = first_bad
        text = "\n".join(f"({i}) {s}" for i, s in enumerate(steps, 1))
        try:
            wrong = ask(WRONG_SYS,
                        WRONG_TPL.format(stem=stem, steps=text, right=right,
                                         wrong=model_ans, target=len(text)),
                        keys, args, seed=hash(cid) % 89)
        except Exception:
            with LOCK:
                stats["err_wrong"] += 1
            return
        wsteps = [strip_prefix(s) for s in (wrong.get("steps") or []) if strip_prefix(s)]
        if len(wsteps) < 2:
            with LOCK:
                stats["err_steps"] += 1
            return
        check = re.sub(r"[^。；]*模型答案[^。；]*[。；]?", "", check).strip()

        chosen = build_chosen(stem, steps, check, right)
        rejected = build_rejected(stem, wsteps, model_ans)
        ratio = len(rejected) / max(len(chosen), 1)
        if not (0.55 <= ratio <= 1.6):
            with LOCK:
                stats["err_len"] += 1
            return

        meta = {
            "condition_id": cid,
            "source_sample_index": rec.get("sample_index"),
            "source_model": rec.get("model"),
            "question_type": sol.get("question_type"),
            "correct_answer": right,
            "model_answer": model_ans,
            "len_chosen": len(chosen),
            "len_rejected": len(rejected),
        }
        line = enc({"prompt": rec["prompt"], "chosen": chosen,
                    "rejected": rejected, "meta": meta})
        with LOCK:
            db.execute("INSERT OR REPLACE INTO pairs(cid,chosen,rejected,meta) VALUES(?,?,?,?)",
                       (cid, chosen, rejected, enc(meta)))
            db.commit()
            out.write(line + "\n")
            out.flush()
            stats["pair"] += 1
            n = stats["pair"]
        if n % 25 == 0:
            print(f"  已生成 {n} 对 / 处理 {stats['cond_done']} 条件", flush=True)
        if n >= args.target:
            stop.set()

    done = {r[0] for r in db.execute("SELECT cid FROM pairs").fetchall()}
    todo = [c for c in cids if c not in done]
    print(f"待处理条件 {len(todo)}（已有 {len(done)} 对）", flush=True)
    t0 = time.time()

    def watchdog():
        """每 60 秒检查失败率，超过 2% 就收窄并发，防止雪崩。"""
        while not stop.is_set():
            time.sleep(60)
            ok, bad = GATE.snapshot()
            total = ok + bad
            if GATE.degraded_at:
                Path("dpo_degraded_at.txt").write_text(GATE.degraded_at, encoding="utf-8")
            if total < 10:
                continue
            rate = bad / total
            if rate > 0.02:
                if GATE.shrink():
                    print(f"[降速] 近 60s 失败率 {bad}/{total}={rate:.1%}，"
                          f"并发降至 {GATE.current()}", flush=True)
                else:
                    print(f"[告警] 近 60s 失败率 {bad}/{total}={rate:.1%}，"
                          f"已在下限 {GATE.current()}", flush=True)
            else:
                print(f"[正常] 近 60s 失败率 {bad}/{total}={rate:.2%}，"
                      f"并发 {GATE.current()}", flush=True)

    threading.Thread(target=watchdog, daemon=True).start()

    with cf.ThreadPoolExecutor(max_workers=args.concurrency) as ex:
        futs = {ex.submit(handle, c): c for c in todo}
        for f in cf.as_completed(futs):
            if stop.is_set():
                break
            stats["cond_done"] += 1
            if stats["cond_done"] % 50 == 0:
                el = time.time() - t0
                print(f"进度 {stats['cond_done']}/{len(todo)}  配对 {stats['pair']}  "
                      f"无对 {stats['no_pair']}  不可解 {stats['unsolvable']}  "
                      f"步骤不足 {stats['err_short']}  错解生成失败 {stats['err_wrong']}  "
                      f"解析步骤少 {stats['err_steps']}  "
                      f"长度失配 {stats['err_len']}  {el/60:.1f}min", flush=True)

    out.close()
    el = time.time() - t0
    print("\n完成", flush=True)
    print(json.dumps({**stats, "conditions": len(todo),
                      "minutes": round(el / 60, 1)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
