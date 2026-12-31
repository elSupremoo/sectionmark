Answers, test split, 94 questions, ollama/qwen3:8b, search mode vector+rerank, second reading on. Commit e9c0281, 2026-12-30.

| measure | value |
| --- | --- |
| answerable | 75 |
| outside | 19 |
| answered | 0.973 |
| right | 0.800 |
| facts | 0.849 |
| citation_precision | 0.746 |
| citation_recall | 0.815 |
| branch_precision | 0.779 |
| branch_recall | 0.829 |
| wrongly_refused | 0.027 |
| correctly_refused | 0.526 |
| answered_but_outside | 0.316 |
| first_draft_rejected | 0.096 |
| ended_rejected | 0.000 |
| failed | 0.032 |
| rejected_drafts | 11 |
| median_seconds | 3.8 |
| p95_seconds | 9.9 |
| median_tokens_in | 6059.0 |
| repeated_requests | 33 |
| median_tool_calls | 3.0 |

Least free memory while it ran: graphics 4.5 GB, main 5.8 GB.

Why the checker rejected drafts:

| problem | times |
| --- | --- |
| quote is not in the paragraph | 8 |
| second reading objected | 2 |
| paragraph was not opened | 1 |

By kind of question:

| kind | questions | answered | right | facts | citation_precision | citation_recall | wrongly_refused | correctly_refused | first_draft_rejected |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| direct | 40 | 1.000 | 0.875 | 0.900 | 0.773 | 0.875 | 0.000 | - | 0.050 |
| near_miss | 14 | 1.000 | 0.786 | 0.857 | 0.702 | 0.786 | 0.000 | - | 0.071 |
| definition | 6 | 1.000 | 1.000 | 1.000 | 0.917 | 1.000 | 0.000 | - | 0.167 |
| table | 7 | 0.714 | 0.286 | 0.400 | 0.400 | 0.200 | 0.286 | - | 0.143 |
| multi | 5 | 1.000 | 0.600 | 0.600 | 0.640 | 0.700 | 0.000 | - | 0.200 |
| citation | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | - | 0.000 |
| outside | 19 | - | - | - | - | - | - | 0.526 | 0.158 |
