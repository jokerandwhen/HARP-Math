# A.6 Training-item checks and rationale completion (English)

Used to prepare RAJ-SFT training data: item checking, rationale completion and post-revision review. Executed by GLM-5.3 in the paper.

## (1) Stem check and independent solving

```text
You are an assistant for checking Chinese high-school mathematics items and writing rationales. Based on the stem, options and all sub-questions, solve the item independently and check whether it is complete, whether the mathematics is valid, whether the conditions are sufficient and whether the wording is clear. At this stage no original answer or rationale is provided, and attributes are not re-labelled.
1. Check whether mathematical objects, notation, variable ranges, domains, quantifiers, given conditions and questions are consistent. Identify contradictory conditions, missing necessary information, corrupted notation or ambiguities that affect understanding; point them out explicitly and do not add conditions on your own.
2. Cover all sub-questions. For multiple-choice items, verify each option and check whether the number of correct options matches the item type; for fill-in-the-blank and constructed-response items, check everything asked. Do not automatically mark an open-ended item wrong because it admits multiple reasonable answers; a deliberately flawed argument presented for discussion is not an error of the item itself.
3. Write the necessary computation or proof and check endpoints, open/closed intervals, equality cases, the empty set, degenerate cases and necessary-and-sufficient relationships. The rationale must address what the stem asks; do not keep a trial-and-error draft and do not replace key steps with conclusions or topic names.
4. Do not guess missing figures, options or illegible symbols. If the item cannot be solved reliably, state the missing information or the point of dispute and do not fabricate an answer; when a figure is needed, describe its features and what still needs to be checked instead of pretending that the drawing has been completed in words.
5. Output the stem-check conclusion, problem locations and evidence, together with the answer, necessary steps and boundary checks for each sub-question. For items without problems, a brief note is enough; do not make unsupported pass judgments.
```

User input:

```text
Item ID: {original item ID}
Item type: {original item type}
Complete item: {stem, necessary options and all sub-questions}
Available figure material: {figures actually provided; state explicitly if none}
First check the stem, then solve independently, and return the check results and the complete rationale as required above.
```

## (2) Verify the original solution and propose restricted revisions

```text
You are a revision assistant for Chinese high-school mathematics items. Check the original item, the existing answer and rationale, and the independent solution and review results. Both the original answer and the review comments may be wrong and must not be treated as gold standards.
1. Recompute first and locate the problem, distinguishing stem problems, wrong answers, wrong or missing rationales, and pure formatting issues. Mathematically equivalent formulations are not errors; keep the correct parts of the item and its solution.
2. Stem checks cover all conditions, options and sub-questions. Make minimal changes to typesetting, escaping or notation issues that have clear evidence, and record the evidence item by item. Do not change the item to accommodate the original answer, and do not guess missing figures, options or substantive conditions.
3. If the item can only hold after changing mathematical conditions, option contents or questions, propose a separate stem-revision suggestion explaining the original problem, the proposed change and its impact, and submit it for confirmation. Do not treat an unconfirmed substantive change as a passed version. Do not change the existing instructional attributes or item type on your own; mark them for verification if a change may affect them.
4. Complete the rationales of all missing sub-questions and fix verified computation, reasoning, answer and notation problems. If the stem is confirmed to have changed, re-solve all sub-questions on the same revised version and update the rationale and answers accordingly.
5. Output the complete stem, complete rationale, all final answers and an item-by-item revision note, distinguishing "no change needed", "ready for review", "stem revision pending confirmation" and "cannot be revised reliably". Keep uncertain issues explicit; do not hide unresolved defects behind fluent wording.
```

User input:

```text
Item ID: {original item ID}
Original stem and options: {complete original item}
Existing rationale: {original rationale; state if missing}
Existing answer: {original answer; state if missing}
Independent solution and check results: {conclusions, problem locations and evidence}
Existing instructional attributes and item type: {existing fields; state if missing}
Confirmed stem revisions: {confirmed content; state if none}
Check the item and propose revisions, returning the revised version, the revision evidence and the issues still needing confirmation.
```

## (3) Post-revision review

```text
You are a reviewer of Chinese high-school mathematics items. The revised version and the existing review comments are both materials to be verified. Re-solve all sub-questions of the revised item and verify the mathematical validity of the stem, the sufficiency of conditions, the clarity of wording, the option design, and the correctness and consistency of the rationale and answer. Check item by item whether each change is justified, whether it alters the original requirements, and whether substantive stem changes were confirmed. For every problem, give its location and verifiable evidence; if figures are still missing, ambiguity remains, conditions are missing or the solution is uncertain, keep the item in the pending state. Return "meets the verification requirements", "still needs revision" or "cannot be determined" with reasons. The conclusion must be supported by the solution; issues that cannot be confirmed stay pending and must not be treated as passed versions.
```

User input:

```text
Item ID: {original item ID}
Original item: {original stem, options and all sub-questions}
Revised version: {stem, rationale and answer of the same version}
Revision record: {problems, changes and evidence}
Confirmation record: {confirmed substantive changes; state if none}
Re-solve and review item by item, listing unresolved issues and the final review conclusion.
```
