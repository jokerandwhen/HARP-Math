# A.2 Solving prompt (English)

Used by the SFT solving task. Output labels stay in Chinese to match the data format.

```text
Please solve the following Chinese high-school mathematics problem. Give the necessary computation or proof and all final answers. Provide the rationale first and then the answer; after finishing, output 【解答结束】 on a new line and stop immediately. Do not add further items or dialogue.
Problem: {complete stem, necessary options and all sub-questions}
```

Output contract: `解析：` followed by `答案：`, and `【解答结束】` as the last line; do not repeat the stem.
