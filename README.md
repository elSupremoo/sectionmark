# sectionmark

sectionmark answers questions about OSHA's general industry standards
(29 CFR Part 1910) using only the text of the regulation. Every statement in an
answer cites the exact paragraph, such as 29 CFR 1910.147(c)(6)(i), and quotes
the words it relies on. If the model cites a paragraph it never opened, or a
quote that is not in the paragraph word for word, the answer is not shown. If
the regulation does not answer the question, it says so.

It is a Python service with a web page, a JSON and streaming API, and an MCP
server. The language model runs locally through Ollama or remotely through the
Claude API.

It is not legal or safety advice.

![The question form on the left. On the right, paragraph 1910.147(c)(6)(i) under the headings it belongs to, with the quoted words marked in yellow](docs/screenshots/paragraph.png)

| Dark | Phone width |
| --- | --- |
| ![The same page in dark mode](docs/screenshots/dark.png) | ![The same page at 390 px wide](docs/screenshots/phone.png) |

This is what a citation opens: the paragraph in its place in the regulation, with
the quoted words marked. An answer appears on the left, under the question.

## How a question is answered

```
question
   |
   v
 search  ----------------  SQLite: paragraphs, FTS5, vectors  (or PostgreSQL + pgvector)
   |  8 paragraphs, first words only
   v
 model  <-- open_paragraph, follow_reference, lookup_definition, search   (at most 8 turns)
   |
   |  submit_answer: statements, each with paragraph + quote
   v
 checker (plain code)      paragraph exists, was opened in this run, contains the quote
   |                       no: back to the model with the reason, at most twice
   v
 second reading (model)    sees only question, cited text and answer
   |                       no: back to the model with the reason
   v
 answer, or "Part 1910 does not answer this", or no answer
```

The search results show only the first words of a paragraph, and a paragraph
has to be opened before it can be cited. A citation in the question itself goes
straight to that paragraph.

The checker is ordinary code (`check.py`). It can prove that a quote is real. It
cannot tell whether the paragraph is about the right thing: during development
the model answered "the heaviest box one person may lift is 200 pounds" with a
correct quote about the strength of a crane guard. The second reading
(`reading.py`) exists for that. It is only as good as the model: the
default one catches little with it (see Results). The evaluation can also run
without it.

## Results

The files are in [`results/`](results), one JSON file with every question and one
table for each run. Nothing here was measured with Claude.

### Search

Share of the expected paragraphs found, 72 test questions:

| | first | top 5 | top 10 | MRR | median time |
| --- | --- | --- | --- | --- | --- |
| BM25 | 38% | 54% | 65% | 0.46 | 16 ms |
| vectors | 49% | 85% | 93% | 0.65 | 11 ms |
| BM25 + vectors | 49% | 77% | 81% | 0.62 | 23 ms |
| vectors + cross-encoder (default) | 58% | 83% | 92% | 0.70 | 287 ms |
| BM25 + vectors + cross-encoder | 58% | 83% | 88% | 0.70 | 298 ms |

Keyword search is the weakest, and adding it to the vectors makes them worse. The
questions say "forklift" where the text says "powered industrial truck". The
cross-encoder puts an expected paragraph first more often (58% against
49%), but it finds no more of them in the top 5 or 10, and it takes most of the
time. The default mode was chosen on the development questions, where its lead
was larger.

Leaving out the headings that are indexed with each paragraph lowers the
default's top 10 from 92% to 83%. Table look-ups are the hardest kind: 4
of 7 found in the top 10.

### Answers

`qwen3:8b`, 4-bit as Ollama ships it, over the 94 test questions, run once:

| Test questions | Result |
| --- | --- |
| right, of those that Part 1910 answers | 60 of 75 (80%) |
| wrongly refused, of the same | 2 of 75 (3%) |
| cited paragraphs that support the answer | 75% |
| refused, of those that Part 1910 does not answer | 10 of 19 |
| answered anyway, of the same | 6 of 19 |
| ended without an answer, of the same | 3 of 19 |
| median time for a question | 3.8 s |

Four out of five is not good enough to rely on without reading the paragraph, and
the refusals are worse. All 24 answers that did not come out right were read by
hand. Of the 15 questions that Part 1910 answers:

- 5 rest on a similar or neighbouring rule. The distance to an extinguisher for
  gasoline was given as 75 feet, which is the rule for paper and wood. It is 50.
- 5 are table look-ups. Two limits that are in the tables were refused as not
  covered, and three were looked up in the wrong table: the one next to it, the one
  for power companies, and the one for more than 600 volts.
- 3 leave out what was asked: one half of a two-part question, a number, or
  anything definite.
- 2 were marked wrong by the word match. One of them is right and the other nearly.
  The score was not changed.

Of the 19 questions outside Part 1910, 6 got an answer with a real quote about
something else. Asked how deep a trench may be before it needs protection, the
model cited the rule for repair pits in garages. Asked for the time limit of a
retaliation complaint, it gave the days an employer has to report lead
measurements. Another 3 ended without an answer after the last step.

The 60 answers counted as right were read too, without finding a wrong one, but 14 of
them also cite a paragraph that is not among the accepted ones.

The second reading was made for false answers like these. With this model it
objected to 2 drafts in the whole test and let all 6 through. During development
with `qwen3:14b` it had looked more useful. That model did better on the
development questions, which were also used to tune the prompt and the checks:

| 59 development questions, not a test | `qwen3:14b` | `qwen3:8b` |
| --- | --- | --- |
| right, of those that Part 1910 answers | 46 of 51 (90%) | 41 of 51 (80%) |
| wrongly refused, of the same | 1 of 51 (2%) | 0 of 51 (0%) |
| cited paragraphs that support the answer | 90% | 72% |
| refused, of those that Part 1910 does not answer | 7 of 8 | 5 of 8 |
| answered anyway, of the same | 0 of 8 | 3 of 8 |
| ended without an answer, of the same | 1 of 8 | 0 of 8 |
| median time for a question | 5.7 s | 4.0 s |

The larger model was not run on the test questions. Its development run stopped
after 59 of 64 when the graphics driver crashed: it leaves no room on a 12 GB card.
`qwen3:8b` is the default for that reason only, and nothing was tuned for it.

### Where the questions come from

The 158 questions in `eval/questions.jsonl` were written for this project from
the text of the regulation. They were not collected from people who work with
it, and no safety professional has reviewed them. A script checks that every
expected paragraph exists and contains the expected facts, and each one was read
against its question. The kinds are direct questions, near misses (a similar
rule exists for another machine or substance), definitions, table look-ups,
questions with two parts, questions that name a paragraph, and questions that
Part 1910 does not answer.

They were split before any tuning, by a hash of the section number, so that a
section is never on both sides: 64 for development and 94 for the test. The
search mode, prompt, checker messages and second reading were settled on the
development questions. Search was run twice over the test questions, once with
the headings and once without, and the answers once. The search figures cover the
questions that expect a paragraph and do not name it.

Some rules are stated in more than one place. Before any test answer existed, the
top results of three search modes were read for every question, and paragraphs
that answer it as well were added to the accepted ones.

Things to know when reading the numbers:

- An answer counts as right if it contains the expected fact (a number or key
  word, matched by a script) and cites a paragraph that supports it. For yes or
  no questions the word match is a weak test.
- One leak: before the questions were written, a search for the toluene limit
  was tried by hand and its failure led to indexing long tables row by row. A
  test question asks for the same limit.
- With 72 or 94 questions, a difference of a few points between two rows is noise.

## The parser

The text is the eCFR edition of December 1, 2026 (`data/raw`), 6.5 MB of XML. The
XML has no nesting: `(c)(4)(i)` is just a paragraph that starts with "(i)", and
"(i)" can be the letter after (h) or the first roman numeral. `parse.py` keeps
several readings of a section open at once and picks the one whose numbering has
the fewest gaps.

eCFR's site gives every paragraph an id of its own, which makes a good check
(`sectionmark eval parser`). Of the 16,958 numbered paragraphs there, 16,898 have the
same id here. The other 60 are lists inside a sentence, which stay part of their
paragraph. 90 ids exist only here; 50 of them are reserved paragraphs. For
definitions, 913 of eCFR's 940 terms have the same wording. Of 4,399 references
to other paragraphs, 130 have no target here.

Tables are kept, with their header, and cited by name ("1910.1000 Table Z-1").
Definitions have no marker in the CFR and are cited by their paragraph and term.
Appendices are listed by title, but their text is not indexed. Figures and
formulas are not reproduced; the page says when a paragraph has one and links to
eCFR.

## Search

Each paragraph is indexed together with the headings above it and the sentence
that introduces its list, because "(B) At least 6 inches" means nothing alone.
Long tables get one passage per row, written as "column: value".

- BM25 from SQLite's FTS5, with stemming
- vectors from `BAAI/bge-small-en-v1.5` (384 dimensions), compared exactly;
  with 17,495 passages there is no need for an approximate index
- reciprocal rank fusion of the two
- a cross-encoder, `ms-marco-MiniLM-L-6-v2`, that reorders the top 30

Both models run on the CPU through ONNX (`fastembed`). The default is vectors
plus the cross-encoder.

## Running it

Requirements: [uv](https://docs.astral.sh/uv/), and [Ollama](https://ollama.com)
with a model that can call tools.

```sh
uv sync
uv run sectionmark index          # about 4 minutes on a CPU, downloads 150 MB of models once
ollama pull qwen3:8b              # 5.2 GB
uv run sectionmark ask "How often do lockout procedures have to be inspected?"
uv run sectionmark serve          # http://127.0.0.1:8010
```

The model has to fit on the graphics card together with everything else that uses
it. `qwen3:8b` takes 5.9 GB with the default context, and a smaller
`SECTIONMARK_OLLAMA_CONTEXT` saves some. `qwen3:14b` is a 9.3 GB download. It filled a
12 GB card during development until the graphics driver crashed. `ollama stop qwen3:8b` gives the
memory back at once. Ollama's process also keeps earlier prompts in main memory,
up to 8 GB.

The page works without JavaScript. With it, the steps appear as they happen.

### API

```sh
curl -N "http://127.0.0.1:8010/ask?q=How+wide+can+a+fan+guard+opening+be"                              # server-sent events
curl -H "Accept: application/json" "http://127.0.0.1:8010/ask?q=How+wide+can+a+fan+guard+opening+be"   # one JSON answer
```

### With Claude

```sh
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
SECTIONMARK_PROVIDER=claude uv run sectionmark serve
```

The default is `claude-opus-5-6`, which needs 30-day data retention. Requests
opt in to the server-side fallback for refused requests. This provider is tested
with a fake transport that replies in the documented format. It has not been run
against the live API.

### MCP server

`uv run sectionmark mcp` offers the four look-up tools and `verify_quote` over
stdio, for any MCP client. All are read-only. For example:

```json
{
  "mcpServers": {
    "sectionmark": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/sectionmark", "sectionmark", "mcp"]
    }
  }
}
```

### PostgreSQL

```sh
uv sync --extra postgres
docker run -d --name sectionmark-pg -e POSTGRES_PASSWORD=dev -p 5433:5432 pgvector/pgvector:pg17
export SECTIONMARK_STORE=postgresql://postgres:dev@localhost:5433/postgres
uv run sectionmark index
```

The same store interface sits on `tsvector` and pgvector there. PostgreSQL ranks
words differently from BM25, so the keyword results differ. On
the development questions keywords alone find 35% in the top 10 there and 61% in
SQLite. The default mode does not use them and gives the same results on both.

### Settings

| Variable | Default | |
| --- | --- | --- |
| `SECTIONMARK_PROVIDER` | `ollama` | or `claude` |
| `SECTIONMARK_OLLAMA_MODEL` | `qwen3:8b` | |
| `SECTIONMARK_OLLAMA_CONTEXT` | `8192` | tokens; a longer conversation is refused |
| `SECTIONMARK_OLLAMA_URL` | `http://127.0.0.1:11434` | |
| `SECTIONMARK_CLAUDE_MODEL` | `claude-opus-5-6` | |
| `SECTIONMARK_STORE` | `data/sectionmark.db` | file or PostgreSQL URL |
| `SECTIONMARK_SEARCH_MODE` | `vector+rerank` | `bm25`, `vector`, `hybrid`, `hybrid+rerank` |
| `SECTIONMARK_SECOND_READING` | `on` | or `off` |
| `SECTIONMARK_MAX_STEPS` | `8` | turns of the model |
| `SECTIONMARK_TIME_LIMIT` | `180` | seconds for a question |

## Evaluation

```sh
uv run sectionmark eval parser                    # against eCFR's own list of paragraphs
uv run sectionmark eval questions                 # the question file against the text
uv run sectionmark eval retrieval --split test
uv run sectionmark eval answers --split test      # 13 minutes for qwen3:8b, picks up where it stopped
```

The last one keeps a local model busy for a long time, so it guards the rest of
the computer. It does not start with less than 4 GB of graphics memory (NVIDIA) or 3 GB of main
memory free, reads both every three seconds, and unloads the model and stops when
one falls below its limit. During the test run at least 4.5 GB of a 12 GB card and
5.8 GB of 16 GB main memory stayed free. `--min-free-gpu` and `--min-free-ram` change the limits.
It also rests a second between questions and reloads the model every five.

## Tests

```sh
uv run pytest
uv run ruff check .
```

The tests need no network and no model: a scripted provider stands in for the
model, and simple fakes for the embeddings and the cross-encoder. The store tests
also run against PostgreSQL in a container (Testcontainers) if Docker is running
and `uv sync --extra postgres` was done. Otherwise those 9 are skipped.
`SECTIONMARK_TEST_PG_URL` points them at an existing server instead.

## Limits

- One answer in five is wrong with the default model, often with a correct quote next
  to it. That is why the page shows the paragraph beside the answer.
- Questions that Part 1910 does not answer get a false answer too often.
- Only Part 1910 as of one date. No construction (Part 1926), recordkeeping
  (Part 1904), state plans or OSHA's letters of interpretation.
- Appendix text, figures and formulas are not searchable.
- One question at a time, without follow-up questions.
- No accounts, no rate limiting and no deployment configuration. It is made to
  run on one machine.

## License

MIT. See [LICENSE](LICENSE). The regulation is a work of the United States
government. Public Sans and Besley are under the SIL Open Font License; the
license files are next to the fonts.
