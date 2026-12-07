# Flow Matching, Classifier-Free Guidance & Sampling

**Status:** `VERIFIED` (Lipman et al. 2023, Liu et al. 2023, Ho & Salimans 2022)

## 1. Flow Matching & Rectified Flow (Why Modern Models Switched)

Classic DDPMs follow curved, stochastic paths from noise to data, requiring many solver steps. **Rectified Flow / Flow Matching** defines a **straight-line interpolation** between noise $x_1 \sim \mathcal{N}(0, I)$ and data $x_0$:

$$x_t = (1 - t) x_0 + t x_1, \quad t \in [0, 1]$$

The model learns the constant velocity field $v_\theta(x_t, t, c)$ pointing from noise to data:

$$\mathcal{L}_{\text{FM}}(\theta) = \mathbb{E}_{t, x_0, x_1} \left[ \| (x_1 - x_0) - v_\theta(x_t, t, c) \|_2^2 \right]$$

**Why it matters for AstroForge:** Straight trajectories incur minimal discretization error, enabling high quality in **4–28 steps** (used by FLUX.1/2, SD 3.5, HiDream-I1, Wan2.1).

## 2. Classifier-Free Guidance (CFG)

**Intuition:** Run the model twice per step—once *with* the prompt ($c$) and once *without* ($\varnothing$)—and extrapolate in the direction of the prompt:

$$\tilde{v}_\theta(x_t, t, c) = v_\theta(x_t, t, \varnothing) + w \cdot \left( v_\theta(x_t, t, c) - v_\theta(x_t, t, \varnothing) \right)$$

- $w = 1.0$: Unconditional/standard conditional.
- $w \in [3.5, 7.5]$: Strong prompt adherence; too high ($>12$) causes oversaturation and artifacts.
- **Guidance Distillation:** Models like `FLUX.1 [dev]` distill CFG into a single forward pass via a guidance scale embedding, halving inference compute.

## 3. Noise Schedules & Sampling Algorithms

- **Logit-Normal Timestep Sampling:** Concentrates training on intermediate noise levels ($t \approx 0.5$) where semantic structure forms.
- **Resolution-Dependent Shifting:** Higher-resolution images have more redundant pixels and require shifting the schedule toward higher noise levels (SD3 / FLUX).
- **Samplers:**
  - **Euler / Euler Ancestral:** Fast 1st-order ODE/SDE integrators; standard for Flow Matching.
  - **DPM-Solver++ / UniPC:** Multi-step 2nd/3rd-order ODE solvers converging in 15–25 steps.
  - **Heun:** 2nd-order predictor-corrector; $2\times$ NFE per step, higher precision.
