# BPPF Cognitive Objective — proposal for Rhizome

**Status: research proposal, not a trained capability or validated metric.**
Proposed by the Rhizome Stack author; mathematical framing and engineering review
developed with AI assistance. See the repository README for authorship. The philosopher names are mnemonics for selected behaviours,
not claims that their work reduces to these equations.

Bayes updates beliefs; Popper challenges them; Pólya turns them into solutions;
Feynman tests whether the mechanisms are understood.

## One objective, four visible components

For scores in [0, 1], positive weights and W equal to their sum:

$$
\mathcal R = (B^{w_B}P^{w_P}G^{w_G}F^{w_F})^{1/W}.
$$

Report the four scores, sample counts, uncertainty and evaluation version alongside
R. A scalar is a summary, not permission to act. A geometric mean penalises
imbalanced performance more than an arithmetic mean, but does **not** eliminate
trade-offs: a weak nonzero component can still be compensated partly. A zero
component with positive weight makes R zero. Missing evidence is **unscored**, not
zero or a silently omitted dimension. Baseline evaluation uses equal weights;
freeze weights before comparing systems, rather than tuning them to the winner.

Illustrative values B=0.90, P=0.85, G=0.95, F=0.80 give R≈0.8732 (87.32%).
These are example inputs, **not Rhizome benchmark results**.

## Bayes: calibrated belief and evidence-sensitive revision

$$
P(H\mid E)=\frac{P(E\mid H)P(H)}{P(E)},\qquad
B=1-\frac1N\sum_i(p_i-y_i)^2.
$$

Here y is a binary independently established outcome and p is the probability
assigned before observing it. This Brier-derived score measures probabilistic
forecast quality, not calibration alone, and does not itself test belief revision.
A constant 0.5 predictor scores 0.75, so also publish base-rate baselines,
reliability plots and paired before/after-evidence results. Use synthetic cases
with known likelihood ratios to test direction and magnitude of updates;
include irrelevant and misleading evidence controls. Multiclass scoring needs an
explicitly documented normalisation, not reuse of this binary formula unchanged.

## Popper: discriminate errors from sound claims

$$
P=\frac{2TP}{2TP+FP+FN}.
$$

A positive is an independently labelled error. Use count-based F1 without an
epsilon floor so that perfect predictions score exactly one. Declare
zero-denominator cases unscored and ensure the test suite contains positive and
negative examples. Publish false-positive rate and confusion counts as well.

Require checkable counterexamples or contradiction evidence, not just rejection.
Use matched true/false hypotheses and adversarial but valid claims so blanket
scepticism cannot win. Error-detection F1 is only a proxy for falsification skill;
separately assess whether the model chooses a discriminating experiment.

## Pólya: verified solutions within a resource budget

$$
G=\frac1N\sum_i\frac{V_i}{1+\lambda C_i},\qquad \lambda\ge0.
$$

V is independently verified solution quality in [0,1]. C is nonnegative cost
normalised against a declared budget. Fix the hardware, cache state, cost units
(tokens, tool calls or elapsed time) and lambda before comparisons. Publish
uncapped raw costs too. A cheap wrong answer has V=0, not an efficiency bonus.

Observe problem specification, plan adequacy, executed actions and verification
through concise structured outputs and tool receipts. Do not collect private
chain-of-thought or reward longer reasoning transcripts. Independent acceptance
tests, not an assertion that a test passed, establish V.

## Feynman: accuracy, transfer and understandable mechanisms

$$
F=A^\alpha T^\beta S^\gamma,\qquad
\alpha+\beta+\gamma=1,\quad\alpha,\beta,\gamma>0.
$$

A is factual/mechanistic accuracy; T is performance on held-out transfer and
counterfactual tasks; S is explanatory simplicity appropriate to the audience.
Each is in [0,1]. Judge whether a reader can use the explanation to predict or
solve something new, not whether it sounds fluent. Brevity alone is not S.
Use blinded rubrics, independent reviewers and executable checks where possible;
report reviewer disagreement. An eloquent false explanation must not score well.

## How it fits the Rhizome stack

The unit of evaluation is a **task episode**: model, orchestration, evidence,
tools, outcome and resource use. Models are replaceable workers; memory and
retrieval supply evidence rather than changing model weights. BPPF initially
belongs in an offline, read-only evaluation layer, not in authentication,
permission handling, memory promotion or automatic routing.

| Dimension | Observable stack evidence | Independent check |
| --- | --- | --- |
| Bayes | Probability before and after a supplied evidence packet | Known outcome and controlled evidence update |
| Popper | Specific challenged claim and proposed counterexample | Labelled contradiction and valid-claim controls |
| Pólya | Completed artefact, tool receipt, resource totals | Held-out acceptance tests |
| Feynman | Concise explanation and novel prediction | Blinded rubric and unseen transfer task |

Record task ID/split, model and engine revision, prompt/template version,
retrieval corpus version, seed, component numerators/denominators, costs,
verifier version and evidence references. Use synthetic or explicitly shareable
fixtures. Do not export personal memory, conversations, credentials or model
internals. Scores cannot grant tools, revoke owner access, or bypass existing
privacy, recovery and human-authority boundaries.

The offline scorer, `python3 tools/bppf/bppf_score.py`, consumes verified
observations (schema in its module docstring). It does not generate evidence,
train models, or grant authority. The separate handoff canary measures reviewer
decisions, **not** composite R. From a checkout with the named local Ollama
model, create a private state directory and run
`python3 tools/bppf/review.py check STATE_DIR` (one writer at a time).
`advice STATE_DIR` prints the candidate guidance only after a pass within
48 hours. Both orderings must avoid additional false blocks and missed faults
relative to plain review and to the frozen candidate pilot. An error or
regression latches STOPPED; investigate before deliberately clearing it and
rerunning. These repeated synthetic cases detect drift, not generalisation.
The scorer and canary are optional; installation does not start a service.

## Team handoffs: test the decision, not just the score

On a synthetic batch of four faulty and four sound handoffs, a reviewer who
catches one fault and accepts every sound handoff makes five correct decisions
out of eight (TP=1, FP=0, FN=3; P=0.40). Rejecting everything gets only four
decisions right and blocks all four sound handoffs, **but raises P to 0.667**.
With equal weights and the other components fixed at one, R rises from 0.795
to 0.904. These are arithmetic controls, not measurements of a model.

For a team trial, give baseline and candidate reviewers the same worker
artefacts, receipts and budgets. Freeze the acceptance checks before showing
either reviewer the cases. Count faults caught **and sound handoffs blocked**;
track verified downstream completions and rework, including reviewer cost.
Decide in advance how much extra blocking is tolerable. If the candidate
breaches that limit, a higher R is not evidence to adopt it. A reviewer-only
trial cannot establish that the whole team completes more tasks.

## Training hypothesis, not a claim of deployment

The proposed reinforcement-learning target is:

$$
\theta^*=\arg\max_\theta\mathbb E_{x\sim\mathcal D,y\sim\pi_\theta}
[\mathcal R(x,y)].
$$

Dataset-level Brier/F1 and transfer scores cannot automatically become reliable
per-answer rewards. Here x must define a sufficiently complete evaluation episode
or batch, and y the associated outputs. Specify credit assignment and estimator
variance before implementing training. Mean episode R and R computed from pooled
component scores are different statistics; preregister which is primary.

Zero rewards can make learning sparse. An epsilon floor or log-space surrogate
changes the training objective and must be labelled separately from exact
reported R. Retain a fixed reference policy/regularisation where appropriate and
hold out reward-model development data from final evaluation. Neither a model
judging itself nor another model's approval alone is reliable ground truth.

## Try to falsify it

Compare against an unchanged baseline and a verified-answer-only objective under
matched data and compute. Run component ablations and an arithmetic-mean baseline.
Use multiple seeds, held-out task families and confidence intervals. Predeclare
minimum meaningful improvements and per-component regression limits.

The hypothesis fails, or needs narrowing, if higher training R does not transfer
to independent task success, if evaluator phrasing changes rankings materially,
if confidence becomes less calibrated, if false objections rise, or if fluent
explanations improve while counterfactual performance stalls. Investigate reward
hacking, test leakage and cost shifting before calling an improvement genuine.
