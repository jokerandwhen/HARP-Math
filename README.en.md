# HARP-Math: Controllable Mathematical Item Generation with Multi-dimensional Instructional Objectives

English | [中文](README.md)

HARP-Math is a two-stage framework for generating Chinese high-school mathematics items under multi-dimensional instructional requirements. **RAJ-SFT** (Rationale-Augmented Joint Supervised Fine-Tuning) jointly learns "instructional conditions → item + rationale + answer" and "item → rationale + answer". **HVR-DPO** (Habitual-defect-guided Revision DPO) then pairs the original defective candidate with a verified revision under the same condition and applies standard DPO. Item quality is measured along seven dimensions: knowledge coverage (K), difficulty match (D), core-competency match (R), MATH task-category match (M), mathematical correctness (C), condition sufficiency (S), and clarity (U).

This repository contains SFT/DPO configurations and launch scripts for three backbones (Qwen3-8B, Llama-3.1-8B, Granite-3.3-8B), preference-data construction, four ablation baselines, vLLM generation, and seven-dimensional evaluation. Training corpora and model weights are not included; see [Data](#data).

This repository is released as supplementary material for a BJET submission. Data/code availability, ethics, funding, conflict-of-interest and AI-use statements are provided in [Journal submission statements](#journal-submission-statements-bjet--wiley) and mirror the submission Title Page.

## Main results

Seven-dimensional weighted criterion-satisfaction index W (0–100):

| Backbone | Base | RAJ-SFT | HVR-DPO |
|---|---|---|---|
| Qwen3-8B | 33.67 | 76.67 | **79.50** |
| Llama-3.1-8B | 9.50 | 53.08 | **58.00** |
| Granite-3.3-8B | 46.33 | 54.25 | **56.17** |

## Repository layout

```
sft/         RAJ-SFT configs, launch scripts, data builders (incl. Prop / Joint-noana)
dpo/         HVR-DPO configs, candidate generation, condition selection, revision pipeline, pair builders, Rank
baselines/   Random / Rank / SimPO / Chosen-only ablations
eval/        evaluation condition sets for main and ablations, vLLM generation, seven-dimensional scoring
export/      LoRA merge/export configs (SFT / DPO / four baselines)
prompts/     All prompt templates (Chinese / English)
figures/     Figure 2–5 plotting script, grouped count table and reproduction notes
```

## Data

| Data | Size | Notes |
|---|---|---|
| RAJ-SFT training set | 25,021 records | 12,510 generation + 12,511 solving |
| RAJ-SFT validation set | 2,110 records | 1,055 + 1,055 |
| Preference pairs per backbone | 1,500 pairs | rejected: original defective candidate; chosen: verified revision |
| Candidate pools | 5,482 / 5,482 / 5,450 conditions | Qwen / Llama / Granite, five candidates each |
| Evaluation conditions | 120 × 2 | Table 11 main experiment: 100 `SFTEVAL_*` + 20 `SFTEVAL_EXT101–120`; Table 14 ablations: 100 `HARP_BAL100_*` + the same 20 EXT conditions |

Preference data, ablation pairs and review artifacts (seven-dimensional candidate scores, audit tables, selected conditions and condition pools) are published on Hugging Face:

```text
https://huggingface.co/datasets/wangchong123321/HARP-Math-DPO-1500
```

The dataset contains `dpo/`, `ablation/`, `review/scoring/`, `review/audit/`, `review/conditions/` and `review/pool/`; candidate scoring was performed by GPT-6.1 Sol (executed via Codex), with `score_source` uniformly set to `gpt-6.1-sol`.

This repository ships code and two evaluation condition sets (`eval/eval120_conditions.jsonl` and `eval/table14_ablation_conditions.jsonl`) only; it does not include the full training corpus, human-verification records, or model weights.

## Environment

- Python 3.10+, PyTorch, CUDA
- [LLaMA-Factory](https://github.com/hiyouga/LLaMA-Factory) for SFT / DPO / export
- vLLM for candidate and test generation

```bash
pip install -r requirements.txt
```

## Quick start

All `/path/to/...` and `C:\path\to\HARP` strings in the YAML files are placeholders. Replace them with real paths and register the dataset files in LLaMA-Factory's `dataset_info.json` format.

### 1. SFT (RAJ-SFT)

```bash
bash sft/run_qwen_sft.sh run      # train and export
bash sft/run_llama_sft.sh run
bash sft/run_granite_sft.sh run
```

Two controls from Section 5.1:

```bash
python sft/build_ablation_sets.py --src /path/to/sft_mix --out /path/to/ablations
bash sft/run_prop.sh run
bash sft/run_joint_noana.sh run
```

### 2. Generate DPO candidates

```bash
bash dpo/run_gen_candidates.sh qwen      # five candidates, temperatures 0.70–1.10
bash dpo/run_gen_candidates.sh granite   # five candidates, all at 0.70
```

### 3. Score candidates (produce `valid` / `repairable`)

```bash
CAND_RAW=cand_raw.jsonl OUT=cand_scores.jsonl python dpo/score_candidates.py
```

Scoring uses the A.3 reviewer rules together with the full seven-dimensional rubric. The user message follows the A.3 text fields (instructional conditions / item-type requirement / candidate identifiers `condition_id` and `candidate_id` / complete candidate output + closing instruction) and additionally requires `valid` (whether the output is complete and scorable) and `repairable` (whether it can be revised without changing the target attributes). Revision and final pair construction share the same eligibility function, so they cannot pick different source candidates. Failed items go to `cand_scores.jsonl.failed.jsonl` and are retried on the next run.

### 4. Select 1,500 training conditions from the candidate pool (Section 3.5)

```bash
python dpo/select_conditions.py --scores cand_scores.jsonl \
  --out selected_conditions.jsonl --expect 1500
```

Conditions are processed in descending order of the number of candidates with at least one explicitly unmet dimension (ties follow pool-file order), restricted to conditions that contain a revisable candidate, until 1,500 conditions are selected. Within each condition, the rejected/revision target is the candidate that is valid, fully scorable on all seven dimensions, has at least one dimension below 2, and is marked `repairable=true`, choosing the smallest H (number of dimensions scored 2), with ties broken by the smallest `candidate_idx`. `--ranked-out` saves the full ranking of all eligible conditions for in-order replenishment.

### 5. Revision and re-scoring

```bash
export REVISE_KEY=... JUDGE_API_KEY=...
SELECTED=selected_conditions.jsonl python dpo/revise_candidates.py   # select → revise → re-score + rationale/answer check, up to two rounds
```

Each successful revision is appended immediately, so one failing condition cannot discard the rest of the batch. Technical scoring failures are retried separately and do not consume a content-revision round. Resume checks both a rule fingerprint and an input fingerprint; failed conditions go to `revisions.jsonl.failed.jsonl` and are retried.

The script writes revisions with `human="未核验"` (unverified). Human verification by two reviewers is enforced later at export time; the script never fabricates approvals.

### 6. Build the final 1,500 pairs

```bash
CAND_SCORES=cand_scores.jsonl REVISIONS=revisions.jsonl EXPECT=1500 \
  python dpo/build_final_pairs.py
```

Retention criteria: the rejected text is the original candidate verbatim; the chosen revision has all seven dimensions at 2, correct rationale and answer, and passed human verification recorded by two reviewers. The script fails rather than writing fewer than 1,500 pairs.

### 7. DPO and ablations

```bash
bash dpo/run_qwen_dpo.sh run
bash dpo/run_qwen_dpo.sh export
bash baselines/run_random.sh run && bash baselines/run_random.sh export
```

All four ablations use exactly the same 1,500 conditions as the main method: Random samples two candidates under the same condition with a random direction; Rank takes the 1st vs. 5th candidate from the seven-dimensional ranking; SimPO reuses the main pairs; Chosen-only continues SFT on chosen responses only.

### 8. Evaluation

The 12 models in the main experiment use `eval/eval120_conditions.jsonl` (100 `SFTEVAL_*` + 20 `SFTEVAL_EXT101–120`); the four ablation models in Table 14 (Chosen-only, Random, Rank, and SimPO) use `eval/table14_ablation_conditions.jsonl` (100 `HARP_BAL100_*` + the same 20 `SFTEVAL_EXT101–120` conditions). The two sets share the 20 EXT conditions, while their 100 base conditions differ.

```bash
# Generate one item per condition (temperature 0.80, up to 4,096 new tokens)
python eval/gen_vllm.py --model /path/to/model \
  --conditions eval/eval120_conditions.jsonl --out runs/qwen_dpo_120.jsonl \
  --num-candidates 1 --temperature 0.80 --max-new-tokens 4096 --limit 120

# Seven-dimensional scoring (gpt-6.1-sol, 32,768 output budget, reasoning on by default)
python eval/eval_v4.py --input runs/qwen_dpo_120.jsonl --name qwen_dpo
```

The judge request follows Appendix A.4 (`targets` + `type_requirement` + `raw_output` + `generation_truncated`). Scoring rules: [prompts/en/a7_evaluation.md](prompts/en/a7_evaluation.md) and [prompts/zh/a7_evaluation.md](prompts/zh/a7_evaluation.md).

## Data formats

### SFT (sharegpt)

```json
{
  "id": "15366::generation",
  "messages": [
    {"role": "user", "content": "请为我生成一道高中数学填空题……数学核心素养：……”"},
    {"role": "assistant", "content": "题干：…\n解析：…\n答案：0\n【命题结束】"}
  ]
}
```

For solving records, the assistant output contains only the rationale and answer, terminated by `【解答结束】`.

### DPO (sharegpt ranking)

```json
{
  "conversations": [{"from": "human", "value": "命题条件……"}],
  "chosen":   {"from": "gpt", "value": "题干：…\n解析：…\n答案：…"},
  "rejected": {"from": "gpt", "value": "原始缺陷候选全文"}
}
```

### Candidate scores (cand_scores.jsonl)

```json
{
  "condition_id": "…", "candidate_idx": 0,
  "prompt": "命题条件……", "raw_output": "候选全文",
  "targets": {"K": ["…"], "D": "L2", "R": ["…"], "M": ["…"]},
  "C": 2, "K": 1, "D": 2, "D_actual": "L2", "R": 2, "M": 2, "S": 2, "U": 2,
  "C_e": "evidence", "err": "K: …", "flags": [],
  "valid": true, "repairable": true
}
```

`valid` and `repairable` are produced by `dpo/score_candidates.py`; both `build_final_pairs.py` and `revise_candidates.py` require `repairable=true` before treating a candidate as revisable.

## Seven dimensions and W

All rates use the 120 conditions as the denominator; only score 2 counts as satisfied:

```text
P_d = 100 / n * Σ 1(s_i,d = 2)
W   = 0.1(P_K + P_D + P_R + P_M) + 0.2(P_C + P_S + P_U)
```

`null` means undecidable and does not count as satisfied; generation failures remain in the denominator. D is deterministically derived from the gap between `D_actual` and target difficulty `targets.D` (same level 2, one level apart 1, two or more levels apart 0).

## Training configuration (Appendix B.1)

| Setting | RAJ-SFT | HVR-DPO |
|---|---|---|
| Quantization / compute | 4-bit NF4 / BF16 | 4-bit NF4 / BF16 |
| LoRA | q,k,v,o; r=16, α=32, dropout 0.05 | same |
| Sequence length | 4,096 | 4,096 |
| Per-device batch / grad accumulation | 1 / 16 | 1 / 8 |
| Learning rate / epochs | 1e-5 / 1 | 1e-6 / 1 |
| Schedule / warmup | cosine / 0.05 | cosine / 0.03 |
| Optimizer / weight decay | paged_adamw_8bit / 0.01 | same |
| Max grad norm / seed | 1.0 / 42 | 1.0 / 42 |
| Objective | cross-entropy on targets | standard DPO (sigmoid), β=0.1 |

## Prompts

| File | Purpose | Used by |
|---|---|---|
| [A.1 Item generation](prompts/en/a1_generation.md) | Generate item, rationale and answer from conditions | SFT data, `eval/gen_vllm.py` |
| [A.2 Solving](prompts/en/a2_solve.md) | Generate rationale and answer from a full item | SFT data |
| [A.3 Candidate review](prompts/en/a3_candidate_review.md) | Seven-dimensional scoring and defect feedback | DPO candidate scoring |
| [A.5 Revision](prompts/en/a5_revision.md) | Revise a candidate from feedback | `dpo/revise_candidates.py` |
| [A.6 Training-item checks](prompts/en/a6_data_check.md) | Item check, rationale completion, revision review | SFT data preparation |
| [A.7 Test evaluation](prompts/en/a7_evaluation.md) | Seven-dimensional scoring of test outputs | `eval/eval_v4.py` |

Chinese versions are under [prompts/zh/](prompts/zh/).

## Reproduction notes

- API keys are read from environment variables; no secrets are stored in this repository. Server accounts and local paths have been sanitized.
- Candidate scoring (`dpo/score_candidates.py`), revision (`dpo/revise_candidates.py`) and final pair construction (`dpo/build_final_pairs.py`) share `harp_checks.candidate_eligible`, which requires `valid` and `repairable=true`. Failed items are written to `*.failed.jsonl` and retried on the next run.
- Paths and dataset names in configs must be adapted to your machine.
- Figures 2–5 can be reproduced from `figures/data/figure_counts.csv`: run `pip install -r figures/requirements.txt` and `python figures/plot_figures.py`; outputs are written to `figures/output/` (see `figures/README.md`).
- Main results rely on LLM judging without independent human verification of test outputs; difficulty and competency judgments may be biased.

## Keywords

mathematical item generation; multi-dimensional instructional objectives; supervised fine-tuning; direct preference optimization; seven-dimensional evaluation; educational technology

## Implications for practice

- The seven-dimensional rubric turns "are the instructional objectives met?" into item-level checks that teachers can use for item review and professional development, instead of relying on holistic impressions.
- Pairing a defective version with a verified revision under the same condition teaches the model how to fix specific defects, which is more informative than chosen-only examples; the same idea can support school-based item banks.
- Scoring and revision rely on LLMs, so human spot checks should be retained before classroom or large-scale use, especially for difficulty and competency judgments.

## Journal submission statements (BJET / Wiley)

This repository is released as supplementary material for the manuscript. The statements below mirror the submission Title Page; the anonymised manuscript contains no author or affiliation information.

### Data availability

Preference pairs, the four ablation sets and the candidate-scoring/audit artifacts are published on Hugging Face:
`https://huggingface.co/datasets/wangchong123321/HARP-Math-DPO-1500`.
Owing to third-party copyright, the full SFT corpus and raw human-verification records are not in the public repository; they can be obtained from the corresponding author upon reasonable request.

### Code availability

Code is available in this repository: `https://github.com/jokerandwhen/HARP-Math`. During double-blind review, please use the anonymised mirror `[ANONYM_URL]` (to be filled at submission); the formal repository URL applies after review.

### Ethics approval

Training and test items were collected from public websites and partner schools and contain no student-level personal data. Human verification of preference data was performed by two reviewers with a mathematics background. Ethics approval: `[committee and approval number]`.

### Funding

`[Funding body and grant number]`

### Conflict of interest

The authors declare no conflict of interest.

### AI use declaration

In line with BJET and COPE requirements: GPT-6.1 Sol was used for seven-dimensional scoring of DPO candidates and test outputs, re-scoring of revisions, and Rank ordering; DeepSeek 4.1 Flash was used to revise candidates; GLM-5.3 was used for attribute labelling and rationale curation of training data. These tools are part of the research method and data-construction pipeline; they are not authors and bear no responsibility for the study design or conclusions. All outputs were checked by the authors. Any language-polishing tools used in manuscript preparation will be declared in the submission system.

### Open access

`[Complete the open access option in the submission system]`

### Double-blind review

The repository and README contain no author names, affiliations or acknowledgements; self-citations in the manuscript are written in the third person. GitHub account information appears only on the submission Title Page and is not part of the anonymised manuscript.

## Citation (APA 7)

```text
Author, A. A., & Author, B. B. (2026). HARP-Math: Controllable mathematical item
generation with multi-dimensional instructional objectives [Manuscript submitted
for publication]. British Journal of Educational Technology.
```

## License

The code is released under the MIT License; see [LICENSE](LICENSE). The use of training data and model weights is subject to the licenses of the corresponding upstream models and data repositories.
