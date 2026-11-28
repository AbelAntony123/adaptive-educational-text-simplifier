# Adaptive Educational Text Simplification using LLMs: project report
_2026-11-28_

## Summary
24 real simplifications (8 passages x 3 levels) with `gemini-3.5-flash-lite`, prompt `2026-11-28.1`. 85 API requests, 89 seconds.

> Screenshots 1 to 11 and the phone view use demo (mock) data: invented example numbers, not results. Real results are in `results/experiment_gemini-3.5-flash-lite_2026-11-28.1.jsonl`.

## Results by level

| Level | Runs | PASS | FAIL | NOT RUN | No text | Readability (source to output) | Mean change | Similarity | Words out/in | Attempts | Requests |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Beginner | 8 | 8 | 0 | 0 | 0 | 49.1 to 63.3 | 14.1 | 0.98 | 1.00x | 1.0 | 32 |
| Intermediate | 8 | 8 | 0 | 0 | 0 | 49.1 to 51.2 | 2.1 | 0.98 | 1.02x | 1.4 | 27 |
| Advanced | 8 | 8 | 0 | 0 | 0 | 49.1 to -1.5 | -50.6 | 0.96 | 0.93x | 1.1 | 26 |

## Findings

- **24 of 24 runs produced text**; 24 passed every check, 0 failed a check and 0 could not complete verification (a Gemini server error interrupted the run). 0 run produced no usable text at all.
- **Beginner made text easier to read:** mean Flesch Reading Ease rose from 49.1 to 63.3 (+14.1), easier in 8 of 8 runs. **Intermediate** improved less (+2.1, easier in 6 of 8).
- **Advanced did not simplify by this measure:** mean readability fell from 49.1 to -1.5. This follows from its prompt (concise, precise academic wording with the technical terms kept) and the fact that the Advanced level has no simplification target. It is a design question for the project, not a measurement error: the example below shows the actual text.
- **Embedding similarity stayed high in every run that produced text:** the means were 0.98 (Beginner), 0.98 (Intermediate) and 0.96 (Advanced). Because the score is (cosine + 1) / 2, values near 1 are expected, and similarity does not prove that the meaning or the facts were kept.
- **The simplification check can pass while the Flesch score drops:** in 2 Beginner or Intermediate run(s) readability fell although the check passed (for example geography_nile at Intermediate: 59.9 to 47.8), because the average sentence got shorter and the check accepts either improvement. Requiring both, or weighting them, should be considered.
- **Empty or unchanged output:** no run ended with an empty or unchanged-text error.

## Fixes and re-run

Problems from the first round were fixed and the same 24 cases re-run.

- **Numbers check:** number words, "percent", "degrees Celsius" and thousand separators now count as equal to their digit forms ("seven to nine" matches 7 and 9; "two percent" matches 2%; "8849" matches 8,849). A number that is really missing still fails.
- **Unchanged output:** an unchanged text is now accepted when the source already reads as easily as the level requires (it is rejected otherwise). A rejected output is retried with feedback that quotes the level's own instruction.
- **Error reporting:** an "unchanged text" error that a later attempt recovers from is no longer shown next to a good result.
- **Not changed:** the Advanced level. What it should mean is a design decision for the project, so its behavior is unchanged.

| Level | Before (PASS/FAIL/NOT RUN/no text) | After | Mean readability change before | after |
|---|---|---|---|---|
| Beginner | 7/1/0/0 | 8/0/0/0 | 15.2 | 14.1 |
| Intermediate | 5/1/1/1 | 8/0/0/0 | 7.0 | 2.1 |
| Advanced | 7/0/1/0 | 8/0/0/0 | -48.4 | -50.6 |

## Limitations

- The fixes in section 5 were designed after looking at these same 24 cases, and the re-run used the same cases. The improvement therefore overstates how much better the system would do on new texts; a held-out set is needed.
- One model (gemini-3.5-flash-lite), one run per passage and level, 8 short passages: too small to draw statistical conclusions.
- The default model gemini-3.8-flash and gemini-3.5-flash were overloaded (HTTP 503/504) on the day of testing, which is why the lite model was used.
- Flesch Reading Ease and embedding similarity are automatic proxies. They do not prove that a learner understood the text. No human evaluation has been done yet.
- Gemini reviews its own output with the same model family, so its verdicts may share the model's blind spots.
- The passages were written for this project and are short general-knowledge texts; results on textbook or specialist material may differ.
- Free-tier Gemini content may be used by Google to improve its products, so only non-sensitive text was sent.

## Next steps

1. Decide with the team what Advanced should mean, and whether it needs a different target than readability.
2. Test on new passages that were not used to design the fixes, with a larger dataset and several repeats per case.
3. Compare against a plain one-shot prompt as a baseline, to show what the checks and retries add.
4. Add human evaluation (simplicity, meaning preservation, fluency) and report agreement between raters.
5. Compare more than one model, including a locally run open model.

## Screenshots

![Home screen and input](screenshots/01_home.png)
*Home screen and input.* Demo mode. The example in the header is a hand-written illustration, not model output.

![Result: original and simplified text](screenshots/02_result_texts.png)
*Result: original and simplified text.* Demo (mock) data, labelled MOCK DATA. The numbers and texts are invented examples.

![Verification table with check types](screenshots/03_verification_and_types.png)
*Verification table with check types.* Demo data. The Type column says where each check runs; in demo mode every check is 'Simulated'.

![Metrics](screenshots/04_metrics.png)
*Metrics.* Demo data. Readability, similarity, word counts and attempts.

![Word-by-word comparison](screenshots/05_word_by_word_changes.png)
*Word-by-word comparison.* Struck-through words were removed, underlined words were added.

![A failed verification](screenshots/06_verification_fails.png)
*A failed verification.* Demo scenario. The overall status is FAIL and the failing check is shown.

![Verification not run](screenshots/08_not_run_verification_card.png)
*Verification not run.* Demo scenario. The app says nothing was verified and never shows PASS.

![Missing metrics show as N/A](screenshots/09_missing_metrics_na.png)
*Missing metrics show as N/A.* Demo scenario. A missing value is never shown as zero.

![Quota error handled clearly](screenshots/10_quota_error.png)
*Quota error handled clearly.* Demo scenario. The error, advice on what to do, no simplified text, and NOT RUN.

![Session history and readability chart](screenshots/11_history.png)
*Session history and readability chart.* Demo runs; the chart labels each run as mock.

![Real-backend settings](screenshots/12_real_mode_sidebar.png)
*Real-backend settings.* The reuse and demo-fallback switches and the .env status (setting names only).

![A real Gemini result (Intermediate)](screenshots/14_real_result_badges_and_texts.png)
*A real Gemini result (Intermediate).* Real backend, gemini-3.5-flash-lite, sample text.

![Real verification with check types](screenshots/15_real_verification_types.png)
*Real verification with check types.* Three local checks (no API request) and two Gemini reviews.

![Real metrics](screenshots/16_real_metrics.png)
*Real metrics.* Computed from the real result.

![Repeat click reuses the saved result](screenshots/17_real_reused_result.png)
*Repeat click reuses the saved result.* Second click with the same text and level: REUSED RESULT, no new API requests.

![Phone-sized view](screenshots/13_phone_view.png)
*Phone-sized view.* Demo mode at 390 px width.

