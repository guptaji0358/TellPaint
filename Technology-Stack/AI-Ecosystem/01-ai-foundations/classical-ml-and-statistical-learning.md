# Classical Machine Learning & Statistical Learning

**Last Updated:** 2026-12-06  
**Adoption Status:** `EVALUATE` (for telemetry, tabular analytics, and lightweight local heuristics)

---

## 1. Classical Algorithms & When They Beat Deep Learning

Deep learning is **not** always superior. For structured/tabular data, low-latency heuristics, and small datasets, classical ML is faster, interpretable, and runs on CPU in microseconds:

| Family | Algorithms | Strengths | AstroForge Applicability |
| :--- | :--- | :--- | :--- |
| **Tree Ensembles** | `XGBoost`, `LightGBM`, `CatBoost` | State-of-the-art on tabular data; handles missing values; fast CPU inference. | Telemetry/crash prediction, job-duration estimation, model routing heuristics. |
| **Linear & Generalized Linear** | Ridge, Lasso, Logistic Regression | Interpretable, $O(d)$ inference, convex optimization. | Scoring/ranking fusion, calibration, baseline classifiers. |
| **Clustering** | $k$-Means, DBSCAN, HDBSCAN, GMM | Unsupervised grouping without training data. | Color quantization, asset/embedding clustering, outlier detection. |
| **Dimensionality Reduction** | PCA, UMAP, t-SNE | Compression and 2D/3D visualization of embeddings. | Latent space inspection, embedding compression. |
| **Probabilistic & Bayesian** | Naive Bayes, Gaussian Processes, HMMs | Calibrated uncertainty quantification; works with small data. | Hyperparameter optimization (Bayesian), confidence estimation. |
| **Support Vector Machines** | SVM (RBF / Linear) | Strong margin-based classification in high-dim spaces. | Lightweight text/feature classification on small datasets. |

---

## 2. Frameworks & Integration

- **Python:** `scikit-learn` (BSD-3), `XGBoost` (Apache 2.0), `LightGBM` (MIT).
- **C++20 Integration:** Export trained `scikit-learn` / `XGBoost` models to **ONNX** (`skl2onnx`, `onnxmltools`) and run directly in the C++20 engine via **ONNX Runtime** with zero Python overhead.
