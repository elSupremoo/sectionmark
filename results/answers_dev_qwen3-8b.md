Answers, dev split, 64 questions, ollama/qwen3:8b, search mode vector+rerank, second reading on. Commit e9c0281, 2026-12-30.

| measure | value |
| --- | --- |
| answerable | 51 |
| outside | 13 |
| answered | 0.980 |
| right | 0.804 |
| facts | 0.860 |
| citation_precision | 0.717 |
| citation_recall | 0.810 |
| branch_precision | 0.717 |
| branch_recall | 0.830 |
| wrongly_refused | 0.000 |
| correctly_refused | 0.692 |
| answered_but_outside | 0.308 |
| first_draft_rejected | 0.031 |
| ended_rejected | 0.016 |
| failed | 0.000 |
| rejected_drafts | 4 |
| median_seconds | 4.0 |
| p95_seconds | 7.5 |
| median_tokens_in | 5713.0 |
| repeated_requests | 20 |
| median_tool_calls | 3.0 |

Least free memory while it ran: graphics 4.5 GB, main 6.0 GB.

Why the checker rejected drafts:

| problem | times |
| --- | --- |
| quote is not in the paragraph | 3 |
| second reading objected | 1 |

By kind of question:

| kind | questions | answered | right | facts | citation_precision | citation_recall | wrongly_refused | correctly_refused | first_draft_rejected |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| direct | 31 | 1.000 | 0.903 | 0.935 | 0.737 | 0.871 | 0.000 | - | 0.000 |
| near_miss | 8 | 1.000 | 0.750 | 0.875 | 0.500 | 0.750 | 0.000 | - | 0.000 |
| definition | 5 | 1.000 | 0.800 | 0.800 | 1.000 | 0.800 | 0.000 | - | 0.000 |
| table | 3 | 0.667 | 0.333 | 0.500 | 0.500 | 0.500 | 0.000 | - | 0.333 |
| multi | 3 | 1.000 | 0.333 | 0.333 | 0.667 | 0.500 | 0.000 | - | 0.000 |
| citation | 1 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | - | 0.000 |
| outside | 13 | - | - | - | - | - | - | 0.692 | 0.077 |
