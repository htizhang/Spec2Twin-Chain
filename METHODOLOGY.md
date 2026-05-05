# Spec2Twin-Chain Methodology

> This document is the methodology reference for the `dt_builder_research` repository. It is derived from the Methodology section of the associated INFORMS IJDS manuscript. `architecture.md` is the implementation-side companion and references this document when it needs to cross-walk between mathematical notation and code.

Spec2Twin-Chain operates as a **builder** for blockchain digital twins rather than a single, fixed twin instance. The construction of a digital twin is supported by solving an optimization problem. Section 1 presents the formulation of digital twin construction as a hierarchical optimization problem. Section 2 then proposes to solve this optimization using a bi-level strategy where a Large Language Model (LLM) manages discrete architectural decisions and a simulation-based optimizer refines continuous parameters.

---

## 1. Optimization Formulation for Digital Twin Construction

Given a target system specification and behavioral evidence (e.g., KPI summaries and time-series traces of blockchain data), Spec2Twin-Chain generates a validated digital-twin configuration. To bridge the gap between informal requirements and executable code, we rely on a **Declarative Structural Specification**. This specification defines the twin search space through a rigorous grammar of valid component graphs, interaction logic, and safety invariants. This ensures that the optimization process is constrained to a manifold of structurally sound designs, effectively pruning invalid topologies before simulation.

Methodologically, we formulate twin construction as a constrained optimization problem over this structured space. The decision variables are partitioned into the twin's *architecture* (components and interaction structure) and its continuous *parameters*. Crucially, we employ LLMs as the semantic engine to navigate the architectural space — they translate high-level specifications into valid graph structures while delegating numerical tuning to simulation-based solvers (see Section 2.4).

This document formalizes the methodology for digital-twin construction. Downstream analyses or optimization tasks that use a calibrated digital twin as an instrument are not automatically equivalent to a new DT-construction instance unless the target system itself is being modeled as a twin under the same structural and objective assumptions.

### 1.1 Decision variables

Let $\mathcal{S}$ be the space of all possible twin configurations derived from the schema. A candidate twin $c \in \mathcal{S}$ is defined by the tuple $c = (d, \theta)$, where:

1. **$d \in \mathcal{D}$** represents the **discrete architectural variables** which define the structural composition of the twin. This includes:
   - **Component Topology ($\mathcal{G}$):** The directed graph of interacting blockchain modules (e.g., Consensus, P2P Network, Mempool).
   - **Interaction Templates:** The logic governing communication between modules, such as synchronous vs. asynchronous message passing.

2. **$\theta \in \Theta(d)$** represents the **continuous model parameters** that govern the numerical behavior of the twin. Crucially, the dimensionality and the feasible domain of $\Theta(d)$ are **conditioned** on the chosen architecture $d$. Examples include:
   - **Temporal Parameters:** Distributions for block propagation delays and network latency.
   - **Economic Constants:** Base fee adjustment speeds, gas limit caps, and Automated Market Maker (AMM) fee basis points.
   - **Protocol Limits:** Slot durations and sequencer batching intervals.

### 1.2 Request-conditioned objective vector

With the decision variables $c = (d, \theta)$ defined, the construction of the digital twin is formulated to minimize a request-conditioned vector of objective functions. Let $R$ denote the user request together with the available behavioral evidence, and let $\Omega_R = \{J_1,\ldots,J_m\}$ be the objective set inferred from that request and normalized into an executable scoring contract. The optimization problem is therefore:

$$
\begin{aligned}
\min_{\substack{d \in \mathcal{D} \\ \theta \in \Theta(d)}} \quad
  & \mathbf{J}_R(d, \theta) = \left[\, J_1(d,\theta),\ldots,J_m(d,\theta) \,\right]^{\!\top} \\
\text{s.t.} \quad
  & \mathbb{I}_\text{ct}(d, \theta) = 1 \qquad \text{(Structural Validity)} \\
  & g_k(d, \theta) \le 0, \quad \forall\, k \in \mathcal{K} \qquad \text{(Dynamic Guardrails)}
\end{aligned}
\qquad (1)
$$

The concrete objectives are not fixed in advance. They are selected by the LLM worker from the target specification, evidence, and user-provided success criteria, then checked against the available runtime KPIs and scoring grammar before simulation. The following three categories are recurring objective families rather than an exhaustive or mandatory objective vector:

1. **Fit Discrepancy ($J_\text{fit}$ family).** Objectives in this family minimize the behavioral divergence between the digital-twin outputs and the ground-truth system evidence. A common instance is a multi-dimensional error metric:

   $$
   J_\text{fit}(c; E) = \lVert \mathcal{M}(c) - \mathcal{Y}(E) \rVert
   $$

   where $\mathcal{M}(c)$ is the vector of Key Performance Indicators (KPIs) generated by configuration $c$, and $\mathcal{Y}(E)$ represents the corresponding reference values from the behavioral evidence $E$. Depending on the request, concrete objectives may include stablecoin peg-parity deviations ($\delta_\text{peg}$), throughput deltas ($\Delta_\text{tps}$), BlockSim fit error, inclusion-delay error, reward deltas, or distributional distances such as the Kolmogorov-Smirnov distance for latency alignment.

2. **Stability ($J_\text{stab}$ family).** Objectives in this family minimize system volatility and the probability of edge-case failures to penalize configurations that exhibit unrealistic variance or structural instability. Depending on the request, this may target metrics defining the operational health of the blockchain state, such as reorganization rates ($r_\text{reorg}$), protocol-insolvency probabilities, mempool-divergence risk, uncle/stale rates, or cross-chain timeouts. Incorporating stability ensures the optimized twin represents a robust, viable state of the target system.

3. **Resource Cost ($J_\text{cost}$ family).** Objectives in this family minimize computational complexity, wall-clock execution time, model size, or other budget terms, enabling low-latency iterative tasks such as what-if analysis.

Some construction tasks instantiate all three families; others use a single primary objective plus guardrails, or use a different multi-objective set entirely. For example, a BlockSim calibration task may use `blocksim_fit_error` as the primary objective while enforcing stability and fidelity requirements through constraints and acceptance rules.

### 1.3 Constraints: structural validity and dynamic guardrails

The feasible space of the optimization problem (Eq. 1) is restricted by two distinct mechanisms:

1. **Structural Validity ($\mathbb{I}_\text{ct}$).** This static indicator function enforces architectural compliance based on the system's underlying formal schema. For a candidate configuration $c = (d, \theta)$ to be considered for evaluation, it must satisfy:

   $$
   \mathbb{I}_\text{ct}(d, \theta) = \begin{cases}
     1 & \text{if } d \in \mathcal{D}_\text{valid} \text{ and } \theta \in \Theta(d) \\
     0 & \text{otherwise}
   \end{cases}
   $$

   where $\mathcal{D}_\text{valid}$ denotes the set of sound directed acyclic graphs (DAGs) of blockchain components, and $\Theta(d)$ represents the parameter domain defined by type-specific bounds. This check acts as a pre-simulation filter, rejecting malformed designs (e.g., negative block intervals or disconnected network topologies) prior to expensive computational execution.

2. **Dynamic Guardrails ($g_k$).** These represent runtime operational constraints monitored during simulation execution. The index set $\mathcal{K}$ encapsulates safety invariants and circuit breakers designed to detect pathological behaviors. A violation exists if $g_k(d, \theta) > 0$ for any $k \in \mathcal{K}$, representing states such as:
   - **Consensus Integrity:** Violations of chain-reorganization depth limits ($r_\text{reorg} > r^*$).
   - **Economic Solvency:** Instances where protocol liabilities exceed collateralized assets in DeFi modules.
   - **Resource Exhaustion:** Pathological mempool divergence or transaction-pool overflows that exceed the simulation's computational budget.

   Consistent with penalty-function methods in constrained optimization, any violation of a critical guardrail triggers an infinite penalty in the objective space, effectively excluding the candidate from the Pareto frontier.

---

## 2. Optimization Strategy: Bi-level Decomposition

The optimization problem formulated in Eq. 1 belongs to the class of simulation-based mixed-integer nonlinear programming (MINLP) problems. However, the structure of our search space $\mathcal{S}$ and the nature of the request-conditioned objective vector $\mathbf{J}_R$ introduce three challenges that render classical exact solvers or meta-heuristics impractical:

- **High-Dimensional Symbolic Space.** Compared to classical MINLP, where discrete variables are represented by an integer lattice $\mathbb{Z}^n$, the architectural variable $d$ represents a *symbolic configuration* defined by the component graph $\mathcal{G}$ and interaction logic. The resulting search space $\mathcal{D}$ is combinatorial and non-Euclidean, precluding the use of standard relaxation methods or branch-and-bound algorithms.

- **Stochastic & Expensive Black-Box Oracle.** The objective vector $\mathbf{J}_R$ is evaluated through stochastic simulation experiments. The response surface is non-differentiable, non-convex, and subject to simulation noise. Given that even a single evaluation can be computationally expensive, a sample-efficient optimization procedure is required to prioritize high-potential candidates.

- **Hierarchical Conditionality.** As defined in Section 1.1, the parameter space $\Theta(d)$ is strictly conditioned on $d$. A change in the discrete architecture fundamentally reshapes the geometry and dimensionality of the continuous search space, requiring a solver that can navigate this hierarchical dependency without exhaustive re-sampling of the joint space.

To address these challenges, we propose a **bi-level solver strategy** that decouples the structural search over $d$ from the numerical refinement over $\theta$. Specifically, the original optimization problem (Eq. 1) is reformulated as:

$$
\begin{aligned}
\text{(Upper Level)} \quad & \min_{d \in \mathcal{D}} \quad \mathcal{P}\!\left( \mathbf{J}_R\bigl(d,\, \theta^{*}(d)\bigr) \right) \\
\text{s.t.} \quad & \mathbb{I}_\text{ct}(d) = 1 \\[6pt]
\text{(Lower Level)} \quad & \theta^{*}(d) = \arg\!\min_{\theta \in \Theta(d)} \mathbf{J}_R(d, \theta) \\
\text{s.t.} \quad & g_k(d, \theta) \le 0, \quad \forall\, k \in \mathcal{K}.
\end{aligned}
\qquad (2)
$$

Here:

- $\theta^*(d)$ represents the optimal continuous parameter vector (or the set of non-dominated vectors) found specifically for a fixed discrete architecture $d$.
- $\mathcal{P}(\cdot)$ denotes the Pareto frontier mapping. Since $\mathbf{J}_R$ is a vector of objectives, the upper level searches the discrete design $d$ that yields the most favorable trade-off surface at the lower level.
- $\arg\min$ in the multi-objective context of the lower level refers to the discovery of the non-dominated set of parameters $\theta$ that satisfy the dynamic guardrails $g_k$.

The bi-level structure in Eq. 2 decouples the search for the optimal digital-twin configuration into two distinct yet interdependent stages. In Spec2Twin-Chain, we employ a nested solver architecture that bridges semantic reasoning with numerical search. The upper-level problem is addressed by LLMs, which function as a heuristic architect to navigate the combinatorial design space $\mathcal{D}$ based on system specifications and historical design contexts. Conditioned on a selected architecture $d$, the lower-level problem is handled by a multi-objective simulation optimizer that identifies the Pareto-optimal parameters $\theta^*(d)$ subject to the dynamic guardrails. Sections 2.1 and 2.2 detail the two levels; Section 2.3 describes the global Pareto archive that ties them together through in-context learning.

### 2.1 Upper-level: LLM-driven architectural search

The upper-level problem involves selecting a discrete configuration $d \in \mathcal{D}$ that maximizes the **hypervolume or utility** of the resulting Pareto frontier $\mathcal{P}\!\left(\mathbf{J}_R(d, \theta^*(d))\right)$. This presents a significant challenge due to the combinatorial explosion of the search space $\mathcal{D}$, which consists of graph topologies $\mathcal{G}$ and interaction protocols. Classical gradient-free methods struggle here because the mapping from a symbolic architecture $d$ to its performance is highly non-smooth and discontinuous. Furthermore, the constraint $\mathbb{I}_\text{ct}(d) = 1$ involves complex semantic rules (e.g., "a sequencer must precede the execution layer") that are difficult to encode in standard integer-programming constraints but are naturally expressible in natural language.

LLMs address these challenges by serving as heuristic priors that effectively prune the search space. By leveraging pre-trained knowledge of blockchain architectures and system-design patterns, an LLM can generate high-quality candidates that satisfy $\mathbb{I}_\text{ct}$ with high probability, acting as a *knowledgeable architect* rather than a random sampler.

In this document, the LLM's normative role is architectural proposal and iterative refinement within DT construction; broader experiment framing (e.g., downstream strategy optimization using a calibrated DT) remains an external design decision unless explicitly incorporated into the target twin specification.

We propose an iterative procedure that formalizes the LLM's role in the optimization loop:

1. **Prompt Engineering & Context Initialization.** We construct a system prompt $P_\text{sys}$ containing the system specification $\mathfrak{S}$, behavioral evidence, the formal schema for the architecture $d$, and the request-conditioned objective definitions $\mathbf{J}_R$.

2. **Candidate Generation.** At iteration $t$, the LLM samples a set of $N$ candidate architectures $\{d^{(1)}_t, \dots, d^{(N)}_t\}$ conditioned on the prompt and the context of high-performing exemplars $H_{t-1}$:

   $$
   d^{(i)}_t \sim P_\text{LLM}\!\left(d \mid \mathfrak{S},\, H_{t-1}\right)
   $$

   where $H_{t-1}$ represents the few-shot prompt constructed from the selected Pareto-optimal exemplars $\mathcal{E}_{t-1}$ (see Feedback Construction in Section 2.3).

3. **Schema Validation.** Each candidate $d^{(i)}_t$ is checked against the structural-validity indicator $\mathbb{I}_\text{ct}$. Invalid candidates are discarded or fed back to the LLM with error messages for correction.

4. **Performance Feedback.** Valid candidates are passed to the lower-level solver (Section 2.2) to compute their optimized performance $\mathbf{J}_R(d^{(i)}_t, \theta^*)$. The results are appended to $H_t$.

5. **In-Context Learning.** The history $H_t$ is formatted as a *learning trajectory* in the prompt for the next iteration, enabling the LLM to refine its proposal strategy based on the observed trade-offs among the request-conditioned objectives and guardrails.

### 2.2 Lower-level: simulation-based parameter refinement

Conditioned on a fixed architectural realization $d$ proposed by the upper level, the optimization landscape reduces to the continuous domain $\Theta(d)$. Consequently, the lower-level problem defined in Eq. 2 becomes a classical simulation-based multi-objective optimization task. To navigate the non-differentiable and noisy response surface of $\mathbf{J}_R(d, \cdot)$, we employ the **Non-dominated Sorting Genetic Algorithm II (NSGA-II)**. This gradient-free evolutionary strategy is selected for its proven robustness in maintaining population diversity and converging to non-convex Pareto frontiers in the presence of stochastic constraints.

**Execution procedure.** Let $\mathcal{Q}_g$ denote the population of parameter vectors at generation $g$. The procedure iteratively evolves $\mathcal{Q}_g$ through the following steps:

1. **Simulation Oracle & Constraint Evaluation.** For each individual $\theta_i \in \mathcal{Q}_g$, we execute the simulation with configuration $(d, \theta_i)$ to obtain the objective vector $\mathbf{J}_R(d, \theta_i)$ and the constraint-violation vector $\mathbf{v}(\theta_i)$.

2. **Constraint-Dominance Ranking.** We employ the constraint-domination principle (Deb et al., 2002) to handle the guardrails defined in Section 1.3. A solution $\theta_a$ is said to constraint-dominate $\theta_b$ if:
   1. $\theta_a$ is feasible and $\theta_b$ is not; or
   2. both are infeasible, but $\theta_a$ has a smaller aggregate violation magnitude; or
   3. both are feasible and $\theta_a$ Pareto-dominates $\theta_b$ in the objective space $\mathbf{J}_R$.

3. **Evolutionary Operations.** The population is sorted into non-dominated fronts $\{F_1, F_2, \dots\}$. We apply binary tournament selection, simulated binary crossover (SBX), and polynomial mutation to generate the offspring population $\mathcal{Q}'_g$.

This procedure yields a local Pareto frontier $\mathcal{P}^*_d$ specific to architecture $d$. The formal algorithm is presented in Algorithm 1.

#### Algorithm 1 — Lower-Level Solver: NSGA-II for Fixed Architecture

```
Input:  Architecture d, Request-conditioned objective contract J_R, Evaluation Budget B, Population Size N
Output: Non-dominated set P*_d

 1.  Initialize parent population Q_0 of size N
 2.  Evaluate J_R(d, θ) and v(θ) for all θ ∈ Q_0
 3.  Generate initial offspring Q'_0 via Crossover+Mutate(Q_0)
 4.  g ← 0
 5.  while evaluations < B do
 6.      R_g ← Q_g ∪ Q'_g                         # combine parent and offspring
 7.      Evaluate offspring Q'_g via simulation
 8.      {F_1, F_2, …} ← NonDominatedSort(R_g)    using Constraint-Dominance
 9.      Q_{g+1} ← ∅,  i ← 1
10.      while |Q_{g+1}| + |F_i| ≤ N do
11.          Q_{g+1} ← Q_{g+1} ∪ F_i
12.          i ← i + 1
13.      end while
14.      Q_{g+1} ← Q_{g+1} ∪ CrowdingSelect(F_i, N − |Q_{g+1}|)
15.      Q'_{g+1} ← Crossover+Mutate(Q_{g+1})
16.      g ← g + 1
17.  end while
18.  return P*_d ← non-dominated set of Q_g
```

### 2.3 Global Pareto archive and in-context learning

The bi-level framework does not treat each lower-level optimization in isolation. Instead, we maintain a **global Pareto archive** $\mathcal{A}_\text{global}$ that persists across upper-level iterations, accumulating the most promising configurations discovered throughout the search. After computing the local frontier $\mathcal{P}^*_d$ for a candidate architecture $d$, we update the global archive by taking the union of the existing set with the new candidates, $\mathcal{U} = \mathcal{A}_\text{global} \cup \mathcal{P}^*_d$, and subsequently filtering for non-dominance:

$$
\mathcal{A}_\text{global} \leftarrow \{\, c \in \mathcal{U} \;\mid\; \nexists c' \in \mathcal{U} \text{ s.t. } c' \prec c \,\}.
$$

In this manner, we construct a global Pareto set that progressively approximates the Pareto set of the overall bi-level problem as the upper level iterates.

This global archive $\mathcal{A}_\text{global}$ functions as the semantic *memory* for the upper-level architect, driving a trajectory-based in-context learning process. To construct the prompt history $H_t$ for the next iteration (Algorithm 2, Feedback Construction), we identify a subset of top-$K$ exemplars $\mathcal{E}_t \subset \mathcal{A}_\text{global}$ by ranking candidates via a scalarized utility function

$$
U_R(d, \theta^*) = \sum_{j=1}^{m} w_j\, \tilde{J}_{R,j}(d, \theta^*),
$$

where $w_j$ denotes the preference weight for the $j$-th normalized objective selected for request $R$. These high-utility exemplars are serialized into input–output pairs that map symbolic architectural decisions to their realized Pareto-optimal performance, thereby composing the few-shot context. By attending to these historical trajectories, the LLM leverages in-context learning to infer latent causal mappings between discrete structural features (e.g., specific consensus modules) and digital-twin performance, thereby generating refined topologies in subsequent rounds that have the potential to outperform previous designs.

The archive and exemplar mechanism stores high-performing DT candidates for iterative twin construction; use of a calibrated twin in downstream policy or strategy studies is conceptually adjacent but analytically distinct from this construction loop.

#### Algorithm 2 — Spec2Twin-Chain: Bi-Level Optimization Loop

```
Input:  System Specification S, Behavioral Evidence E, Max Iterations T
Output: Global Pareto archive A_global

 1.  A_global ← ∅
 2.  H_0     ← ∅
 3.  for t = 1 … T do
 4.      # --- Upper Level (LLM Architect) ---
 5.      Infer/update objective contract J_R from S, E, and H_{t-1}
 6.      Generate candidate set D_t ~ P_LLM(d | S, E, J_R, H_{t-1})
 7.      Validate D_t against I_ct
 8.      # --- Lower Level (Simulation Optimizer) ---
 9.      for all d ∈ D_t satisfying validity do
10.          P*_d       ← SimOpt_NSGA2(d, J_R)          # call Algorithm 1
11.          A_global   ← NonDominatedMerge(A_global, P*_d)
12.      end for
13.      # --- Feedback Construction ---
14.      Select representative exemplars E_t ⊂ A_global via top-K by U_R(d, θ*)
15.      Update context H_t ← FormatPrompt(E_t)
16.  end for
17.  return A_global
```

---

## Notation summary

| Symbol | Meaning |
|---|---|
| $c = (d, \theta)$ | Candidate twin: discrete architecture + continuous parameters |
| $\mathcal{S}$ | Space of all valid twin configurations |
| $\mathcal{D}$ | Space of discrete architectures |
| $\Theta(d)$ | Continuous parameter domain, conditioned on $d$ |
| $\mathcal{G}$ | Component topology (directed graph of blockchain modules) |
| $E$ | Behavioral evidence, such as KPI summaries, traces, or benchmark observations |
| $R$ | User request plus behavioral evidence and success criteria |
| $\Omega_R = \{J_1,\ldots,J_m\}$ | Objective set inferred from request $R$ and normalized into the scoring contract |
| $\mathbf{J}_R(d,\theta) = [J_1(d,\theta),\ldots,J_m(d,\theta)]^\top$ | Request-conditioned objective vector |
| $J_\text{fit}, J_\text{stab}, J_\text{cost}$ | Canonical objective families for fit, stability, and cost; not an exhaustive fixed vector |
| $\mathbb{I}_\text{ct}(d,\theta)$ | Structural validity indicator |
| $g_k(d,\theta) \le 0$ | Dynamic guardrails, indexed by $k \in \mathcal{K}$ |
| $\mathcal{P}(\cdot)$ | Pareto frontier mapping |
| $\theta^*(d)$ | Optimal parameters for fixed architecture $d$ |
| $\mathcal{P}^*_d$ | Local Pareto frontier at fixed $d$ |
| $\mathcal{A}_\text{global}$ | Global Pareto archive across upper-level iterations |
| $P_\text{LLM}(d \mid \mathfrak{S}, E, \mathbf{J}_R, H_{t-1})$ | LLM proposal distribution for architectures |
| $\mathfrak{S}$ | Target system specification, typically supplied through the user request component of $R$ |
| $H_t$ | Prompt history / learning trajectory at iteration $t$ |
| $\mathcal{E}_t$ | Top-$K$ exemplars selected from $\mathcal{A}_\text{global}$ |
| $U_R(d,\theta^*) = \sum_{j=1}^{m} w_j\,\tilde{J}_{R,j}$ | Scalarized utility used to rank exemplars for request $R$ |

## References

- Deb, K., Pratap, A., Agarwal, S., & Meyarivan, T. (2002). *A fast and elitist multiobjective genetic algorithm: NSGA-II.* IEEE Transactions on Evolutionary Computation, 6(2), 182–197.
