# Formal foundations — why each evidence mechanism exists

Research reference for the evidence ladder. `SKILL.md` and
`references/execution.md` cite it; it does not drive the analysis itself. For
each mechanism it names the published practice or result it rests on, and
what `systemic` takes from it.

**Tagging**: every claim carries **[fact]** (with source URL and year) or
**[inference]** (our reading, not stated by the source). Sources were
re-checked on 2026-12-02. Where only an abstract, a search snippet or a
secondary citation could be read, the entry says so.

## 1. Purpose and the evidence ladder

A finding is only as useful as the evidence behind it. `systemic` already
cites the declaration and the code for each finding (see "Declared vs built"
in `checks.md`). The formal model and opt-in execution add stronger rungs, each with a
different claim and a different failure mode:

| Rung | What it claims | What it does NOT claim |
|---|---|---|
| `textual` | the code or document, read, shows the defect | that it can execute |
| `model_checked` (bound `k`) | every event sequence up to length `k` was explored on the model, and a counterexample exists (or none does) | anything beyond `k`, or about the code |
| `reproduced` | a test against the real code fails with an `AssertionError` that encodes the finding | that the fix is right, or that the root cause is the one named |
| fix `proved` | a Lean proof that the model of the fix keeps the invariant for any number and order of events | anything about the code unless conformance holds |

- **[inference]** The rungs are ordered by the strength of the claim, not by
  severity. A `textual` critical finding stays critical; the rung only says
  how much of it a reader can trust without re-reading the code.
- **[inference]** The ladder exists because each lower rung has a known false
  positive mode: an LLM reading code hallucinates paths (section 5.2), a
  bounded model misses deep traces (section 5.5), and a proof can be vacuous
  (section 2). Each higher rung removes one of those modes.
- **[fact]** Brooker argues that the limit on agentic AI is defect rate, not
  capability, and that the severe "left tail" is underinvested. "It's time to
  be right", 2026, https://brooker.co.za/blog/2026/04/30/be-right.html
- **[inference]** That is the reason the ladder is reported per finding
  instead of a single confidence score: the reader sees which tail each
  claim has been checked against.

## 2. Proof plus conformance in industrial practice

Main source: Marc Brooker, "A Correctness Approach for Modern Systems
Software", 2026, https://brooker.co.za/blog/2026/11/30/correctness.html,
with code at https://github.com/marcbrooker/lease-client. The subject is a
lease-based distributed lock client over Aurora DSQL or DynamoDB.

**Spec with named properties and assumptions.**

- **[fact]** The spec names properties: P1 mutual exclusion, P2 fence
  monotonicity, P3 fence ordering, P5 "no spurious loss" (a liveness
  property, model-checked only). The README lists P1 to P10. (post and repo,
  2026)
- **[fact]** It names assumptions: A1 bounds each client's clock rate within
  `[1-ρ, 1+ρ]` of real time; P1 depends on A1, P2 and P3 do not. (post,
  2026)
- **[inference]** `systemic` takes the habit of naming invariants and
  assumptions separately, so a finding can say which assumption it relies on
  and a limit (check 11) can say which one is missing.

**Rust to Lean with Aeneas.**

- **[fact]** The no-IO Rust core is translated to Lean with Aeneas (via
  Charon); Lean proofs show it does not panic and that the timing logic is
  correct. The result trusts the soundness of Aeneas. (post and repo, 2026)
- **[fact]** A script requires the generated Lean to match the checked-in
  copy byte for byte. (repo, 2026)

**Exhaustive bounded model checking plus refinement.**

- **[fact]** A Veil model of the protocol is checked by exhaustive
  breadth-first search on a small instance (two clients, three steps, three
  writes): 10,198,126 unique states. (post, 2026)
- **[fact]** A Lean refinement proof links the Veil model to the model
  Aeneas extracted from the code. (post, 2026)

**Unbounded proof by inductive invariants.**

- **[fact]** Inductive invariants for P1 extend the result to instances of
  all sizes; this currently adds cvc5 to the trusted base. (post, 2026)
- **[fact]** The repo README lists the trusted cvc5 result for P1 and P5 as a
  known gap. (repo, 2026)

**Deterministic simulation with the model as runtime monitor.**

- **[fact]** turmoil runs the core and async driver against a simulated store
  with injected failures and timing variation; the same Lean code that
  checks states during model checking checks each simulation state. The post
  compares this to PObserve applied at test time. (post, 2026)
- **[fact]** The README reports about 1.9 million core steps replayed through
  the model monitor without divergence. (repo, 2026)

**Checking the checks.**

- **[fact]** Mutation testing runs at the proof, model-checking and
  simulation levels; non-vacuity checks confirm no `sorry`, no new axioms,
  and that an injected false condition makes the proof fail. (post, 2026)
- **[fact]** A `witness` property is false by design, so some run must steal
  the lock; this confirms the checks can detect a steal. (post, 2026)
- **[inference]** The Lean acceptance rule (no `sorry`, standard axioms only,
  the mutant witness fails) is this practice reduced to what a skill can run
  unattended.

**LLMs as one component.**

- **[fact]** Brooker argues LLMs are more dependable as one part of a system
  with deterministic checkers (SMT solvers, interpreters) than alone. "LLMs
  as Parts of Systems", 2025,
  https://brooker.co.za/blog/2025/08/12/llms-as-components.html
- **[inference]** `systemic` applies this split: the model proposes elements,
  operators and findings; scripts and the test runner decide.

## 3. Neurosymbolic background

- **[fact]** Soonho Kong co-authored the 2015 Lean system description and
  *Theorem Proving in Lean*, and received the CADE Skolem Award for
  contributions to Lean. https://lean-lang.org/papers/system.pdf (2015);
  https://pldi25.sigplan.org/details/pldi-2025-pldi-events/3/AI-Lean-NeuroSymbolic-AI
  (2025)
- **[fact]** His CMU PhD thesis presents dReal, a delta-SMT solver for
  nonlinear real formulas.
  https://www.csd.cmu.edu/sites/default/files/phd-thesis/CMU-CS-23-114.pdf
  (2023)
- **[fact]** His PLDI 2025 industry talk, "AI + Lean: NeuroSymbolic AI",
  covers LLMs helping proof automation and Lean as the verifier in
  reinforcement learning with verifiable reward. (PLDI page above, 2025)
- **[fact]** ATLAS, with Kong as co-author, generates 2.7K verified Dafny
  programs; fine-tuning on derived data raises DafnyBench from 32.4% to
  56.9%. https://arxiv.org/abs/2512.10173 (2025)
- **[inference]** What `systemic` takes: the prover is the verifier of record
  and the LLM is a proposer. A proof the kernel accepts counts; prose about a
  proof does not.

## 4. Lineage of spec↔implementation conformance

Each entry names its conformance mechanism: how, if at all, the spec is tied
to the running code.

**Newcombe et al., TLA+ at AWS.** CACM 2015,
https://cacm.acm.org/research/how-amazon-web-services-uses-formal-methods/

- **[fact]** TLA+ and TLC found subtle design bugs in 10 large systems.
- **[fact]** On whether code implements the verified design, the authors
  wrote: "The answer is that we don't." (2014 technical-report version,
  https://6826.csail.mit.edu/2019/papers/formal-methods-amazon.pdf)
- **Mechanism**: none mechanised; design only. **[inference]** This is the
  gap every later entry tries to close.

**Bornholt et al., ShardStore.** SOSP 2021,
https://www.amazon.science/publications/using-lightweight-formal-methods-to-validate-a-key-value-storage-node-in-amazon-s3

- **[fact]** Executable reference models serve as specifications;
  property-based tests check that the implementation refines the model on
  random operation sequences; failing inputs are minimised.
- **[fact]** Concurrency uses stateless model checking: Loom exhaustively
  for small code, Shuttle (randomised, PCT) for larger harnesses.
- **[fact]** The checks prevented 16 issues from reaching production.
- **Mechanism**: executable model + property-based conformance.

**Brooker and Desai, "Systems Correctness Practices at AWS".** CACM 2025,
https://cacm.acm.org/practice/systems-correctness-practices-at-amazon-web-services/

- **[fact]** Surveys P, PObserve, deterministic simulation (open-sourced as
  shuttle and turmoil), property-based testing, fuzzing and fault injection;
  notes many engineers struggled to learn TLA+. (Read via the ACM Queue and
  Crossref snippets; full text returned 403.)
- **Mechanism**: a portfolio, chosen per component.

**P and PObserve.** https://p-org.github.io/P/advanced/pobserve/pobserve

- **[fact]** Service logs are parsed into events, sequenced into one ordered
  stream, and routed to P specification monitors, in test and production.
- **Mechanism**: trace checking against spec monitors.

**Cedar.** https://arxiv.org/abs/2407.01688 (2024)

- **[fact]** Verification-guided development: an executable Lean model with
  proved properties, and differential random testing (DRT) that checks the
  Rust code against it. Proofs found 4 bugs; DRT and PBT found 21.
- **Mechanism**: model + differential random testing.
- **[inference]** The ratio is the argument for conformance in `systemic`:
  most defects surfaced at the model↔code boundary, not in the proofs.

**Zelkova.** Backes et al., FMCAD 2018,
https://ieeexplore.ieee.org/abstract/document/8602994

- **[fact]** Translates AWS access policies to SMT and checks whether one is
  no more permissive than another.
- **Mechanism**: the policy semantics are the spec, so no gap exists for the
  property checked. **[inference]** That holds only because policies are a
  small declarative language.

**Kani.** https://github.com/model-checking/kani

- **[fact]** A bit-precise bounded model checker for Rust; proof harnesses
  use `kani::any()` and check panics, overflow and undefined behaviour.
- **Mechanism**: checks the real code, bounded. No separate spec to conform.

**Bedrock Automated Reasoning checks.** https://arxiv.org/abs/2511.09008
(2025)

- **[fact]** LLMs formalise natural-language policies; at inference time
  several redundant formalisations are produced and checked for semantic
  equivalence. Reported soundness exceeds 99%.
- **[fact]** Brooker names this service as Amazon Bedrock Automated Reasoning
  checks (2025 post above).
- **Mechanism**: redundant formalisation + equivalence check.
- **[inference]** This is the precedent for the double intent model: two
  independent formalisations, and disagreement is itself a signal.

**Strata.** https://github.com/strata-org/Strata

- **[fact]** An open Lean 4 platform for formalising language syntax and
  semantics as extensible dialects; `strata verify` discharges conditions with
  cvc5 or z3.
- **Mechanism**: shared semantics for front ends. **[inference]** Relevant to
  `model_to_lean.py` only as a sign of where Lean tooling is heading.

**Lean investment.**
https://www.amazon.science/news/amazon-is-investing-in-the-lean-focused-research-organization
(2026)

- **[fact]** Amazon funds the Lean FRO and cites Lean use in Bedrock
  AgentCore policy, SampCert, AWS Neuron, and an LLM-assisted proof of
  Aurora's segment repair protocol.
- **[inference]** Choosing Lean 4 for the optional proof follows where industrial proof
  tooling is concentrating.

## 5. Academic work, by theme

### 5.1 Intent and spec inference

- **Clover** — **[fact]** Checks consistency among code, docstring and formal
  annotations; zero false positives on incorrect programs in its evaluation.
  https://arxiv.org/abs/2310.17807 (2023). *Takes*: three-way consistency
  between intent sources; a disagreement is a finding.
- **nl2postcond** — **[fact]** LLMs turn natural-language intent into
  postconditions as executable asserts; they caught 64 real Defects4J bugs.
  https://arxiv.org/abs/2310.01831 (2023). *Takes*: declared intent becomes a
  checkable assertion, the core of a reproducer test.
- **SpecGen** — **[fact]** LLM spec generation plus mutation-based repair;
  verifiable specs for 279 of 385 programs.
  https://arxiv.org/abs/2401.08807 (2024). *Takes*: a candidate spec is kept
  only if a checker accepts it.
- **AutoSpec** — **[fact]** Static analysis and verification guide LLM spec
  synthesis; 79% of programs verified. https://arxiv.org/abs/2404.00762
  (2024). *Takes*: decompose, then validate candidates per piece.
- **Lemur** — **[fact]** Formalises LLM + automated reasoner as transition
  rules with a soundness proof. https://arxiv.org/abs/2310.04870 (2023).
  *Takes*: the LLM proposes, the prover decides.
- **Verina** — **[fact]** On 189 Lean tasks, the best model (o3) reaches
  52.3% sound and complete specs but 4.9% proof success.
  https://arxiv.org/abs/2505.23135 (2025). *Takes*: proofs are the scarce
  rung; a failed proof says little about the code.
- **AlphaVerus** — **[fact]** Filters misaligned specifications and programs
  to prevent reward hacking. https://arxiv.org/abs/2412.06176 (2024).
  *Takes*: a trivially true spec is a failure, hence the mutant witness.

### 5.2 LLM plus tools, with false-positive control

- **IRIS** — **[fact]** LLM-inferred taint specs feed CodeQL; 55 of 120
  vulnerabilities found versus 27 for CodeQL alone.
  https://arxiv.org/abs/2405.17238 (2024). *Takes*: the LLM supplies
  specifications, a deterministic engine does the search.
- **LLift** — **[fact]** An LLM triages static-analysis warnings for
  use-before-initialization in Linux; about 50% precision, 13 new bugs.
  https://arxiv.org/abs/2308.00245 (2023). *Takes*: half-precision triage is
  why findings need an audit phase.
- **LLMDFA** — **[fact]** Delegates sub-tasks to synthesised tools and checks
  path feasibility with a theorem prover; 87.10% average precision.
  https://arxiv.org/abs/2402.10754 (2024). *Takes*: push the brittle step
  into a tool.
- **KNighter** — **[fact]** Synthesises static checkers from bug patches,
  validates them on the patch, and refines false positives; 92 new Linux
  bugs, 77 confirmed. https://arxiv.org/abs/2503.09002 (2025). *Takes*:
  validate the checker against a known positive before trusting it.
- **Naptime / Big Sleep** — **[fact]** An agent with a debugger found an
  exploitable stack buffer underflow in SQLite and reproduced it with a
  crashing query. https://projectzero.google/2024/10/from-naptime-to-big-sleep.html
  (2024). *Takes*: a finding is confirmed by running it, not by restating it.

### 5.3 Executable confirmation

- **LIBRO** — **[fact]** LLM-generated tests reproduce bugs from reports in
  33% of Defects4J cases. https://arxiv.org/abs/2209.11515 (ICSE 2023).
  *Takes*: a finding is a bug report; a reproducer is its test.
- **Otter** — **[fact]** Generates tests from issues; scores the share that
  fail on the old code and pass on the fixed code (31.4% fail-to-pass).
  https://arxiv.org/abs/2502.05368 (2025). *Takes*: the optional
  fail-to-pass fix check on a temporary copy.
- **SWT-bench** — **[fact]** A test reproduces an issue if it fails before
  the golden patch and passes after; generated tests doubled SWE-Agent's
  precision as a fix filter. https://arxiv.org/abs/2406.12952 (NeurIPS
  2024). *Takes*: the `reproduced` / `refuted` split.
- **Agentic property-based testing** — **[fact]** An agent infers properties,
  writes Hypothesis tests and filters false positives; 56% of reports were
  valid bugs. https://arxiv.org/abs/2510.09907 (2025). *Takes*: generated
  tests still need triage; a passing test refutes the finding.
- **Hypothesis `RuleBasedStateMachine`** — **[fact]** Rules, preconditions
  and invariants checked after every step; failing sequences shrink to a
  short program. https://hypothesis.readthedocs.io/en/latest/stateful.html
  *Takes*: the shape of the conformance driver and of minimal
  counterexamples.

### 5.4 Orderings

- **Shuttle and PCT** — **[fact]** Shuttle controls thread scheduling with
  randomised schedulers including PCT, which carries probabilistic bug-finding
  guarantees; it is not sound. https://github.com/awslabs/shuttle *Takes*:
  seeded, replayable schedules; a pass is not a proof.
- **TLA+ trace validation** — **[fact]** Traces of instrumented Java programs
  are checked against TLA+ specs via constrained model checking; mismatches
  were found in every case studied. https://arxiv.org/abs/2404.16075 (2024).
  *Takes*: compare real executions to the model step by step.
- **Deterministic simulation** — **[fact]** FoundationDB simulates a whole
  cluster in one single-threaded process with a deterministic random
  generator. https://apple.github.io/foundationdb/testing.html **[fact]**
  TigerBeetle's VOPR injects seeded faults and checks replica state
  transitions as they happen. https://docs.tigerbeetle.com/about/vopr
  *Takes*: seeds make every failing sequence reproducible.
- **Jepsen / Elle** — **[fact]** Elle infers Adya-style dependency graphs from
  client-observed histories and found anomalies in every database checked.
  https://arxiv.org/abs/2003.10554 (PVLDB 2021). *Takes*: duplicates,
  reorders and delayed delivery are the inputs that break real systems.

### 5.5 Small-scope hypothesis

- **Jackson, Alloy** — **[fact]** Alloy works within bounded scopes, justified
  by the hypothesis that most bugs have small counterexamples; Jackson notes
  the analysis raises no false alarms but cannot prove.
  https://en.wikipedia.org/wiki/Alloy_(specification_language) (book:
  *Software Abstractions*, MIT Press, 2006). *Takes*: exhaustive search to
  bound `k`.
- **Andoni, Daniliuc, Khurshid, Marinov, 2002** — **[fact]** Evaluated the
  hypothesis on Java data-structure programs with mutation analysis.
  Unpublished draft; known here only through its citation in Oetsch et al.
  below. *Takes*: the hypothesis is empirical, measured by mutant catch rate.
- **Oetsch et al., KR 2012** — **[fact]** Following Andoni et al., showed
  that a rather limited scope suffices to test ASP encodings of benchmark
  problems. https://www.kr.tuwien.ac.at/projects/mmdasp/kr2012.pdf (2012).
  *Takes*: small scopes generalise beyond Java, still without proof.

## 6. What `systemic` takes

| Mechanism | Foundations | What it borrows |
|---|---|---|
| Evidence ladder | Brooker 2026 (both posts); Jackson; Cedar; Verina | separate claims for bounded, executed and proved evidence |
| Double intent model (`declared` vs `built`) | Clover; nl2postcond; Bedrock ARc redundant formalisation; Newcombe 2015 | two independent readings of intent; disagreement triaged as wrong intent, INCONSISTENCY or AMBIGUITY |
| Formal model (`formal/*.model.json`) + `check_model.py` | Alloy small scope; Andoni 2002; Oetsch 2012; Veil BFS in lease-client; Elle; Hypothesis shrinking | exhaustive search to `k` over event ids (duplicates, reorders, retry after failed delivery, delayed replay); minimal counterexample |
| Restricted invariant kinds | lease-client named properties; Lemur | invariants a script can decide without an LLM |
| Reproducers in `traces/`, `run_repro.py` | LIBRO; Otter; SWT-bench; agentic PBT; Big Sleep | `reproduced` on `AssertionError`, `refuted` on pass, `error` otherwise; optional fail-to-pass fix check |
| Model↔code conformance | ShardStore; Cedar DRT; PObserve; TLA+ trace validation; FoundationDB; TigerBeetle; lease-client monitor | seeded random sequences, state compared after each step |
| Optional proof, `model_to_lean.py` | lease-client non-vacuity checks; AlphaVerus; Kong; Lean FRO | no `sorry`, standard axioms only, mutant witness must fail |
| Findings audit | IRIS; LLift; LLMDFA; KNighter | deterministic evidence before a finding is reported |

**[inference]** Running reproducers only when the user allows execution, and
never against a modified copy of the analyzed project except in a temporary
directory, is our choice, not taken from a source: an audit must not modify
what it audits.

**[inference]** "Standard axioms" for `#print axioms` means the Lean 4 core
set (`propext`, `Classical.choice`, `Quot.sound`); anything else, including
`sorryAx`, rejects the proof.

### Limits

- **Lean proves the model, not the code, unless conformance holds.**
  **[inference]** lease-client needs a refinement proof and a runtime monitor
  to cross that gap; `systemic` has only seeded conformance runs, so a
  fix `proved` claim covers the model and is weakened by every
  conformance divergence.
- **The bound `k` is not a proof.** **[inference]** The small-scope
  hypothesis is empirical (Andoni 2002; Oetsch 2012). A clean run to `k`
  reports `model_checked` with its bound and never "no defect".
- **A failed proof is not a bug.** **[inference]** Verina's 4.9% proof
  success means most failures are the prover's, not the system's. A failed
  proof never creates or removes a finding.
- **The model abstracts data values.** **[inference]** The formal model tracks
  states and event ids, not amounts, strings or arithmetic. Defects that
  live in values (rounding, overflow, unit confusion; checks 2 and 10) stay
  at `textual` or `reproduced`, never `model_checked`.
