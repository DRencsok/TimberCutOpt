# Decisions during development

A log of the design decisions behind TimberCutOpt: what was decided, what else was considered, and what it costs. New entries go at the bottom.

## 1. Lengths are whole millimetres
**Context:** Lengths could be stored as floats (metres) or integers (millimetres).

**Decision:** All lengths and the kerf are `int` millimetres.

**Alternatives:** Floats in metres. Rejected, because rounding errors make fit checks like `used <= stock_length` unreliable, and CP-SAT only accepts integers.

**Trade-off:** No sub-millimetre precision, which a saw can't deliver anyway.

## 2. Kerf is modelled exactly
**Context:** Every saw cut turns 2–4 mm of wood into dust, which decides whether pieces fit.

**Decision:** A board holding *n* pieces uses `sum(lengths) + (n − 1) × kerf`. No cut is needed before the first piece, so a 2400 mm piece fits a 2400 mm board.

**Alternatives:** Ignore kerf, or add one kerf per piece. Both give wrong answers at the boundary: two 1200 mm pieces would wrongly fit a 2400 mm board with a 3 mm kerf, or a single 2400 mm piece would wrongly not fit.

**Trade-off:** A slightly more complex fit check, pinned down by boundary tests.

## 3. Inputs are immutable
**Context:** Greedy and CP-SAT will solve the same problem and be compared in a benchmark.

**Decision:** `Piece`, `StockLength` and `Problem` are frozen dataclasses holding tuples.

**Alternatives:** Plain mutable classes and lists. Rejected, because one solver could change the input (for example, sort it in place) and silently corrupt the comparison.

**Trade-off:** Callers must pass tuples. Type hints are not enforced at runtime, so a list can
still slip through.

## 4. Each section is solved separately
**Context:** Pieces can only be cut from stock of the same section (e.g. `47x100 C24`).

**Decision:** Pieces and stock are grouped by section, and each group is packed independently.

**Alternatives:** One big problem with a "same section" rule in the fit check. Rejected as more complex, with no benefit.

**Trade-off:** None in practice. Sections can never share a board, so splitting loses nothing and gives several smaller problems, which also helps CP-SAT.

## 5. Custom errors share one base class
**Context:** Invalid input must be reported clearly to CLI and API users.

**Decision:** `NoStockForSectionError` and `PieceTooLongError` subclass `CutOptError`, which subclasses `ValueError`.

**Alternatives:** Plain `ValueError` everywhere. Rejected, because callers couldn't tell the cases apart, and tests couldn't prove the right error was raised.

**Trade-off:** One extra module (`errors.py`).

## 6. No pieces returns an empty list, and impossible input raises
**Context:** Edge cases need defined behaviour.

**Decision:** Raise only when there is no sensible answer: a piece longer than any stock of its section, or a section without stock. An empty cut list returns `[]`, meaning "buy nothing".

**Alternatives:** Raise on empty input. Rejected, because it forces every caller into a `try/except` for a valid situation (like `sum([])` returning `0`).

**Trade-off:** User-facing messages such as "your cut list is empty" belong in the CLI or API layer, not in the solver.

## 7. Packing and shrinking are separate functions
**Context:** The solver both decides which pieces share a board and which stock length each board is cut from.

**Decision:** `_pack` does first-fit packing for one section; `_shrink` post-processes the boards. `greedycut` coordinates: validate, group, pack, shrink.

*Changed by decision 39: a split step (`_split`) now runs after shrink.*

**Alternatives:** One function doing everything. Rejected as harder to read, test and extend.

**Trade-off:** Two passes over the boards, which costs nothing noticeable.

## 8. Boards are shrunk after packing, not during
**Context:** `_pack` always opens the longest stock board, which wastes timber on boards that end up half empty.

**Decision:** After packing, each board moves to the shortest stock length that still fits its contents.

**Alternatives:** Choose the board size while packing. Rejected, because a board's final contents aren't known until packing ends.

**Trade-off:** Cheap and simple, but not optimal: a smarter packing could plan around short boards from the start. CP-SAT is expected to do better here, and the benchmark will show by how much.

*Changed by decision 39: after shrinking, a board can also be split into several shorter boards.*


## 9. Tests are split into invariants, behaviour and solver-specific checks
**Context:** Several solvers (FFD and CP-SAT) must all produce valid plans.

**Decision:** Every test result goes through `assert_valid`, which checks that no board overflows, no board mixes sections, and no piece is lost or duplicated. "What" tests (board counts, errors) are meant to be shared between solvers. "How" tests (exact first-fit placement) stay solver-specific. `make_problem` and `solve` helpers keep tests short.


**Alternatives:** Only assert specific outputs. Rejected, because a result can have the right
board count and still be physically impossible.

**Trade-off:** The invariant recomputes the used length independently of the solver, so a bug in the solver's formula can't hide.


## 10. Metrics is a frozen dataclass with derived waste
**Context:** The CLI, the API and the benchmark all need the same summary of a cutting plan.

**Decision:** `Metrics` is a frozen dataclass storing only the raw facts (board count, timber bought, timber in pieces, shopping list). `waste` and `waste_percent` are computed as properties.

**Alternatives:** Return a dict, or store waste as fields. Rejected: a dict has no fixed field names or autocomplete, and stored waste values could disagree with the totals.

**Trade-off:** Waste is recalculated on every access, which costs nothing at this size. Waste includes kerf dust, since that timber is bought but never becomes a piece. Rounding happens only when displaying.

## 11. Metrics are built with a classmethod, independent of the solver
**Context:** Metrics must work on results from FFD and CP-SAT alike.

**Decision:** `Metrics.from_boards(boards)` is an alternative constructor that takes only a list of boards. It knows nothing about how they were produced.

**Alternatives:** A plain `summarize(boards)` function (equally valid), or metrics computed inside each solver (rejected: duplicated code, and the benchmark couldn't compare solvers fairly).

**Trade-off:** None notable. Construction lives next to the data it produces, and an empty plan gives zero metrics instead of a division-by-zero crash.

## 12. CSV input is validated at the file level
**Context:** cut lists come from users, often exported from Excel.

**Decision:** read with utf-8-sig (handles Excel's hidden marker), strip spaces from header names, require the four columns but allow extra ones (e.g. notes), and report bad values with their row number. read_cut_list returns one Piece per row; quantities are expanded later by the solver.

**Alternatives:** regex-validate the section format (rejected, because sections are free labels like KVH 60x120), or fail on extra columns (rejected as unfriendly).

**Trade-off:** the format is permissive, so a typo in a section name creates a separate section instead of an error.

## 13. The core has no web dependencies
**Context:** The optimizer will be used from a CLI, a REST API and a benchmark.

**Decision:** The core package (`src/cutopt/`) never imports Django or any other web library.
It takes Python objects in and returns Python objects. The dependency goes one way only:
`api/` imports `cutopt`, never the other way round. Each entry point (CLI, API, benchmark) is a
thin layer that wires the same core modules together.
**Why:**
- **Lightweight to use:** the CLI, or calling `greedycut` from a script, doesn't require
  installing Django and its stack.
- **Easy to test:** the whole test suite runs with no server or database.
- **Replaceable front end:** switching from Django to another framework (e.g. FastAPI) would
  only touch `api/`; solvers, models and metrics stay unchanged.
- **Clear boundaries:** web concerns (HTTP, JSON, authentication, databases) stay in the web
  layer, and optimisation stays in the core.

**Alternatives:** Build the solver inside the Django project. Rejected: every use of the solver
would then need Django, and tests would need its setup.
**Trade-off:** The CLI ships inside the package, so the core does depend on the small CLI
libraries `typer` and `rich`, plus OR-Tools for the CP-SAT solver (see decision 15). Django will
go into a separate dependency group, not the core dependencies.

## 14. CP-SAT runs greedy first and uses its board count as a ceiling
**Context:** The CP-SAT model needs a fixed number of boards up front: one yes/no variable per piece × board. Too few boards could cut off the best plan; too many slow the solver down.

**Decision:** `cp_sat` calls `greedycut` first and, per section, uses greedy's board count as the maximum number of boards. Greedy's plan is one valid way to fill that grid, so CP-SAT's best answer can never be worse than greedy's. Unused boards stay empty, which means "don't buy".
Calling greedy also validates the input, so both solvers raise the same errors.
**Alternatives:**
- One board per piece (always enough, needs no greedy). Rejected: the grid grows as n × n (28 × 28 = 784 boxes instead of 28 × 9 = 252 for the shed), and the extra columns add many duplicate copies of the same plan (symmetry) for the solver to search through.
- Move expansion and validation out of `greedycut` into shared helpers. Rejected for now: it still doesn't give a board count.

**Trade-off:** CP-SAT depends on greedy, so a greedy bug can affect both. Greedy takes milliseconds, so it barely affects CP-SAT's runtime in the benchmark.

*Changed by decision 39: the board cap now comes from greedy's total length, not its board count.*

## 15. OR-Tools is a required dependency
**Context:** `cp_sat.py` imports OR-Tools at the top of the module. As an optional extra, a plain install would crash with an `ImportError` as soon as `cp_sat` is imported, even for users who only want greedy.

**Decision:** `ortools` is in the core `dependencies`, so every install can use both solvers.

**Alternatives:** Keep it as an optional `cpsat` extra and import it lazily, with a clear error when it's missing. Rejected for now: CP-SAT is a main feature of the project, not an add-on, and the extra adds import guards and an install step to remember.

**Trade-off:** The install gets heavier: OR-Tools is a ~25 MB wheel and pulls in `numpy`, `pandas`, `protobuf` and `absl-py`. This doesn't conflict with decision 13, which is about keeping web libraries out of the core. OR-Tools is part of the optimisation itself.

## 16. `--time-limit` only applies to CP-SAT
**Context:** CP-SAT can run for a long time on large cut lists, so the CLI needs a way to cap its runtime. Greedy finishes in milliseconds and has no time limit parameter.

**Decision:** `solve` has a `--time-limit` option in seconds. The CLI passes it only when the solver is `cp_sat`. With `greedy` it is silently ignored. When the option is left out, `cp_sat` uses its own default (10 s).

**Alternatives:**
- Give every solver a `time_limit` parameter. Rejected: greedy would take an argument it never uses.
- Reject or warn about `--time-limit` with greedy. Rejected as unfriendly: the option does no harm there, and scripts can pass the same flags whichever solver they use.

**Trade-off:** The CLI has to know which solver takes which option. That's fine with two solvers.

*Changed by decision 42: the core's `solve()` decides which solver takes `time_limit`, so the CLI passes it whatever the solver.*

## 17. Benchmark dependencies go in a `bench` extra
**Context:** The benchmark needs a table library to collect results and a plotting library for the charts in the README.

**Decision:** pandas and matplotlib are in an optional `bench` group, installed with `uv sync --extra bench`. pandas collects the result rows and writes the CSV; matplotlib draws the charts as PNG files.

**Alternatives:** Plotly. Rejected: its charts are interactive HTML, which GitHub doesn't render in a README, and saving them as PNG needs another heavy dependency (`kaleido`). It may still suit the planned web frontend.

**Trade-off:** One more install flag to remember. `uv sync --extra dev` alone removes the benchmark libraries again.

*Changed by decision 24: `bench` is now a dependency group, installed with `uv sync --group bench`.*

## 18. Solvers are timed from outside
**Context:** The benchmark compares runtimes, and a single measurement is noisy (other programs, first-call setup).

**Decision:** `benchmarks/timing.py` times a solver from outside with `perf_counter`, around the solver call only. Each solver first solves a tiny warm-up problem untimed, then runs `repeats` times; the median time and the last run's plan are returned. The solvers themselves contain no timing code.

**Alternatives:**
- Time the whole script. Rejected: it would include imports, problem generation and plotting.

**Trade-off:** CP-SAT can return a different plan on each run, so "the last run's plan" is a choice, not the only right answer. CP-SAT's time includes the greedy run it starts with (decision 14).

## 19. Results come from seeded random problems
**Context:** The benchmark needs problems to solve, and the choice of problems affects the conclusion.

**Decision:** The published results come only from random problems. `random_problem(n_pieces, seed)` uses its own `random.Random(seed)`, so every problem can be recreated exactly from its size and seed. Each problem has one section, quantity 1 per piece and lengths from 300 to 3000 mm in steps of 50. `hardcoded_problems()` stays in `benchmarks/problems.py` as a pipeline check: its answers are known in advance, so wrong numbers point to a bug in the benchmark.

**Alternatives:** Use hand-made problems for the results. Rejected: they are biased. `greedy_loses` was found by searching for a problem where greedy does badly, so including it would make greedy look worse than it is.

**Trade-off:** One section and quantity 1 are less realistic than a real cut list with repeated pieces, and the length range affects how hard the problems are. Both are stated next to the results.

## 20. Two solvers only, no Best-Fit
**Context:** Best-Fit Decreasing was planned as a second heuristic next to First-Fit Decreasing.

**Decision:** The project has two solvers: one heuristic (First-Fit Decreasing) and one exact solver (CP-SAT). Best-Fit is dropped.

**Alternatives:** Implement Best-Fit as well. Rejected: on 1D problems it gives almost the same results as First-Fit (the same worst-case guarantee, and usually the same board count or one apart), so a third line would sit on top of greedy's in the charts.

**Trade-off:** None for the benchmark question. If wanted later, Best-Fit would only need a new packing function (it can reuse `_shrink`, decision 7) and one entry in `SOLVERS`.

## 21. CP-SAT starts from greedy's plan and never returns a worse one
**Context:** CP-SAT already runs greedy first (decision 14), but it started its search from nothing. On large problems it could run out of time before finding a plan as good as greedy's.

**Decision:** Greedy's plan is passed to CP-SAT as a hint: every piece × board variable and every board × stock length variable gets the value greedy chose. After solving, if CP-SAT's total stock length is still larger than greedy's, greedy's boards are returned for that section.

**Alternatives:**
- No hint. Rejected: CP-SAT has to find a first good plan by itself, which gets slower as problems grow.
- Hint only the piece placement. Rejected: a partial hint is harder for the solver to complete, and the stock length of each board is known from greedy anyway.

**Trade-off:** The benchmark showed the same plans with and without the hint on every problem. The hint only changed runtimes: up to ~4.6× faster when CP-SAT proves the best plan before the limit (50 pieces seed 1: 4.65 s → 1.01 s, `shed`: 1.09 s → 0.25 s). Runs that hit the time limit still hit it, because the time goes into *proving* the plan is optimal, which a hint doesn't help with. The extra check makes "never worse than greedy" a guarantee instead of an expectation.

## 22. The benchmark uses a fixed 30 s time limit and fewer repeats
**Context:** The benchmark is extended to 100, 250 and 500 pieces. With the CLI default of 10 s (decision 16), most CP-SAT runs on large problems stop at the limit, and repeating a run that hits the limit only measures the limit again.

**Decision:** The benchmark gives CP-SAT a fixed 30 s limit for every size. CP-SAT is timed over 2 repeats instead of 5, and greedy keeps 5, because its microsecond timings are the noisy ones. The CLI default stays at 10 s. The time limit is stated next to the results.

**Alternatives:**
- Keep 10 s. Rejected: large problems would barely get a chance to improve on greedy's starting plan.
- Scale the limit with problem size. Rejected: the runtime chart would mix different limits, and it is harder to explain than one number.
- Keep 5 repeats for both. Rejected: at 30 s per timed-out run the benchmark would take far longer without telling us more.
- 2 repeats for both. Rejected: greedy's runs take microseconds, so its median needs more samples, and they cost nothing.

**Trade-off:** The benchmark results are from a 30 s limit, so a CLI user with the default 10 s may get slightly worse plans on large cut lists. The limit applies per section, so a cut list with several sections can run for a multiple of it (the random problems have one section, decision 19). The benchmark needs its own solver table instead of reusing `SOLVERS`.

## 23. Benchmark charts show the median over seeds, on a log size axis
**Context:** Each size and solver has 3 runs (one per seed), and the README needs one point per pair.

**Decision:** `benchmarks/plot.py` groups the results by size and solver and takes the median. It draws two PNGs: waste and runtime. Both use a log x-axis with ticks at the benchmarked sizes; the runtime chart also uses a log y-axis, because greedy and CP-SAT are up to six orders of magnitude apart. A dashed line marks the CP-SAT time limit.

**Alternatives:**
- The mean. Rejected: one timed-out run pulls the 25-piece CP-SAT runtime from ~0.1 s to ~10 s, a value no run actually had.
- Plot every run as a point. Rejected as cluttered with 3 points per size and solver.
- One figure with two panels. Rejected: two separate images stay readable on GitHub and allow text between them.

**Trade-off:** The median hides the worst run. One 25-piece CP-SAT run hit the 30 s limit, but the chart shows ~0.1 s. A min–max band could show the spread later.


## 24. Dev and benchmark tools are dependency groups, not extras
**Context:** `dev` and `bench` were optional extras (decision 17). Extras are published with the package, so a user could run `pip install cutopt[dev]`, which makes no sense: these tools are only for working on the repository, and `benchmarks/` isn't even in the wheel. `uv sync` also removes everything not requested, so `uv sync --extra bench` uninstalled pytest and ruff.

**Decision:** `dev` and `bench` are `[dependency-groups]` (PEP 735). They are never published. uv installs `dev` by default, so `uv sync` sets up a contributor environment and `uv sync --group bench` adds the benchmark libraries without removing the dev tools. `ipykernel` was removed from `dev`: it was only used for local scratch work and pulls in all of IPython. Version floors are loose (`pandas>=2.2`, `matplotlib>=3.8`) like the core dependencies; `uv.lock` pins the exact versions.

**Alternatives:** Keep the extras and document `uv sync --all-extras`. Rejected: it fixes the uninstall surprise but still publishes extras no user needs.

**Trade-off:** Dependency groups need a recent installer (uv, or pip 25.1+ with `--group`). Older pip can't install them, which only affects contributors, not users of the package.

## 25. The API's time limit is a budget for the whole request
**Context:** `cp_sat` applies its time limit to each section separately (decision 22). The CLI runs on the user's own machine, so it has no upper limit. The API runs on a shared public server, where a cut list with several sections could keep a worker busy for a multiple of the limit, longer than the server's request timeout (gunicorn's default is 30 s).

**Decision:** In the API, `time_limit` is the budget for the whole request, at most 20 s. The view divides it equally between the sections and passes that share to `cp_sat`. The ceiling lives in the API serializer, not in the core or the CLI.

**Alternatives:**
- Keep the time limit per section, as in the CLI. Rejected: the runtime of a request would grow with the number of sections, which a client can't predict and the server can't bound.
- Cap the number of sections instead. Rejected: it rejects valid cut lists to work around a timing problem.
- Give each section a share proportional to its number of pieces, or pass unused time on to the next section. Rejected for now: both need changes to `cp_sat` in the core, and an equal split is easy to explain.

**Trade-off:** An equal split is not the best use of the budget. A small section that finishes early leaves its time unused, while a large section might have used it. The same `time_limit` value means different things in the CLI (per section) and the API (per request), which the API documentation has to state. The total runtime is slightly above the budget, because greedy runs first and the request has to be parsed and answered.

## 26. API input is capped
**Context:** The API is public. `quantity` is expanded into single pieces before solving, and the CP-SAT model grows with pieces × boards. Without limits, a single request with `"quantity": 1000000000` uses up a worker's memory or blocks it for a long time, and the time limit doesn't help, because expanding the pieces and building the model happen before the solver starts.

**Decision:** The API serializers reject requests with more than 500 pieces in total after expanding quantities, more than 10 stock lengths, lengths over 20000 mm or a kerf over 20. The piece, stock-length and length caps are settings (`CUTOPT_MAX_PIECES`, `CUTOPT_MAX_STOCK_COUNT`, `CUTOPT_MAX_LENGTH`) read from environment variables, so they can be changed on the server without a code change. Like the time limit, the caps live in the API, not in the core or the CLI.

**Alternatives:**
- No caps, rely on the time limit. Rejected: the time limit doesn't cover expanding the pieces or building the model.
- Caps in the core. Rejected: the CLI runs on the user's own machine, where a large job only costs the user's own time.
- A lower cap for CP-SAT than for greedy. Postponed until CP-SAT is optimised and its runtime measured.

**Trade-off:** Very large real cut lists are rejected and would have to be split into several requests. The limits are estimates, not measurements.

## 27. Requests are throttled per IP
**Context:** The caps (decision 26) limit the cost of one request, but not how many requests arrive. One client could keep every worker busy by sending CP-SAT requests one after another.

**Decision:** DRF's `AnonRateThrottle` allows 20 requests per minute per IP address, set through `CUTOPT_THROTTLE_RATE`. Further requests get `429 Too Many Requests` with a `Retry-After` header. `NUM_PROXIES` is read from `CUTOPT_NUM_PROXIES`, so the real client IP is taken from the end of `X-Forwarded-For` behind the host's proxy. It is 0 locally and must match the number of proxies in production. Tests clear the cache before each test, so the throttle never blocks them. On Render it is 3 (client, Cloudflare, Render's load balancer), found by logging `X-Forwarded-For` with gunicorn's `--access-logformat`.

**Alternatives:**
- No throttle. Rejected, for the reason above.
- Throttle at the host or a CDN such as Cloudflare. Rejected for now: not every host offers it, and it can't be tested locally.
- A separate, stricter rate for CP-SAT. Postponed, like the CP-SAT cap in decision 26.

**Trade-off:**
- The throttle counts requests, not CPU time, so 20 CP-SAT requests cost far more than 20 greedy ones.
- The counters live in each gunicorn worker's local memory cache, so the real limit is about workers × rate. A shared cache (Redis) would fix this.
- Users behind one shared IP (an office, a school) share one limit.
- It protects against one client, not against a distributed attack from many IPs.
- A wrong `NUM_PROXIES` either makes all users share one limit (too low) or lets clients fake their IP (too high).

## 28. Production settings come from environment variables with safe defaults
**Context:** The same `settings.py` runs locally, in the tests and in production. 

**Decision:**
- `DEBUG` is off unless `DJANGO_DEBUG=True` is set.
- With `DEBUG` off, settings refuse to load without `DJANGO_SECRET_KEY` (`ImproperlyConfigured`).
- `ALLOWED_HOSTS` comes from `DJANGO_ALLOWED_HOSTS`, defaulting to `localhost,127.0.0.1`.
- Django trusts the host proxy's `X-Forwarded-Proto` header, and cookies are HTTPS-only.
- The HTTPS redirect has its own variable, `DJANGO_SECURE_SSL_REDIRECT`, instead of following `DEBUG`, because tests run with `DEBUG=False` and every test request would get a 301.
- Tests get a fake secret key from `pytest-env` in `pyproject.toml`. It can't be set in `conftest.py`, because pytest-django loads the settings before it reads `conftest.py`.
- HSTS is left out until the API has its own domain.

**Alternatives:**
- Separate `settings/dev.py` and `settings/prod.py`. Rejected: more files for a handful of differences.
- `django-environ`. Rejected: another dependency for what `os.environ` already does.
- `DEBUG` on by default. Rejected: a forgotten variable in production would show debug pages, with settings and local variables, to anyone.

**Trade-off:** Local development needs `DJANGO_DEBUG=True` set in the terminal, and running production commands locally (`check --deploy`, `collectstatic`) needs a secret key. A missing variable in production stops the app at startup instead of failing silently later, which is intended.

## 29. Gunicorn and whitenoise serve the API
**Context:** `runserver` is for development only. With `DEBUG` off, Django serves no static files, so the admin and the browsable API would load without their CSS and JavaScript.

**Decision:**
- The API runs on gunicorn with 2 sync workers and a 60 s timeout. The timeout is longer than the 20 s request budget (decision 25) plus greedy and overhead, and replaces the 30 s default mentioned there.
- Gunicorn is installed only on non-Windows systems (`sys_platform != 'win32'`), because it doesn't run on Windows. Locally it is run through Docker.
- Whitenoise serves the static files from the app itself. `collectstatic` copies them into `api/staticfiles/` (not committed), with gzip and brotli versions written by `CompressedStaticFilesStorage`.

**Alternatives:**
- nginx in front of gunicorn for static files. Rejected: one more service to configure and run.
- S3 or a CDN for static files. Rejected: too much setup for a few admin and DRF files.
- An ASGI server such as uvicorn. Rejected: the API is synchronous and CPU-bound, so async brings nothing.

**Trade-off:** Only 2 requests are handled at once, and a third waits in the queue. More workers need a bigger plan (`WEB_CONCURRENCY`). Gunicorn can't be tried on Windows without Docker.


## 30. JavaScript hooks are ids, data- attributes and templates, never classes
**Context:** CSS and JavaScript both need to find elements on the page. If both use the same class names, renaming a class for the look breaks the behaviour without any warning.

**Decision:** Class names are for CSS only. The JavaScript finds elements by `id` or `data-` attribute, and creates new elements only by cloning a `<template>` from the page. It never writes or queries a class name. This includes the cutting diagram: the ruler ticks, the board segments and the edges of a stack each have their own template. Every id, data- attribute and template is listed in a comment at the top of `index.html`.

**Alternatives:**
- `js-` prefixed classes. Rejected: they mix the two jobs in one attribute, and data- attributes can carry a value (`data-action="add-piece"`, `data-error-for="length"`).
- Let the JavaScript build the board segments by class name. Rejected: it was the first draft, but it made the board's class names part of the JavaScript's contract.

**Trade-off:** More templates in the HTML, and the JavaScript sets lengths through `style="--len: …"` instead of choosing classes. In return the CSS can be restyled freely as long as the ids, data- attributes and templates stay.

## 31. Boards are drawn by the CSS from lengths in millimetres
**Context:** The cutting diagram draws every board to one scale, so a 3600 mm board is 60% as wide as a 6000 mm board, and each piece inside it is in proportion.

**Decision:** The diagram is plain elements in a flex row, not a canvas or SVG. The JavaScript passes only millimetres: `--scale` (the longest stock length) on the plan, `--stock` on each stack and `--len` on each segment. The CSS computes the widths with `calc()`. A saw cut is never drawn thinner than a line (`--kerf-min`), because 3 mm at this scale is a third of a pixel; pieces shrink slightly and the offcut takes the rest. Container queries hide a piece's name, then shrink its length, when the piece itself gets too narrow. A stack of identical boards is drawn once, with the edges of the boards under it.

**Alternatives:**
- SVG. Rejected: text inside an SVG doesn't wrap or hide by width, and screen readers handle it worse than an element with `role="img"` and an `aria-label`.
- Canvas. Rejected: nothing to style or inspect, and it has to be redrawn by hand on every resize.
- Compute percentages in JavaScript. Rejected: the same formula would live in two places.

**Trade-off:** The drawing isn't exact at small widths: a saw cut is wider than to scale and pieces are slightly narrower. The numbers on the board are always exact.


## 32. The invalid-input banner sits above the cut list
**Context:** When the API rejects the input (issue #16), the user has to see why. Some problems belong to one field, others to the whole cut list (too many pieces in total).

**Decision:** A banner at the top of the form lists every problem. Messages for one field also appear under that field, which gets a heavy red border. The banner uses the same look as an invalid field, paper with a heavy red border, so both read as the same kind of problem. It lives in the form, so it can show together with any state on the right.

**Alternatives:** The banner in the right column, with the other states. Rejected: the problem is in the form, and on a phone the right column sits below it, out of sight.

**Trade-off:** The banner pushes the cut list down while it shows.

## 33. The fonts are served with the page
**Context:** The design uses Barlow and Barlow Condensed.

**Decision:** Five WOFF2 files (Latin subset) are in `frontend/fonts/` with their SIL Open Font License, and are loaded with `@font-face` and `font-display: swap`.

**Alternatives:** Google Fonts. Rejected: a request to a third party on every visit.

**Trade-off:** About 110 KB in the repository, and new weights have to be added by hand.

## 34. CSS values come from tokens
**Context:** A page with many components drifts when every rule picks its own sizes and colours.

**Decision:** Every colour, size, space and line weight is a custom property on `:root`. A raw number in a rule is treated as a bug. The exceptions are `0`, `100%`, `100vh` and the ratios inside `calc()`, plus three places that can't use tokens: `@font-face` (custom properties don't work there, so the weights are written out), media and container queries (same reason), and `.visually-hidden` (a fixed idiom whose `1px` isn't a design value). A token belongs to what its name says: space tokens are only for gaps, padding and margins, and a component doesn't borrow another component's size token. The rules are written at the top of `styles.css`.

**Alternatives:** A CSS preprocessor such as Sass. Rejected: a build step for something custom properties already do, and they can change at a breakpoint without repeating rules.

**Trade-off:** More tokens than a looser style would need, for example separate tokens for the ruler height and the control height, even though both are 44 px today.

## 35. The core cleans section names
**Context:** A section is free text, and pieces are only cut from stock with exactly the same section (decision 4). `47x100 C24`, `47x100 c24` and `47x100  C24` were three different sections, so their pieces went onto separate boards and the user bought more timber than needed.

**Decision:** `Piece` and `StockLength` clean their section in `__post_init__`, using one function in `models.py`: trim the ends, collapse runs of spaces into one, uppercase everything, then turn an `X` between two digits back into `x`. The rest of the core, the CLI and the API only ever see the cleaned name, and the plan, the shopping list and the API response show it.

**Alternatives:**
- Clean in the frontend. Rejected: the CLI and anyone calling the API directly would still get the old behaviour.
- Clean in `io.py` or the API serializer. Rejected: the API builds `Piece` objects without going through `io.py`, so the rule would have to live in two places and could drift apart.

**Trade-off:** The user sees the cleaned name, not what they typed. Sections that differ only in case or spacing can't be kept apart, and the rule can't tell when an uppercase letter was meant.

## 36. Plan cuts sends the solve at once; a health check only decides the waking message
**Context:** The API runs on Render's free tier, which sleeps after about 15 minutes idle and takes 30–60 s to start again. While it starts, Render holds requests open instead of failing them. The user should see why the first plan is slow, but a warm server shouldn't be slowed down to find out.

**Decision:** The page pings `/api/health/` once on load to start the server waking. On submit, the solve request is sent straight away, together with a second health check that has a 2 s timeout. If that check times out or isn't OK, `#state-waking` is shown. It is hidden again when the solve request comes back, whether it succeeded or failed. The health check never delays the solve.

**Alternatives:**
- Wait for the health check, then send the solve. Rejected: an extra round trip on every plan, even when the server is awake.
- Show the waking message from a flag set by the ping on page load. Rejected: the server can go back to sleep while the page stays open, so the flag goes stale.
- Show the waking message whenever the solve takes long. Rejected: a Thorough plan legitimately takes up to 10 s, so slow doesn't mean asleep.

**Trade-off:** Two requests per plan instead of one. A slow but awake server can flash the waking message briefly.

## 37. The frontend is a separate static site without a build step
**Context:** The frontend is plain HTML, CSS and JavaScript modules. It has no Python code and needs no server of its own, only something that hands out its files.

**Decision:** The `frontend/` folder is deployed as its own Render static site, exactly as it is in the repository: no build command, no bundler and no Docker image. It talks to the API through `API_URL` in `config.js`, and the API allows its address in `DJANGO_CORS_ALLOWED_ORIGINS`. Each side only reacts to its own changes:
- The static site's build filter includes only `frontend/**`.
- The API service's build filter ignores `frontend/**`, so a CSS change doesn't redeploy the API and restart it.
- The CI workflow has `paths-ignore: frontend/**`, so a push that only touches the frontend doesn't run the Python lint, tests and Docker build for nothing.

**Alternatives:**
- Serve the frontend from Django, inside the API's Docker image. Rejected: every frontend change would rebuild and redeploy the API, and the page would be down whenever the free API instance is asleep.
- A bundler such as Vite. Rejected: the browser already loads ES modules, and custom properties do what a preprocessor would (decision 34), so a build step adds tools without adding anything to the page.

**Trade-off:** Two services and two URLs instead of one, so the API needs CORS (and `Retry-After` exposed, so the countdown can read it). The frontend has no automated checks in CI. A push that changes both `frontend/` and Python files still runs the whole workflow, because `paths-ignore` only skips it when every changed file matches.

## 38. The health endpoint is not throttled
**Context:** The page calls `/api/health/` once when it loads and once with every plan (decision 36). The API allows 20 requests per minute per IP (decision 27).

**Decision:** `HealthView` sets `throttle_classes = []`, so health checks never count towards the limit. Only the solve requests do.

**Alternatives:** Throttle it like every other endpoint. Rejected: on a slow connection, or while the server is waking, a user reloads the page several times, and every reload would use up part of the limit. Together with the second check on every plan, a user could hit `429` after about 10 plans instead of 20 and have to wait for the `Retry-After` countdown before planning again, without having done anything wrong.

**Trade-off:** Anyone can call the endpoint as often as they like. It returns a fixed `{"status": "ok"}` without touching the database or the solver, so this costs next to nothing, but it does keep the free instance awake for as long as someone keeps calling it.

## 39. Boards can split into shorter boards, and CP-SAT's board cap comes from greedy's total
**Context:** Two 2400 mm pieces with stock 6000 and 2400 came out as one 6000 board in both solvers (issue #33), while two 2400 boards buy 4800 mm with no waste. Greedy's `_shrink` could only swap a board for *one* shorter board (decision 8). CP-SAT was capped at greedy's board count (decision 14): greedy used one board, so CP-SAT had exactly one and had to pick the 6000.

**Decision:**
- Greedy gets a `_split` step after `_shrink`. For each board on its own and each stock length shorter than it, its pieces are packed and shrunk again with only the stock lengths up to that length. The cheapest result replaces the board if it buys strictly less timber. Pieces never move between boards.
- CP-SAT may use `min(pieces, greedy total // shortest stock length)` boards per section. The best plan never buys more than greedy, and every board is at least the shortest stock length, so this never cuts off the best plan.
- Boards in the CP-SAT model are ordered longest first, and greedy's hint is sorted the same way. Without this the larger cap made the `shed` example run into the 10 s limit (from 0.97 s), because CP-SAT had to rule out every reordering of the same plan. With it, `shed` is proven in about 0.2 s.
- On a tie in timber bought, fewer boards win: greedy only splits when it is strictly cheaper, and CP-SAT minimises `total × (cap + 1) + boards used`, so the board count can never outweigh a millimetre of timber. If CP-SAT stops at the time limit with the same total as greedy but more boards, greedy's plan is returned.

**Alternatives:**
- Cap at the number of pieces, one board each. Rejected: always safe, but the model grows with pieces², even when the stock is long.
- Let greedy split onto one stock length only. Rejected: pieces 3000 and 2400 with stock 6000, 3000 and 2400 need a 3000 and a 2400 board (5400 mm), which no single length gives.
- No tie-breaker. Rejected: CP-SAT returned two 1200 boards where one 2400 board buys the same timber.

**Trade-off:** Greedy's split is still a heuristic: a board is only compared with re-packing its own pieces, so plans that need pieces from several boards are left to CP-SAT. The CP-SAT model is bigger when the shortest stock length is much shorter than the pieces. On the hardcoded problems the totals are unchanged; `big_repeats` with CP-SAT now buys the same 153600 mm on 26 boards instead of 27.

## 40. CP-SAT stops once its plan is proven within 1 % of the best
**Context:** On large cut lists CP-SAT finds its final plan early and then spends the rest of its time limit trying to prove that no better plan exists (decision 21). Issue #34 asked whether stopping at a small optimality gap saves that time. The gap is (plan − proven lower bound) / plan, where the lower bound is a value CP-SAT has proven no plan can beat.

**Decision:** `cp_sat` gets a `gap_limit` parameter, default 0.01, passed to OR-Tools as `relative_gap_limit`. The solver stops at whichever comes first: the gap limit or the time limit. `gap_limit=0` keeps the old behaviour of proving the best plan. The gap is not in the CLI or the API, and plans don't report whether they were proven best, within the gap or stopped by time. Issue #34 said to stop if 1 % saved no time; it saved time only at 25 pieces, and the default was kept at 1 % after review because it never added waste.

**Alternatives:**
- `gap_limit=0` (prove the best plan). Rejected: it never bought less timber in the benchmark, and it takes longer whenever CP-SAT is close to a proof.
- A larger gap such as 3 %. Rejected for now: it would stop most large runs early, but "within 3 %" is a weak promise and it hides the real problem below instead of fixing it.
- Expose the gap in the CLI or the API. Rejected: users can't judge what a gap means, the time limit is already the knob they understand, and one more field adds validation and docs for little gain.

**Trade-off:** 1 % only helps where CP-SAT is close to a proof. Benchmark (decision 22, 30 s limit, median of 3 seeds, CP-SAT only):

| Pieces | Waste, gap 0 | Waste, gap 1 % | Runtime, gap 0 | Runtime, gap 1 % |
|---|---|---|---|---|
| 10 | 4.17 % | 4.17 % | 0.11 s | 0.15 s |
| 25 | 2.14 % | 2.14 % | 1.59 s | 0.66 s |
| 50 | 2.25 % | 2.25 % | 30.18 s | 30.20 s |
| 100 | 2.11 % | 2.11 % | 30.32 s | 30.47 s |
| 250 | 1.50 % | 1.50 % | 31.66 s | 32.19 s |
| 500 | 1.41 % | 1.41 % | 34.67 s | 34.46 s |

Every one of the 18 problems bought exactly the same timber with both settings. Runs that hit the time limit still hit it, because after 30 s the proven gap is still above 1 % (seed 0: 2.7 % at 25 pieces, 2.2 % at 50, 1.4 % at 100, 1.3 % at 500). The lower bound is weak because the model gives every piece its own variable, so identical pieces can be swapped between boards in ways the solver has to rule out one by one (issue #36). A plan may in theory buy up to 1 % more timber than the best one, but in the benchmark it never did.

## 41. CP-SAT counts pieces per length instead of placing each piece
**Context:** The CP-SAT model had one yes/no variable per piece and board (decision 14). Identical pieces were separate variables, so moving two 1200 mm pieces between boards gave a "different" plan that the solver had to rule out. From 50 pieces up CP-SAT always ran into the 30 s limit, with a proven gap of 1.3–2.7 % (decision 40). Issue #36 asked whether grouping identical lengths fixes that.

**Decision:**
- The model has one integer `count[l][b]` per distinct piece length and board: how many pieces of that length are cut from that board. For each length the counts add up to its quantity, and board capacity uses `count × (length + kerf)`.
- Each count is at most the quantity of that length, and at most how many fit on the longest stock length.
- Greedy's hint becomes its count per length per board.
- When building the plan, the actual `Piece` objects of each length are handed out from a pool, so pieces with the same length and different labels each keep their own label.

**Alternatives:**
- Keep one variable per piece. Rejected: the grouped model is never worse in the benchmark and is much smaller (at 500 pieces about 55 lengths × 139 boards instead of 500 × 139).
- A pattern-based model (one variable per way to cut a board, as in Gilmore–Gomory column generation). Not tried: it gives a much stronger lower bound, but it needs a pattern generator and is a bigger change. It is the next step if proving plans on large cut lists matters.

**Trade-off:** Grouping made the model smaller, but it did not tighten the proven bound. Benchmark (decision 22, 30 s limit, median of 3 seeds, CP-SAT only, one run per problem; "before" is decision 40 at gap 1 %):

| Pieces | Waste before | Waste, gap 0 | Waste, gap 1 % | Runtime before | Runtime, gap 0 | Runtime, gap 1 % |
|---|---|---|---|---|---|---|
| 10 | 4.17 % | 4.17 % | 4.17 % | 0.15 s | 0.08 s | 0.08 s |
| 25 | 2.14 % | 2.14 % | 2.14 % | 0.66 s | 0.75 s | 0.78 s |
| 50 | 2.25 % | 2.25 % | 2.25 % | 30.20 s | 30.09 s | 30.15 s |
| 100 | 2.11 % | 2.11 % | 1.57 % | 30.47 s | 30.32 s | 30.25 s |
| 250 | 1.50 % | 1.50 % | 1.50 % | 32.19 s | 30.54 s | 30.51 s |
| 500 | 1.41 % | 1.41 % | 1.41 % | 34.46 s | 31.04 s | 31.40 s |

- **Timber:** with gap 0, all 18 problems buy exactly the same timber as before. With gap 1 %, one problem (100 pieces, seed 0) buys 1200 mm less. That is search luck, not a pattern: the same problem at gap 0 bought the old amount, and so did the published run in `results.csv`. In the hardcoded problems, `greedy_loses` now buys the same 14400 mm on 4 boards instead of 5.
- **Runtime:** the problems that time out still time out. The time spent past the 30 s limit fell from 2–5 s to about 1 s at 250 and 500 pieces, because the smaller model is faster to build and load. One problem that was proven before the limit got much faster (50 pieces, seed 1: 10.2 s → 0.5 s).
- **Proven gap after 30 s,** seed 0, before → after: 2.7 % → 2.7 % at 25 pieces, 2.2 % → 2.2 % at 50, 1.4 % → 1.4 % at 100, 1.3 % → 1.3 % at 500. The 1 % gap limit still never stops a large run early.

So the weak bound did not come from the piece symmetry. It comes from the model itself: a relaxation that may cut pieces into fractions proves little more than "the total piece length has to fit", and boards of the same stock length are still interchangeable. The README's advice is unchanged: CP-SAT for small and medium cut lists, greedy for large ones.

## 42. One `solve()` entry point in the core
**Context:** `get_solver()` returned a solver function by name, but the CLI and the API view both still compared the name to decide whether to pass `time_limit` (decision 16). Both also built the `Problem` the same way (pieces → sections → stock for each section), and the default stock lengths, kerf and time limit were copied into the CLI, the serializer, the OpenAPI example and `cp_sat`.

**Decision:**
- `cutopt.solve.solve(problem, solver, time_limit=None)` runs the named solver. It passes `time_limit` only to `cp_sat`; greedy ignores it. An unknown name raises `UnknownSolverError`. No other code compares a solver name.
- `Problem.with_stock_lengths(pieces, lengths, kerf)` offers every stock length in every section the pieces use, with the sections sorted. It replaces `io.stock_for_sections`, which did no I/O.
- `DEFAULT_STOCK_LENGTHS`, `DEFAULT_KERF` and `DEFAULT_TIME_LIMIT` live in `cutopt.defaults`. `cp_sat`, the CLI, the serializer and the OpenAPI example use them.
- The API still divides its `time_limit` budget by the number of sections before calling `solve()` (decision 25).

**Alternatives:**
- Keep `get_solver()` and give greedy a `time_limit` parameter it ignores. Rejected for the same reason as in decision 16: greedy would take an argument it never uses.
- A table of solvers with a flag saying which options each one takes. Rejected: with two solvers an `if` per name is shorter and easier to read.

**Trade-off:** Adding a solver now means editing `solve()` and `SOLVERS`, instead of one entry in a dictionary. The defaults live in the core even though only the entry points use the stock lengths and the kerf.

## 43. The shopping list is a sorted tuple of `ShoppingItem`
**Context:** `Metrics.shopping_list` was a `dict[tuple[str, int], int]`, keyed by section and stock length. The frozen `Metrics` (decision 10) held a mutable, unordered value with no field names, so the CLI and the API view each sorted it and unpacked the tuple themselves.

**Decision:** `Metrics.shopping_list` is a `tuple[ShoppingItem, ...]`. `ShoppingItem(section, length, quantity)` is a frozen dataclass. `Metrics.from_boards` sorts it by section, then length. The CLI loops over it as it is, and the API passes it straight to `ShoppingItemSerializer`.

**Alternatives:** Keep the dict and sort it in one shared helper. Rejected: the value would still be mutable and unnamed, and every caller would have to remember to call the helper.

**Trade-off:** Looking up one section and length now means a scan instead of a dict lookup. No caller does that, and the list has one entry per section and stock length.

## 44. The CLI writes the cut plan and the shopping list as two CSV files
**Context:** The CLI only printed the plan, but a spreadsheet or the timber yard needs CSV (#19). The cut plan and the shopping list have different columns, and the frontend's CSV export will use the same format as the CLI.

**Decision:**
- Two options, `--plan-csv PATH` and `--shopping-csv PATH`. Each writes one file, and only when it is given. A relative path is relative to the folder the command runs in. A path without an extension gets `.csv`. An existing file is replaced without asking.
- **Cut plan:** `board,section,stock_length,label,length,offcut`, one row per cut. `board` counts from 1 in the same order as the printed plan, so a board's rows share its number.
- `offcut` appears only on the first row of each board and is empty on the others. `section` and `stock_length` repeat on every row.
- **Shopping list:** `section,length,quantity`, one row per `ShoppingItem`, in the order of `Metrics.shopping_list` (decision 43).
- Both files are written with Python's `csv` module, in UTF-8-SIG for better readability using BOM in Excel, with a header row. The summary is not exported: it is a handful of totals that follow from the plan.

**Alternatives:**
- One file with both tables. Rejected: a CSV holds one table, and a mixed file can be neither read back with `csv.DictReader` nor sorted in a spreadsheet.
- One option with `--format plan|shopping`. Rejected: writing both files would need two runs of the solver.
- Repeat the offcut on every row of its board. Rejected: summing the column in a spreadsheet would count each offcut once per cut.
- One row per board, with its cuts joined into one cell as in the printed plan. Rejected: a spreadsheet could not sort, filter or sum the cuts.
- Ask on the terminal whether to save. Rejected: it blocks scripts and tests.

**Trade-off:** A cut plan row sorted or filtered away from its board's first row shows no offcut. Summing the `offcut` column gives the total offcut, which is less than the summary's waste: waste also counts the kerf.

## 45. Stock lengths are shared by all sections
**Context:** Timber merchants don't stock every section in every length: `47x100 C24` may come in 2400–6000 mm while `47x200 C24` only comes in 3600 and 4800 mm. The core can already model this, because every `StockLength` has a `section`. The question was whether the CLI, the API and the frontend should let the user enter stock lengths per section (#1), and later how many boards of each length are available (#3).

**Decision:** One list of stock lengths applies to every section in the cut list. `Problem.with_stock_lengths()` offers each length in each section the pieces use. Pieces keep their section, because pieces of different sections can never share a board (decision 4). Only the stock list is shared. `StockLength` has no `quantity` field: no solver read it.

**Alternatives:**
- Stock lengths per section (#1). Rejected: the user would have to enter which lengths each section comes in, on top of the cut list. In the frontend this turns one row of stock-length chips into a set of chips per section, a much more complicated form for a case most jobs don't have.
- Stock quantity limits per section and length (#3). Rejected: this is the merchant's inventory data. The person planning a job doesn't have it and won't type it in. It only pays off when the stock data comes from a supplier automatically.

**Trade-off:** When a section isn't sold in every length, the user has to pick only the lengths that all sections come in, or run the CLI once per section with a different `--stock`. The plan can then use slightly more timber than necessary, but it never asks for a board that doesn't exist. If supplier stock data ever becomes available, per-section stock can come back without changing the solvers, because the core already gives every `StockLength` a `section`. The unused `quantity` field was removed and would come back with #3.
## 46. The form waits in the middle until the first plan, then stays on the left
**Context:** On a first visit the right column only held an empty-state message, and the form sat squeezed into the left edge of a mostly empty page (#69). The design (made in Claude Design, checked in a throwaway prototype) puts the form in a box in the middle, with the intro text above it, and moves it to the left column when Plan cuts is clicked.

**Decision:**
- `<body data-layout="centered|split">`. The JavaScript sets `split` once Plan cuts passes its checks; a failed check keeps the box in the middle. Nothing sets it back to `centered`: only a reload does, through Reset all (#68), which clears the saved cut list and plan.
- From 70rem the form always sits in the left grid column. While centered, a transform pushes it to the middle (`50cqw` of the workbench). The move is a CSS transition of that transform, 800 ms; the box line fades after 60 % of it, and the output is uncovered from the left (`clip-path`) from 45 %. Under 70rem nothing moves: the box and the intro show, then go.
- The animation runs only when `data-layout-animate` is set, which only Plan cuts sets. A saved plan on page load starts in `split` without it, so it shows at once. `prefers-reduced-motion` switches at once too.
- The intro replaces `#state-empty`. It lives in the masthead, on the wordmark's line, and fades out on `split`.
- The page sets `--layout-*` custom properties for each layout; the form, the output and the intro each read their own. No selector reaches into another block (the rules at the top of `styles.css`).

**Alternatives:**
- Go back to the middle whenever the cut list is emptied, or when a request fails before any plan exists. Rejected: the box would jump back and forth, and the error states need the right column.
- A View Transition (`document.startViewTransition`). Rejected after the prototype: the transform is a plain CSS transition on one attribute, needs no fallback in the JavaScript, and gives control over each part's timing.
- Selectors such as `.page[data-layout="centered"] .planner`. Rejected: they reach from the page into other blocks.

**Trade-off:** The dropped box takes no room, so the workbench reserves `--box-drop` plus the box padding while centered. `--box-drop` is fixed and assumes the intro fits in two lines at 70rem and wider.

## 47. The web app exports in the browser: CSV from JavaScript, PDF from the print page
**Context:** The plan on screen has to reach a spreadsheet, the timber yard and the workshop (#20). The CLI already writes both CSV files (decision 44), but in Python. The browser has the whole result after `/api/solve/`.

**Decision:**
- **CSV:** `planToCsv` and `shoppingListToCsv` in `frontend/csv.js` build the text from the last result, kept in `currentResult`, and the page saves it through a `Blob`. Columns, row order and quoting match decision 44, including the BOM for Excel.
- **PDF:** a `@media print` block in `styles.css`, and the browser's own "Save as PDF". The form, masthead, footer and buttons are hidden.
- **Printed pages:** the shopping list and totals are on the first page, for the timber yard. The cutting diagram starts on the second, for the workshop. On screen the shopping list stays below the diagram.
- A section stays on one page if it fits; if not, it splits between stacks, never through a board. The plan prints as a table with the tape as its header, because browsers repeat a table's header on every page.

**Alternatives:**
- An API endpoint that turns a plan into CSV. Rejected: the browser would send back data it just received, the API would have to validate it, and a download could wait for a sleeping server.
- CSV text inside the `/api/solve/` response. Rejected: it keeps one CSV writer, but every solve would carry text that most users never download.
- Read the values from the page. Rejected: the diagram groups identical boards into stacks and sorts them, so the board order is lost, and any change to the look could break the export.
- A PDF library. Rejected: a dependency, and a second drawing of every board to maintain.

**Trade-off:** The CSV format is written twice, in `csv.js` and in `src/cutopt/io.py`, and no test compares them, so a change to one must be made in the other. Even a small plan prints on two pages.
