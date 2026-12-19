# A.1 Item-generation prompt (English)

Used by the SFT generation task and test generation in `eval/gen_vllm.py`.
Output labels stay in Chinese so that the generated text matches the training data format.

```text
Please generate one Chinese high-school mathematics {item type} that satisfies the following requirements:
Knowledge point: {target knowledge points}.
Difficulty: {target level from L1 to L5} (L1 is the easiest and L5 the hardest).
Core mathematical competency: {target competencies}.
MATH task category: {target categories and names}.
Provide the complete item stem, rationale and answer, with clear mathematical notation, sufficient conditions and a correct answer. For a multiple-choice item, list all options in the stem. Generate only one item, in three sections: "题干：……
解析：……
答案：……". Start with the complete stem, then give the necessary computation or argument, and finally all final answers. Do not add further items, comments or dialogue. After all content, output 【命题结束】 on a new line and stop immediately; never output the end marker before the rationale or the final answer.
```

Placeholders:

| Placeholder | Values |
|---|---|
| `{item type}` | multiple-choice / fill-in-the-blank / constructed-response (in Chinese: 选择题 / 填空题 / 解答题) |
| `{target knowledge points}` | one or more high-school mathematics knowledge points |
| `{target level from L1 to L5}` | L1 / L2 / L3 / L4 / L5 |
| `{target competencies}` | mathematical abstraction, logical reasoning, mathematical modeling, intuitive imagination, mathematical operation, data analysis (multiple allowed) |
| `{target categories and names}` | A1–A3, B1–B2, C1–C3 (multiple allowed) |

Output contract: the three labels `题干：`, `解析：`, `答案：`, and `【命题结束】` as the last line.
