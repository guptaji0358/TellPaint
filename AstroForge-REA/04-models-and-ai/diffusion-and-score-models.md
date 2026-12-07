# Diffusion Models, Score Matching & Latent Space

**Status:** `VERIFIED` (Ho et al. 2020, Song et al. 2021, Rombach et al. 2022)

## 1. Intuition: Sculpting from Static

Imagine taking a sharp photograph and gradually adding TV static until only pure Gaussian noise remains. A **diffusion model** learns the reverse: given a noisy image and a timestep $t$, predict how to remove a small amount of noise to recover a clean image.

## 2. DDPM (Denoising Diffusion Probabilistic Models)

**Forward Process** (fixed, adds noise over $T$ steps):

$$q(x_t \mid x_0) = \mathcal{N}\left(x_t;\; \sqrt{\bar{\alpha}_t} x_0,\; (1 - \bar{\alpha}_t) I\right), \quad x_t = \sqrt{\bar{\alpha}_t} x_0 + \sqrt{1 - \bar{\alpha}_t} \epsilon$$

where $\epsilon \sim \mathcal{N}(0, I)$ and $\bar{\alpha}_t = \prod_{s=1}^t (1 - \beta_s)$ controls the noise schedule.

**Training Objective** (predict the added noise $\epsilon_\theta$):

$$\mathcal{L}_{\text{simple}}(\theta) = \mathbb{E}_{t, x_0, \epsilon} \left[ \| \epsilon - \epsilon_\theta(x_t, t, c) \|_2^2 \right]$$

where $c$ is the conditioning vector (text/image embeddings).

## 3. DDIM & Score-Based Generative Models

- **DDIM (Denoising Diffusion Implicit Models):** Formulates a deterministic, non-Markovian sampling trajectory allowing **20–50 steps** instead of 1,000, while enabling exact latent inversion for image editing.
- **Score-Based SDEs:** Continuous-time generalization predicting the **Stein score** $\nabla_{x_t} \log p_t(x_t)$. Any SDE has a corresponding **Probability Flow ODE** with identical marginal distributions, bridging diffusion to ODE solvers.

## 4. Variational Autoencoders (VAE) & Latent Diffusion

Running diffusion directly on $1024 \times 1024 \times 3$ pixels is computationally prohibitive. **Latent Diffusion (LDM)** compresses images via a VAE encoder $E(x) = z$:
- **Compression:** $1024 \times 1024 \times 3 \rightarrow 128 \times 128 \times 16$ (for FLUX/SD3 16-channel VAEs; $8\times$ spatial downsampling).
- **VAE Loss:** Reconstruction ($\mathcal{L}_1 + \text{LPIPS perceptual} + \text{GAN}$) + KL-divergence regularizer ensuring a smooth latent Gaussian prior.
- **Benefit:** $\sim 48\times$–$64\times$ reduction in spatial token count for attention layers.
