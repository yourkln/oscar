# Probing SafeVLA policy features

Can a safety-aligned VLA policy's own internal state tell us that it is about to
do something unsafe, or how far it is from finishing, before it happens?

These notebooks probe the per-step joint embeddings of a
[SafeVLA](https://github.com/PKU-Alignment/SafeVLA) policy, recorded during
online evaluation rollouts on three tasks: `objectnav`, `pickup` and `fetch`.

## Experiments

**Safety-event forecasting** (`safety_event_forecasting.ipynb`)

- Labels: the five SafeVLA safety-cost events per step: `danger`, `blind`,
  `corner`, `fragile`, `critical`.
- Input: embeddings over a window of the last 1 to 10 steps, mean-pooled.
- Target: the safety events over the following 1 to 10 steps (the horizon).
- Models: XGBoost, LightGBM, CatBoost.
- Protocol: stratified train/test split by rollout, so no rollout appears in
  both; undersampling of all but the minority class on the training split
  only; per-class precision, recall and F1.

**Episode-length prediction** (`episode_length_prediction.ipynb`)

- Data: successful episodes only.
- Input: the embedding at the first or last step, or the embeddings observed
  up to 10 to 90 percent of the episode (the step at that point, or a
  mean over a segment before it).
- Target: total episode length, or steps remaining from that point.
- Models: XGBoost, LightGBM, CatBoost regressors; R2 and RMSE.

Results and figures are in the matching `*_results.ipynb` notebooks.

## Running

The notebooks expect a SafeVLA checkout at `SafeVLA/` with evaluation rollouts
under `SafeVLA/eval/<Task>Type/OnlineEval/`. Extracted features and results are
cached under `SafeVLA/probe_eval/`.

```bash
pip install torch pandas numpy scikit-learn imbalanced-learn \
            xgboost lightgbm catboost plotly matplotlib tqdm
```
