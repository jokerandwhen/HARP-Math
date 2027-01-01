# HARP-Math：面向多维教学目标的可控数学命题

[English](README.en.md) | 中文

HARP-Math 是一个面向中国高中数学的两阶段命题框架：先用 **RAJ-SFT**（解析增强的命题与解题联合监督微调）学习「教学条件 → 题目 + 解析 + 答案」与「题目 → 解析 + 答案」，再用 **HVR-DPO**（基于缺陷修订的偏好优化）把同一条件下的原始缺陷版本与合格修订版本配对，做标准 DPO。题目质量由七维评价体系衡量：知识点覆盖（K）、难度匹配（D）、数学核心素养匹配（R）、MATH 任务类别匹配（M）、数学正确性（C）、条件充分性（S）、题意明确性（U）。

本仓库包含三个骨干（Qwen3-8B、Llama-3.1-8B、Granite-3.3-8B）的 SFT / DPO 配置与启动脚本、偏好数据构建、四组消融基线、vLLM 生成与七维评测。训练数据与模型权重不在此仓库，见 [数据](#数据)。

本仓库作为 BJET 投稿的补充材料公开；数据/代码可用性、伦理、资金、利益冲突与 AI 使用声明见文末[期刊投稿声明](#期刊投稿声明bjet--wiley)，其内容与投稿 Title Page 一致。

## 主要结果

七维加权达标指数 W（0–100）：

| 骨干 | Base | RAJ-SFT | HVR-DPO |
|---|---|---|---|
| Qwen3-8B | 33.67 | 76.67 | **79.50** |
| Llama-3.1-8B | 9.50 | 53.08 | **58.00** |
| Granite-3.3-8B | 46.33 | 54.25 | **56.17** |

## 仓库结构

```
sft/         RAJ-SFT 配置、启动脚本、数据构建（含 Prop / Joint-noana 对照）
dpo/         HVR-DPO 配置、候选生成、条件筛选、修订流程、偏好对构建、Rank 基线
baselines/   Random / Rank / SimPO / Chosen-only 四组消融
eval/        主实验与消融的两组评测条件、vLLM 生成、七维评测
export/      LoRA 合并导出配置（SFT / DPO / 四组基线）
prompts/     全部提示词模板（中文 / English）
figures/     图 2–5 绘制脚本、分组统计表与复现说明
```

## 数据

| 数据 | 规模 | 说明 |
|---|---|---|
| RAJ-SFT 训练集 | 25,021 条 | 12,510 条条件命题 + 12,511 条数学解题 |
| RAJ-SFT 验证集 | 2,110 条 | 1,055 + 1,055 |
| 每个骨干的偏好对 | 1,500 对 | rejected 为原始缺陷候选，chosen 为通过验收的修订稿 |
| 候选池 | 5,482 / 5,482 / 5,450 个条件 | Qwen / Llama / Granite，每条件 5 个候选 |
| 评测条件 | 120 组 × 2 | Table 11 主实验：100 条 `SFTEVAL_*` + 20 条 `SFTEVAL_EXT101–120`；Table 14 消融：100 条 `HARP_BAL100_*` + 同一组 20 条 EXT |

偏好数据、消融配对与核对材料（候选七维评分、audit、入选条件与条件池）已发布于 Hugging Face：

```text
https://huggingface.co/datasets/wangchong123321/HARP-Math-DPO-1500
```

数据集包含 `dpo/`、`ablation/`、`review/scoring/`、`review/audit/`、`review/conditions/` 与 `review/pool/`；候选评分由 GPT-6.1 Sol（Codex 执行）完成，`score_source` 统一为 `gpt-6.1-sol`。

本仓库只含代码与两组评测条件（`eval/eval120_conditions.jsonl` 与 `eval/table14_ablation_conditions.jsonl`），不含完整训练语料、人工核验记录与模型权重。

## 环境

- Python 3.10+，PyTorch，CUDA
- [LLaMA-Factory](https://github.com/hiyouga/LLaMA-Factory)（SFT / DPO / export）
- vLLM（候选与测试生成）

```bash
pip install -r requirements.txt
```

## 快速开始

所有 YAML 中的 `/path/to/...` 与 `C:\path\to\HARP` 都是占位符，运行前改成实际路径；`dataset_info.json` 需按 LLaMA-Factory 格式登记数据文件。

### 1. SFT（RAJ-SFT）

```bash
bash sft/run_qwen_sft.sh run      # 训练 + 导出
bash sft/run_llama_sft.sh run
bash sft/run_granite_sft.sh run
```

论文 5.1 的两组对照：

```bash
python sft/build_ablation_sets.py --src /path/to/sft_mix --out /path/to/ablations
bash sft/run_prop.sh run
bash sft/run_joint_noana.sh run
```

### 2. 生成 DPO 候选

```bash
bash dpo/run_gen_candidates.sh qwen      # 5 个候选，温度 0.70–1.10
bash dpo/run_gen_candidates.sh granite   # 5 个候选，温度均 0.70
```

### 3. 候选七维评分（生成 `valid` / `repairable`）

```bash
CAND_RAW=cand_raw.jsonl OUT=cand_scores.jsonl python dpo/score_candidates.py
```

评分采用附录 A.3 的审核员规则与七维量表全文，用户输入按 A.3 的文本字段组织（命题条件 / 题型要求 / 候选标识 `condition_id` 与 `candidate_id` / 候选完整输出 + 结尾指令），并额外要求 `valid`（输出是否完整可评）与 `repairable`（保持目标属性不变时是否可修订）两个字段；后续修订与最终构对共用同一筛选函数，避免选到不同候选。失败项写入 `cand_scores.jsonl.failed.jsonl`，重跑自动续做。

### 4. 从候选池筛选 1,500 个训练条件（论文 3.5）

```bash
python dpo/select_conditions.py --scores cand_scores.jsonl \
  --out selected_conditions.jsonl --expect 1500
```

按各条件下“至少一维明确未达标”的候选数降序（并列按条件池文件顺序），优先处理且包含可修订缺陷的条件，取满 1,500 个；每个条件在输出有效、七维可判定、至少一维未达标且 `repairable=true` 的候选中选 H（得 2 分的维度数）最小者作为拒选及修订对象，H 并列取 `candidate_idx` 最小者。`--ranked-out` 可另存全部可入选条件的完整排序，便于按顺序补足。

### 5. 修订与复评

```bash
export REVISE_KEY=... JUDGE_API_KEY=...
SELECTED=selected_conditions.jsonl python dpo/revise_candidates.py   # 选拒 → 修订 → 七维复评 + 解析/答案核验（最多两轮）
```

每条修订完成即追加落盘，单条异常不影响同批结果；复评的技术失败单独重试，不消耗内容修订轮数；断点续跑会校验规则指纹与输入指纹。失败条件写入 `revisions.jsonl.failed.jsonl`，下次重试。

脚本只输出 `human="未核验"` 的修订稿；两名审核者的人工核验由后续导出步骤校验，脚本不代替人工。

### 6. 构建最终 1,500 对

```bash
CAND_SCORES=cand_scores.jsonl REVISIONS=revisions.jsonl EXPECT=1500 \
  python dpo/build_final_pairs.py
```

保留标准：rejected 逐字保留原始候选；chosen 七维全 2、解析与答案正确、人工核验通过且记录 2 名审核者。不足 1,500 对时脚本报错，不写出文件。

### 7. DPO 与消融

```bash
bash dpo/run_qwen_dpo.sh run
bash dpo/run_qwen_dpo.sh export
bash baselines/run_random.sh run && bash baselines/run_random.sh export
```

四组消融与主方法使用完全相同的 1,500 个条件：Random 同条件随机两候选并随机方向；Rank 取七维排序第 1 名 vs 第 5 名；SimPO 复用主方法配对；Chosen-only 只用 chosen 继续 SFT。

### 8. 评测

主实验的 12 个模型使用 `eval/eval120_conditions.jsonl`（100 条 `SFTEVAL_*` + 20 条 `SFTEVAL_EXT101–120`）；Table 14 的四个消融模型（Chosen-only、Random、Rank、SimPO）使用 `eval/table14_ablation_conditions.jsonl`（100 条 `HARP_BAL100_*` + 同一组 20 条 `SFTEVAL_EXT101–120`）。两套条件共享 20 条 EXT 条件，100 条基础条件不同。

```bash
# 生成 120 组条件下的题目（温度 0.80、最大新增 4,096）
python eval/gen_vllm.py --model /path/to/model \
  --conditions eval/eval120_conditions.jsonl --out runs/qwen_dpo_120.jsonl \
  --num-candidates 1 --temperature 0.80 --max-new-tokens 4096 --limit 120

# 七维评分（gpt-6.1-sol，32,768 输出预算，默认开启推理）
python eval/eval_v4.py --input runs/qwen_dpo_120.jsonl --name qwen_dpo
```

评测请求体遵循论文附录 A.4（`targets` + `type_requirement` + `raw_output` + `generation_truncated`），评分规则见 [prompts/zh/a7_evaluation.md](prompts/zh/a7_evaluation.md) 与 [prompts/en/a7_evaluation.md](prompts/en/a7_evaluation.md)。

## 数据格式

### SFT（sharegpt）

```json
{
  "id": "15366::generation",
  "messages": [
    {"role": "user", "content": "请为我生成一道高中数学填空题……数学核心素养：……”"},
    {"role": "assistant", "content": "题干：…\n解析：…\n答案：0\n【命题结束】"}
  ]
}
```

解题任务的 assistant 只含「解析 + 答案」，以 `【解答结束】` 结尾。

### DPO（sharegpt ranking）

```json
{
  "conversations": [{"from": "human", "value": "命题条件……"}],
  "chosen":   {"from": "gpt", "value": "题干：…\n解析：…\n答案：…"},
  "rejected": {"from": "gpt", "value": "原始缺陷候选全文"}
}
```

### 候选评分（cand_scores.jsonl）

```json
{
  "condition_id": "…", "candidate_idx": 0,
  "prompt": "命题条件……", "raw_output": "候选全文",
  "targets": {"K": ["…"], "D": "L2", "R": ["…"], "M": ["…"]},
  "C": 2, "K": 1, "D": 2, "D_actual": "L2", "R": 2, "M": 2, "S": 2, "U": 2,
  "C_e": "核验依据", "err": "K：…", "flags": [],
  "valid": true, "repairable": true
}
```

`valid` 与 `repairable` 由 `dpo/score_candidates.py` 生成；`build_final_pairs.py` 与 `revise_candidates.py` 都要求 `repairable=true` 才会把候选当作可修订对象。

## 七维评分与 W

各维以全部 120 组条件为分母，仅 2 分计入达标数：

```text
P_d = 100 / n * Σ 1(s_i,d = 2)
W   = 0.1(P_K + P_D + P_R + P_M) + 0.2(P_C + P_S + P_U)
```

`null` 表示无法判定，不计入达标数；生成失败同样保留在分母中。D 由 `D_actual` 与目标难度 `targets.D` 的档位差确定性换算（同档 2、差一档 1、差至少两档 0）。

## 训练配置（论文附录 B.1）

| 配置 | RAJ-SFT | HVR-DPO |
|---|---|---|
| 量化 / 计算精度 | 4-bit NF4 / BF16 | 4-bit NF4 / BF16 |
| LoRA | q,k,v,o；r=16，α=32，dropout 0.05 | 同左 |
| 序列长度 | 4,096 | 4,096 |
| 每设备批量 / 梯度累积 | 1 / 16 | 1 / 8 |
| 学习率 / 轮数 | 1e-5 / 1 | 1e-6 / 1 |
| 调度 / 预热 | cosine / 0.05 | cosine / 0.03 |
| 优化器 / 权重衰减 | paged_adamw_8bit / 0.01 | 同左 |
| 最大梯度范数 / 种子 | 1.0 / 42 | 1.0 / 42 |
| 训练目标 | 目标输出交叉熵 | 标准 DPO（sigmoid），β=0.1 |

## 提示词

| 文件 | 用途 | 对应代码 |
|---|---|---|
| [A.1 条件命题](prompts/zh/a1_generation.md) | 由教学条件生成题干、解析与答案 | SFT 数据、`eval/gen_vllm.py` |
| [A.2 数学解题](prompts/zh/a2_solve.md) | 由完整题目生成解析与答案 | SFT 数据 |
| [A.3 候选评价](prompts/zh/a3_candidate_review.md) | 七维评分与缺陷反馈 | DPO 候选评价 |
| [A.5 候选修订](prompts/zh/a5_revision.md) | 根据反馈修订候选 | `dpo/revise_candidates.py` |
| [A.6 训练题检查](prompts/zh/a6_data_check.md) | 题干检查、解析补全、修订复核 | SFT 数据整理 |
| [A.7 测试评审](prompts/zh/a7_evaluation.md) | 120 组条件的七维评审 | `eval/eval_v4.py` |

英文版见 [prompts/en/](prompts/en/)。

## 复现说明

- 所有 API Key 通过环境变量传入，仓库不含密钥；服务器账号与本地路径已脱敏。
- 候选评分（`dpo/score_candidates.py`）、修订（`dpo/revise_candidates.py`）与最终构对（`dpo/build_final_pairs.py`）共用 `harp_checks.candidate_eligible`，统一要求 `valid` 且 `repairable=true`；失败项分别写入 `*.failed.jsonl`，重跑自动续做。
- 配置文件中的路径、数据集名称需按实际机器修改。
- 图 2–5 可由 `figures/data/figure_counts.csv` 直接复现：`pip install -r figures/requirements.txt` 后运行 `python figures/plot_figures.py`，输出写入 `figures/output/`；说明见 `figures/README.md`。
- 主实验评分由大语言模型完成，测试输出未做独立人工复核；难度与素养维度的判断可能存在偏差。

## 关键词

数学命题；多维教学目标；监督微调；直接偏好优化；七维评价；教育技术

## 对实践的启示

- 七维评价把“教学目标是否落实”拆成可逐项检查的维度，教师可用于审题与命题培训，而不只依赖总体印象。
- 同一条件下的“缺陷版本 vs 修订版本”配对，比只给优选范例更能让模型学会具体怎么改；这一思路也可用于校本题库打磨。
- 评分与修订依赖大语言模型，课堂或大规模使用前应保留人工抽检，尤其是难度与素养维度。

## 期刊投稿声明（BJET / Wiley）

本仓库作为论文的补充材料公开，以下声明与投稿 Title Page 保持一致；匿名正文不包含作者与单位信息。

### 数据可用性

偏好对、四组消融配对及候选七维评分与核对材料已发布于 Hugging Face：
`https://huggingface.co/datasets/wangchong123321/HARP-Math-DPO-1500`。
受第三方版权限制，完整 SFT 语料与人工核验原始记录不在公开仓库中，可在合理请求下向通讯作者获取；本仓库不包含这两类数据。

### 代码可用性

代码见本仓库：`https://github.com/jokerandwhen/HARP-Math`。双盲评审期间请使用匿名镜像 `[ANONYM_URL]`（投稿时填写）；评审结束后以正式仓库地址为准。

### 伦理审批

训练与测试题目来自公开网站及合作协议学校，不包含学生个人数据；偏好数据的人工核验由 2 名数学专业审核者完成。伦理审批：`[审批机构与编号]`。

### 资金

`[基金名称与编号]`

### 利益冲突

作者声明不存在利益冲突。

### AI 使用声明

按照 BJET 与 COPE 的要求声明：GPT-6.1 Sol 用于 DPO 候选与测试输出的七维评分、修订复评和 Rank 排序；DeepSeek 4.1 Flash 用于候选修订；GLM-5.3 用于训练数据的属性标注与解析整理。上述工具是研究方法与数据构建流程的组成部分，不作为作者，不承担研究设计或结论责任；其输出均由作者核验。若论文写作另使用语言润色工具，将在投稿系统中补充说明。

### 开放获取

`[按投稿系统填写开放获取选项]`

### 双盲评审

仓库与 README 不含作者姓名、单位或致谢；引用作者自身工作时使用第三人称。GitHub 账号信息只出现在投稿 Title Page，不进入匿名稿。

## 引用（APA 7）

```text
Author, A. A., & Author, B. B. (2026). HARP-Math: Controllable mathematical item
generation with multi-dimensional instructional objectives [Manuscript submitted
for publication]. British Journal of Educational Technology.
```

## 许可

代码采用 MIT License，见 [LICENSE](LICENSE)。训练数据与模型权重的使用遵循对应上游模型与数据仓库的许可。
