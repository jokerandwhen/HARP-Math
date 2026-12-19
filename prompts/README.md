# Prompts / 提示词

全部提示词均提供中文与英文两版；两版语义一致，输出标签（`题干：`、`解析：`、`答案：`、`【命题结束】`、`【解答结束】`）保持中文，以便与训练数据格式兼容。

All prompts are provided in Chinese and English. The two versions are semantically identical; the output labels (`题干：`, `解析：`, `答案：`, `【命题结束】`, `【解答结束】`) stay in Chinese so that outputs remain compatible with the training data format.

| ID | 中文 / Chinese | English | 用途 / Purpose | 代码 / Code |
|---|---|---|---|---|
| A.1 | [a1_generation.md](zh/a1_generation.md) | [a1_generation.md](en/a1_generation.md) | 由教学条件生成题目 / Generate an item from conditions | SFT data, `eval/gen_vllm.py` |
| A.2 | [a2_solve.md](zh/a2_solve.md) | [a2_solve.md](en/a2_solve.md) | 由题目生成解析与答案 / Solve an item | SFT data |
| A.3 | [a3_candidate_review.md](zh/a3_candidate_review.md) | [a3_candidate_review.md](en/a3_candidate_review.md) | 候选七维评分与缺陷反馈 / Candidate scoring and feedback | DPO candidate scoring |
| A.5 | [a5_revision.md](zh/a5_revision.md) | [a5_revision.md](en/a5_revision.md) | 根据反馈修订候选 / Revise a candidate | `dpo/revise_candidates.py` |
| A.6 | [a6_data_check.md](zh/a6_data_check.md) | [a6_data_check.md](en/a6_data_check.md) | 训练题检查、解析补全与复核 / Data checks and rationale completion | SFT data preparation |
| A.7 | [a7_evaluation.md](zh/a7_evaluation.md) | [a7_evaluation.md](en/a7_evaluation.md) | 测试输出的七维评审 / Seven-dimensional evaluation | `eval/eval_v4.py` |

A.4（测试评价请求格式 / test-evaluation request schema）直接定义在 `eval/eval_v4.py` 的请求体中：
`targets` + `type_requirement` + `raw_output` + `generation_truncated`。

模型分工 / Model roles:

| 模型 / Model | 用途 / Role |
|---|---|
| GLM-5.3 | RAJ-SFT 数据的属性标注、数学内容整理与复核 / attribute labelling and data curation |
| GPT-6.1 Sol | DPO 候选评价、修订复评、Rank 排序、测试七维评价 / candidate and test scoring |
| DeepSeek 4.1 Flash | 根据反馈修订 DPO 候选 / revision of DPO candidates |
