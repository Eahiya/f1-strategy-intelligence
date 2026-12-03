"""LightGBM challenger for the within-stint lap-delta target."""
import numpy as np
import pandas as pd

FEATURES = ["era", "circuit", "compound", "grade", "tire_age", "age_first", "age_delta", "laps_remaining", "track_temp"]
CATEGORICAL = ["era", "circuit", "compound", "grade"]


def prepare(df: pd.DataFrame, categories: dict = None) -> pd.DataFrame:
    X = df[FEATURES].copy()
    for c in CATEGORICAL:
        X[c] = pd.Categorical(X[c].astype(str), categories=(categories or {}).get(c))
    return X


def fit_predict(train: pd.DataFrame, test: pd.DataFrame, n_trees: int = 300) -> np.ndarray:
    import lightgbm as lgb  # imported here: only the offline backtest trains it, never the live API
    cats = {c: sorted(set(train[c].astype(str)) | set(test[c].astype(str))) for c in CATEGORICAL}
    model = lgb.LGBMRegressor(n_estimators=n_trees, learning_rate=0.05, num_leaves=31, min_child_samples=40,
                              subsample=0.8, subsample_freq=1, colsample_bytree=0.9, verbose=-1)
    model.fit(prepare(train, cats), train["delta"])
    return model.predict(prepare(test, cats))
