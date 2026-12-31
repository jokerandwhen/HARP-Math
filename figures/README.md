# HARP-Math | Figures 2–5

**Aligning AI-generated mathematics problems with instructional objectives: A framework for evaluation and model training**

## Reproduce the figures

Extract the archive and open a terminal in the folder containing `plot_figures.py`.
Use Python 3.10 or later in an environment with Matplotlib.

```sh
python -m pip install -r requirements.txt
python plot_figures.py
```

The script writes four vector PDFs, four vector SVGs, four 1200 dpi PNGs and
`figure_statistics.csv` to `output/`. For the four PDFs alone, run
`python plot_figures.py --formats pdf`. Use `--dpi 600` for smaller PNGs.
The default input and output locations are relative to the script. To use a
different counts file with the same structure, run
`python plot_figures.py --input new_counts.csv --out new_plots`.

## Input and statistics

`data/figure_counts.csv` contains one row per plotted point. The three panels
show Qwen3-8B, Llama-3.1-8B and Granite-3.3-8B. Each panel compares Base,
RAJ-SFT and HVR-DPO. The 162 rows cover 18 groups, three models and three stages.

| Figure | Criterion | Grouping variable | Points |
| --- | --- | --- | ---: |
| 2 | K | Knowledge domain | 45 |
| 3 | M | MATH task category | 36 |
| 4 | R | Core mathematical competency | 36 |
| 5 | D | Difficulty level | 45 |

For each group, `n` is the number of test prompts specifying the corresponding
attribute. Each model produced one response per prompt at each stage.
`confirmed` counts responses scoring 2 on the indicated criterion. A score of
0 or 1 or an unresolved assessment contributes to `n` only. The rate is
`100 * confirmed / n`. The script calculates two-sided 95% Wilson score
intervals without a continuity correction directly from the counts. Rates and
limits in the statistics CSV are percentages.

A prompt may belong to multiple groups in Figures 2–4. Within each group it
counts once, using its score for the whole criterion. Figures 2–4 show groups
with at least ten prompts. Figure 5 includes all five difficulty levels.
Shading identifies L5, which has six prompts.

## Scope

These counts reproduce the figures from the archived assessments for 100
original and 20 supplementary prompts. The archive reports an issue with
problem text extraction in the original batch and incomplete evaluation logs
for the supplementary batch. This package reproduces the statistical summaries
and plots from the counts. It does not rerun or validate the underlying assessments.

The plotting code recreates the layout of the final artwork in Matplotlib.
It uses Arial when available, with Liberation Sans and DejaVu Sans as fallbacks.
Text spacing may vary by platform. The code runs offline once Matplotlib is
installed. Tested with Python 3.12 and Matplotlib 3.11.2.
