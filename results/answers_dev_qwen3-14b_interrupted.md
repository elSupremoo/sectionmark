Interrupted: the GPU failed after 59 of 64 development questions. Not answered: q148, q149, q151, q154, q156. Development questions were used for tuning, so these figures are not a test result.

Answers, dev split, 59 questions, ollama/qwen3:14b, search mode vector+rerank, second reading on. Commit 615bde9, 2026-12-30.

| measure | value |
| --- | --- |
| answerable | 51 |
| outside | 8 |
| answered | 0.980 |
| right | 0.902 |
| facts | 0.920 |
| citation_precision | 0.900 |
| citation_recall | 0.860 |
| branch_precision | 0.920 |
| branch_recall | 0.880 |
| wrongly_refused | 0.020 |
| correctly_refused | 0.875 |
| answered_but_outside | 0.000 |
| first_draft_rejected | 0.068 |
| ended_rejected | 0.017 |
| failed | 0.000 |
| rejected_drafts | 6 |
| median_seconds | 5.7 |
| p95_seconds | 13.1 |
| median_tokens_in | 4939 |
| repeated_requests | 27 |
| median_tool_calls | 2 |

Why the checker rejected drafts:

| problem | times |
| --- | --- |
| second reading objected | 5 |
| quote too short | 1 |

By kind of question:

| kind | questions | answered | right | facts | citation_precision | citation_recall | wrongly_refused | correctly_refused | first_draft_rejected |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| direct | 31 | 0.968 | 0.935 | 0.967 | 0.933 | 0.867 | 0.032 | - | 0.032 |
| near_miss | 8 | 1.000 | 0.875 | 0.875 | 0.812 | 0.875 | 0.000 | - | 0.000 |
| definition | 5 | 1.000 | 1.000 | 1.000 | 0.900 | 0.800 | 0.000 | - | 0.000 |
| table | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | - | 0.333 |
| multi | 3 | 1.000 | 0.667 | 0.667 | 0.667 | 0.667 | 0.000 | - | 0.000 |
| citation | 1 | 1.000 | 0.000 | 0.000 | 1.000 | 1.000 | 0.000 | - | 0.000 |
| outside | 8 | - | - | - | - | - | - | 0.875 | 0.250 |
