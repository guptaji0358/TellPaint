# Neural Networks, CNNs, Vision Transformers & Attention

**Status:** `VERIFIED` (Foundational ML literature)

## 1. Intuition First: From Pixels to Meaning

- **Artificial Neural Networks (ANNs):** Layers of weighted sums followed by non-linearities ($\sigma(Wx + b)$) that learn hierarchical representations.
- **Convolutional Neural Networks (CNNs):** Slide small learned filters ($3 \times 3$ kernels) across an image. Great for local edges, textures, and **VAE encoders/decoders** due to translation equivariance.
- **Vision Transformers (ViT):** Split an image into $P \times P$ patches, flatten each patch into a vector, add positional information, and let every patch talk to every other patch globally.

## 2. Scaled Dot-Product Attention

Attention lets each token (word or image patch) dynamically gather information from all other tokens:

$$\text{Attention}(Q, K, V) = \text{softmax}\left(\frac{Q K^T}{\sqrt{d_k}}\right) V$$

- **Query ($Q$):** "What am I looking for?"
- **Key ($K$):** "What do I contain?"
- **Value ($V$):** "What information do I pass forward?"
- **$\sqrt{d_k}$:** Prevents dot products from growing too large and saturating softmax gradients.

### Self-Attention vs. Cross-Attention

| Mechanism | Source of $Q$ | Source of $K, V$ | Role in Image Models |
| :--- | :--- | :--- | :--- |
| **Self-Attention** | Image latents | Image latents | Global spatial coherence, layout, style consistency |
| **Cross-Attention** | Image latents | Text / Ref Embeddings | Injecting prompt semantics ("red jacket") into pixels |
| **Joint Attention (MMDiT)** | Concat(`[Text, Image]`) | Concat(`[Text, Image]`) | Bidirectional text-image alignment (SD3, FLUX) |

## 3. Embeddings & Rotary Position Embeddings (RoPE)

- **Embeddings:** Dense vectors mapping discrete text tokens or image patches into continuous geometry where semantic similarity corresponds to cosine similarity.
- **2D RoPE:** Rotates $Q$ and $K$ vectors by angles proportional to $(x, y)$ coordinates, enabling arbitrary aspect ratios without fixed learned position grids.
